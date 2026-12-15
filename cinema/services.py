from collections import defaultdict
from datetime import datetime, date, timedelta
from decimal import Decimal, InvalidOperation
from sqlalchemy import select, func, and_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload
from .db import DATABASE_URL
from .models import Film, Hall, Seat, Show, ShowSeat, Sale, Ticket, Refund

class AppError(ValueError):
    pass

def money(value):
    try:
        v = Decimal(str(value).replace(',', '.')).quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError, TypeError):
        raise AppError('Некорректная денежная сумма')
    if not v.is_finite() or v < 0 or v > Decimal('1000000.00'):
        raise AppError('Сумма должна быть от 0 до 1 000 000')
    return v

def add_film(db, title, genre, duration_min, age_rating=0, rental_start=None, rental_end=None):
    title, genre = title.strip(),genre.strip()
    if not (1<=len(title)<=150 and 1<=len(genre)<=80): raise AppError('Укажи название и жанр фильма')
    if not 20<=int(duration_min)<=600: raise AppError('Длительность должна быть от 20 до 600 минут')
    if int(age_rating) not in (0,6,12,16,18):raise AppError('Недопустимый возрастной рейтинг')
    film=Film(title=title,genre=genre,duration_min=int(duration_min),age_rating=int(age_rating),rental_start=rental_start,rental_end=rental_end)
    db.add(film);db.commit();return film

def add_hall(db, name, rows, seats_per_row):
    name=name.strip()
    if not 1<=len(name)<=50:raise AppError('Нужно название зала')
    try: rows, seats_per_row=int(rows),int(seats_per_row)
    except ValueError: raise AppError('Количество рядов и мест должно быть целым')
    if not 1<=rows<=20 or not 1<=seats_per_row<=25:raise AppError('Допустимо до 20 рядов и 25 мест в ряду')
    if db.scalar(select(Hall).where(Hall.name==name)):raise AppError('Зал с таким названием уже существует')
    h=Hall(name=name)
    db.add(h);db.flush()
    db.add_all([Seat(hall_id=h.id,row_num=r,seat_num=n) for r in range(1,rows+1) for n in range(1,seats_per_row+1)])
    db.commit();return h

def create_show(db, film_id, hall_id, starts_at, base_price, status='draft'):
    film=db.get(Film,int(film_id));hall=db.get(Hall,int(hall_id))
    if not film or not hall:raise AppError('Фильм или зал не найдены')
    if not hall.seats:raise AppError('В зале нет мест')
    if starts_at < datetime.now()-timedelta(days=365):raise AppError('Дата сеанса слишком далеко в прошлом')
    ends_at=starts_at+timedelta(minutes=film.duration_min)
    overlap = db.scalar(select(Show).where(Show.hall_id==hall.id,Show.status!='cancelled',
        Show.starts_at<ends_at+timedelta(minutes=15),Show.ends_at>starts_at-timedelta(minutes=15)))
    if overlap:raise AppError(f'Зал занят: сеанс №{overlap.id} пересекается с выбранным временем (учтён перерыв 15 минут)')
    price=money(base_price)
    if price<=0:raise AppError('Цена билета должна быть положительной')
    show=Show(film_id=film.id,hall_id=hall.id,starts_at=starts_at,ends_at=ends_at,base_price=price,status=status)
    db.add(show);db.flush()
    db.add_all([ShowSeat(show_id=show.id,seat_id=s.id,can_sell=s.is_active) for s in hall.seats])
    db.commit();return show

def update_show_status(db, show_id, status):
    show=db.get(Show,int(show_id))
    if not show:raise AppError('Сеанс не найден')
    if status not in ('published','cancelled','finished'):raise AppError('Неизвестный статус')
    if status=='published':
        if show.status!='draft': raise AppError('Публиковать можно только проект сеанса')
        if show.starts_at <= datetime.now(): raise AppError('Нельзя публиковать уже начавшийся сеанс')
    elif status=='finished':
        if show.status!='published':raise AppError('Завершить можно только опубликованный сеанс')
    elif status=='cancelled':
        if show.status not in ('draft','published'):raise AppError('Нельзя отменить завершённый или отменённый сеанс')
        if db.scalar(select(Ticket.id).join(ShowSeat).where(ShowSeat.show_id==show.id,Ticket.status=='active')):
            raise AppError('Перед отменой сеанса необходимо оформить возвраты действующих билетов')
    show.status=status;db.commit();return show

def seat_map(db, show):
    rows=defaultdict(list)
    busy=set(db.scalars(select(Ticket.show_seat_id).join(ShowSeat).where(ShowSeat.show_id==show.id,Ticket.status=='active')).all())
    ss=db.scalars(select(ShowSeat).options(selectinload(ShowSeat.seat)).where(ShowSeat.show_id==show.id)).all()
    for seat in ss:
        rows[seat.seat.row_num].append({'id':seat.id,'num':seat.seat.seat_num,
            'state':'disabled' if not seat.can_sell else ('busy' if seat.id in busy else 'free')})
    return {r:sorted(items,key=lambda x:x['num']) for r,items in sorted(rows.items())}

def sell_tickets(db, show_id, seat_ids, channel='cash', discount=0):
    if channel not in ('cash','online'):raise AppError('Недопустимый канал продажи')
    try: ids=sorted(set(int(x) for x in seat_ids))
    except (TypeError,ValueError):raise AppError('Некорректные места')
    if not ids or len(ids)>12:raise AppError('Выбери от одного до 12 мест')
    if DATABASE_URL.startswith('sqlite'):
        db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    else:
        db.connection()
    try:
        show=db.get(Show,int(show_id))
        if not show or show.status!='published':raise AppError('Продажа возможна только на опубликованные сеансы')
        if show.starts_at<=datetime.now():raise AppError('Продажа на начавшийся сеанс закрыта')
        d=money(discount)
        if d>show.base_price:raise AppError('Скидка не может превышать цену билета')
        q=select(ShowSeat).where(ShowSeat.show_id==show.id,ShowSeat.id.in_(ids))
        if not DATABASE_URL.startswith('sqlite'):q=q.with_for_update()
        selected=db.scalars(q).all()
        if len(selected)!=len(ids) or any(not s.can_sell for s in selected):raise AppError('Недопустимое или недоступное место')
        busy=db.scalar(select(Ticket.id).where(Ticket.show_seat_id.in_(ids),Ticket.status=='active'))
        if busy:raise AppError('Одно или несколько мест уже проданы: обнови схему зала')
        sale=Sale(channel=channel,sold_at=datetime.now());db.add(sale);db.flush()
        tickets=[Ticket(sale_id=sale.id,show_seat_id=seat_id,list_price=show.base_price,discount=d,status='active') for seat_id in ids]
        db.add_all(tickets)
        db.commit()
        return tickets
    except IntegrityError:
        db.rollback();raise AppError('Одно из мест уже занято. Обнови страницу и выбери другое.')
    except Exception:
        db.rollback();raise

def refund_ticket(db, ticket_id, reason=''):
    if DATABASE_URL.startswith('sqlite'):db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    try:
        q=select(Ticket).where(Ticket.id==int(ticket_id))
        if not DATABASE_URL.startswith('sqlite'):q=q.with_for_update()
        ticket=db.scalar(q)
        if not ticket:raise AppError('Билет не найден')
        if ticket.status!='active':raise AppError('Билет уже возвращён')
        show=ticket.show_seat.show
        if show.starts_at<=datetime.now() and show.status!='cancelled':
            raise AppError('Возврат после начала сеанса недоступен')
        refund=Refund(ticket_id=ticket.id,refunded_at=datetime.now(),amount=ticket.paid,reason=reason.strip()[:255] or None)
        ticket.status='refunded'
        db.add(refund);db.commit();return refund
    except Exception:
        db.rollback();raise

def report(db, date_from=None, date_to=None):
    start=date_from or date.today()-timedelta(days=30)
    end=date_to or date.today()
    if end<start:raise AppError('Конец периода раньше начала')
    begin=datetime.combine(start,datetime.min.time());stop=datetime.combine(end+timedelta(days=1),datetime.min.time())
    sold=db.execute(select(Ticket,Sale,Show,Film).join(Sale,Ticket.sale_id==Sale.id)
        .join(ShowSeat,Ticket.show_seat_id==ShowSeat.id).join(Show,ShowSeat.show_id==Show.id)
        .join(Film,Show.film_id==Film.id).where(Sale.sold_at>=begin,Sale.sold_at<stop)).all()
    refunded=db.execute(select(Refund,Ticket,Show,Film).join(Ticket,Refund.ticket_id==Ticket.id)
        .join(ShowSeat,Ticket.show_seat_id==ShowSeat.id).join(Show,ShowSeat.show_id==Show.id)
        .join(Film,Show.film_id==Film.id).where(Refund.refunded_at>=begin,Refund.refunded_at<stop)).all()
    days=defaultdict(lambda: {'day':None,'gross':Decimal('0'),'refund':Decimal('0')})
    films=defaultdict(lambda: {'title':None,'gross':Decimal('0'),'refund':Decimal('0'),'tickets':0})
    for t,s,show,film in sold:
        ds=s.sold_at.strftime('%Y-%m-%d')
        days[ds]['day']=ds;days[ds]['gross']+=t.paid
        films[film.id]['title']=film.title;films[film.id]['gross']+=t.paid;films[film.id]['tickets']+=1
    for refund,t,show,film in refunded:
        ds=refund.refunded_at.strftime('%Y-%m-%d')
        days[ds]['day']=ds;days[ds]['refund']+=refund.amount
        films[film.id]['title']=film.title;films[film.id]['refund']+=refund.amount
    gross=sum((t.paid for t,_,_,_ in sold),Decimal('0'))
    refunded_sum=sum((r.amount for r,_,_,_ in refunded),Decimal('0'))
    sold_count=len(sold);refund_count=len(refunded)
    daily=[]
    for d in sorted(days):
        r=days[d];daily.append({'day':d,'gross':float(r['gross']),'refund':float(r['refund']),
            'net':float(r['gross']-r['refund'])})
    by_film=[]
    for r in films.values():
        by_film.append({'title':r['title'],'gross':float(r['gross']),'refund':float(r['refund']),
            'net':float(r['gross']-r['refund']),'tickets':r['tickets']})
    by_film.sort(key=lambda d:d['net'],reverse=True)
    all_seats=db.scalar(select(func.count()).select_from(ShowSeat).join(Show).where(Show.status!='cancelled',Show.starts_at>=begin,Show.starts_at<stop,ShowSeat.can_sell==True)) or 0
    live_sold=db.scalar(select(func.count()).select_from(Ticket).join(ShowSeat).join(Show).where(
        Show.status!='cancelled',Show.starts_at>=begin,Show.starts_at<stop,Ticket.status=='active')) or 0
    occupancy=round(live_sold/all_seats*100,1) if all_seats else 0.0
    return {'start':start,'end':end,'gross':gross,'refunds':refunded_sum,'net':gross-refunded_sum,
        'sold_count':sold_count,'refund_count':refund_count,'avg_check':gross/sold_count if sold_count else Decimal('0'),
        'refund_rate':round(refund_count/sold_count*100,1) if sold_count else 0,
        'occupancy':occupancy,'daily':daily,'by_film':by_film,'seat_count':all_seats,'occupied_count':live_sold}
