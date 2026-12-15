import random
from datetime import datetime, date, timedelta
from decimal import Decimal
from sqlalchemy import select,func
from cinema.db import SessionLocal, init_db
from cinema.models import Film, Hall, Show, ShowSeat, Sale, Ticket, Refund
from cinema.services import add_film, add_hall, create_show

random.seed(2026)
init_db()
with SessionLocal() as db:
    if db.scalar(select(func.count()).select_from(Film)):
        print('В базе уже есть фильмы. Исходные данные не добавлены.')
        raise SystemExit(0)
    movie_specs = [
        ('Космический горизонт','Фантастика',124,12),
        ('Тайна старого города','Детектив',108,12),
        ('Последний экспресс','Триллер',112,16),
        ('Маленькие открытия','Семейный',92,6),
        ('Искусство случайностей','Драма',105,12),
    ]
    films=[add_film(db,*args) for args in movie_specs]
    halls=[add_hall(db,'Зал 1 · Большой',6,10),add_hall(db,'Зал 2 · Камерный',5,8),add_hall(db,'Зал 3 · Малый',4,7)]
    today=date.today()
    created=[]
    for delta in range(-20,9):
        d=today+timedelta(days=delta)
        for j in range(3):
            hour=14+3*j
            start=datetime.combine(d,datetime.min.time()).replace(hour=hour,minute=0)
            film=films[(delta+j)%len(films)]
            hall=halls[(j+abs(delta)//2)%len(halls)]
            show=create_show(db,film.id,hall.id,start,Decimal(300+50*((delta+j)%5)),
                status='published' if delta>=0 else 'finished')
            created.append((show,delta))
    sold_total=0;refund_total=0
    for show,delta in created:
        if delta>1:continue
        ss=db.scalars(select(ShowSeat).where(ShowSeat.show_id==show.id)).all()
        n=random.randint(min(9,len(ss)),max(min(9,len(ss)),int(len(ss)*.75)))
        picks=random.sample(ss,n)
        base=show.base_price
        sold_time=show.starts_at-timedelta(days=random.randint(1,5),hours=random.randint(0,12))
        for offset in range(0,n,3):
            sale=Sale(sold_at=sold_time+timedelta(minutes=offset),channel=random.choice(['cash','online']))
            db.add(sale);db.flush()
            for ss_item in picks[offset:offset+3]:
                discount=Decimal('50.00') if random.random()<.15 else Decimal('0.00')
                ticket=Ticket(sale_id=sale.id,show_seat_id=ss_item.id,list_price=base,discount=discount,status='active')
                db.add(ticket);db.flush();sold_total+=1
                if random.random()<.055:
                    ticket.status='refunded';db.add(Refund(ticket_id=ticket.id,amount=ticket.paid,
                        refunded_at=sold_time+timedelta(hours=1),reason='Возврат по запросу'))
                    refund_total+=1
            sold_time+=timedelta(minutes=12)
        db.commit()
    print(f'База данных заполнена: {len(films)} фильмов, {len(halls)} залов, {len(created)} сеансов, {sold_total} билетов, {refund_total} возвратов.')
