import csv
import io
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated
from urllib.parse import quote
from fastapi import FastAPI, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
from .db import SessionLocal, init_db
from .models import Film,Hall,Show,Seat,ShowSeat,Sale,Ticket,Refund
from .services import (AppError, add_film,add_hall,create_show,update_show_status,
                       seat_map,sell_tickets,refund_ticket,report)

DIR=Path(__file__).resolve().parent
app=FastAPI(title='КиноАналитика', description='Управление кинотеатром и аналитика продаж', version='0.3.0')
app.mount('/static',StaticFiles(directory=DIR/'static'),name='static')
templates=Jinja2Templates(directory=DIR/'templates')

@app.on_event('startup')
def startup():
    init_db()

def fmt_price(value):
    return f'{value:,.2f}'.replace(',',' ').replace('.',',')
templates.env.filters['price']=fmt_price
templates.env.globals['today']=date.today
templates.env.globals['now']=datetime.now

def page(request,name,**context):
    response = templates.TemplateResponse(request,name,context)
    response.headers['Cache-Control'] = 'no-store'
    return response

def redirect(path,message='',error=False):
    if message:
        path+=('?' if '?' not in path else '&')+('err=' if error else 'ok=')+quote(str(message))
    return RedirectResponse(path,status_code=303)

def fail_redirect(path,fn):
    try:return fn()
    except (AppError,ValueError,TypeError) as e:return redirect(path,str(e),True)

@app.get('/',response_class=HTMLResponse)
def home(request:Request):
    with SessionLocal() as db:
        summary=report(db,date.today()-timedelta(days=30),date.today())
        shows=db.scalars(select(Show).options(selectinload(Show.film),selectinload(Show.hall))
            .where(Show.starts_at>=datetime.now(),Show.status=='published').order_by(Show.starts_at).limit(6)).all()
        counts={'films':db.scalar(select(func.count()).select_from(Film)),'halls':db.scalar(select(func.count()).select_from(Hall)),
                'shows':db.scalar(select(func.count()).select_from(Show))}
        return page(request,'dashboard.html',tab='home',summary=summary,shows=shows,counts=counts)

@app.get('/films',response_class=HTMLResponse)
def films_page(request:Request):
    with SessionLocal() as db:
        films=db.scalars(select(Film).order_by(Film.title)).all()
        return page(request,'films.html',tab='films',films=films)

@app.post('/films')
def film_add(title:str=Form(...),genre:str=Form(...),duration_min:int=Form(...),age_rating:int=Form(0)):
    def fn():
        with SessionLocal() as db:add_film(db,title,genre,duration_min,age_rating)
        return redirect('/films','Фильм добавлен')
    return fail_redirect('/films',fn)

@app.get('/halls',response_class=HTMLResponse)
def halls_page(request:Request):
    with SessionLocal() as db:
        halls=db.scalars(select(Hall).options(selectinload(Hall.seats)).order_by(Hall.name)).all()
        return page(request,'halls.html',tab='halls',halls=halls)

@app.post('/halls')
def hall_add(name:str=Form(...),rows:int=Form(...),seats_per_row:int=Form(...)):
    def fn():
        with SessionLocal() as db:add_hall(db,name,rows,seats_per_row)
        return redirect('/halls','Зал создан вместе со схемой мест')
    return fail_redirect('/halls',fn)

@app.get('/shows',response_class=HTMLResponse)
def shows_page(request:Request):
    with SessionLocal() as db:
        films=db.scalars(select(Film).order_by(Film.title)).all()
        halls=db.scalars(select(Hall).order_by(Hall.name)).all()
        shows=db.scalars(select(Show).options(selectinload(Show.film),selectinload(Show.hall)).order_by(Show.starts_at.desc()).limit(150)).all()
        return page(request,'shows.html',tab='shows',films=films,halls=halls,shows=shows,
                    default_start=(datetime.now()+timedelta(days=1)).replace(hour=18,minute=0).strftime('%Y-%m-%dT%H:%M'))

@app.post('/shows')
def show_add(film_id:int=Form(...),hall_id:int=Form(...),starts_at:str=Form(...),base_price:str=Form(...)):
    def fn():
        with SessionLocal() as db:
            try:dt=datetime.fromisoformat(starts_at)
            except ValueError:raise AppError('Неверная дата и время сеанса')
            create_show(db,film_id,hall_id,dt,base_price)
        return redirect('/shows','Проект сеанса создан. Проверь и опубликуй его.')
    return fail_redirect('/shows',fn)

@app.post('/shows/{show_id}/status')
def show_status(show_id:int,status:str=Form(...)):
    def fn():
        with SessionLocal() as db:update_show_status(db,show_id,status)
        return redirect('/shows','Статус сеанса обновлён')
    return fail_redirect('/shows',fn)

@app.get('/sales',response_class=HTMLResponse)
def sales_page(request:Request):
    with SessionLocal() as db:
        shows=db.scalars(select(Show).options(selectinload(Show.film),selectinload(Show.hall))
            .where(Show.status=='published',Show.starts_at>datetime.now()).order_by(Show.starts_at).limit(150)).all()
        return page(request,'sales.html',tab='sales',shows=shows)

@app.get('/sales/{show_id}',response_class=HTMLResponse)
def sales_show_page(request:Request,show_id:int):
    with SessionLocal() as db:
        show=db.scalar(select(Show).options(selectinload(Show.film),selectinload(Show.hall)).where(Show.id==show_id))
        if not show:raise HTTPException(status_code=404,detail='Сеанс не найден')
        rows=seat_map(db,show)
        free=sum(1 for seats in rows.values() for s in seats if s['state']=='free')
        return page(request,'seat_map.html',tab='sales',show=show,rows=rows,free=free,unit_price_cents=int(show.base_price * 100))

@app.post('/sales/{show_id}/buy')
def sales_buy(show_id:int,seat_ids:list[int]=Form(default=[]),channel:str=Form('cash'),discount:str=Form('0')):
    def fn():
        with SessionLocal() as db:tickets=sell_tickets(db,show_id,seat_ids,channel,discount)
        return redirect('/tickets',f'Продано билетов: {len(tickets)}')
    return fail_redirect(f'/sales/{show_id}',fn)

@app.get('/tickets',response_class=HTMLResponse)
def tickets_page(request:Request,q:str='',status:str='all'):
    with SessionLocal() as db:
        stmt=select(Ticket).options(selectinload(Ticket.sale),
            selectinload(Ticket.show_seat).selectinload(ShowSeat.seat),
            selectinload(Ticket.show_seat).selectinload(ShowSeat.show).selectinload(Show.film),
            selectinload(Ticket.show_seat).selectinload(ShowSeat.show).selectinload(Show.hall))
        if status in ('active','refunded'):stmt=stmt.where(Ticket.status==status)
        if q.strip().isdigit():stmt=stmt.where(Ticket.id==int(q.strip()))
        tickets=db.scalars(stmt.order_by(Ticket.id.desc()).limit(250)).all()
        return page(request,'tickets.html',tab='tickets',tickets=tickets,q=q,status=status)

@app.post('/tickets/{ticket_id}/refund')
def ticket_refund(ticket_id:int,reason:str=Form('')):
    def fn():
        with SessionLocal() as db:refund_ticket(db,ticket_id,reason)
        return redirect('/tickets',f'Возврат билета №{ticket_id} оформлен')
    return fail_redirect('/tickets',fn)

def dates_from_query(start:str|None,end:str|None):
    try:
        d1=date.fromisoformat(start) if start else date.today()-timedelta(days=30)
        d2=date.fromisoformat(end) if end else date.today()
    except ValueError:raise AppError('Дата должна иметь вид ГГГГ-ММ-ДД')
    if d2<d1 or (d2-d1).days>366:raise AppError('Укажи корректный период не более одного года')
    return d1,d2

@app.get('/analytics',response_class=HTMLResponse)
def analytics_page(request:Request,start:str|None=None,end:str|None=None):
    try:from_date,to_date=dates_from_query(start,end)
    except AppError as e:return redirect('/analytics',str(e),True)
    with SessionLocal() as db:
        summary=report(db,from_date,to_date)
        return page(request,'analytics.html',tab='analytics',summary=summary)

@app.get('/analytics/export.csv')
def analytics_export(start:str|None=None,end:str|None=None):
    try:from_date,to_date=dates_from_query(start,end)
    except AppError as e:raise HTTPException(422,detail=str(e))
    with SessionLocal() as db:s=report(db,from_date,to_date)
    buf=io.StringIO();out=csv.writer(buf,delimiter=';')
    out.writerow(['Дата','Выручка от продаж','Возвраты','Чистая выручка'])
    for item in s['daily']:out.writerow([item['day'],item['gross'],item['refund'],item['net']])
    out.writerow([]);out.writerow(['Фильм','Выручка от продаж','Возвраты','Чистая выручка','Билетов продано'])
    for item in s['by_film']:out.writerow([item['title'],item['gross'],item['refund'],item['net'],item['tickets']])
    content='\ufeff'+buf.getvalue()
    return StreamingResponse(iter([content]),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename="cinema-report.csv"'})

@app.get('/api/analytics')
def api_analytics(start:str|None=None,end:str|None=None):
    try:d1,d2=dates_from_query(start,end)
    except AppError as e:raise HTTPException(422,detail=str(e))
    with SessionLocal() as db:
        s=report(db,d1,d2)
        return {k:(float(v) if hasattr(v,'as_tuple') else v.isoformat() if isinstance(v,date) else v) for k,v in s.items()}

@app.get('/api/films')
def api_films():
    with SessionLocal() as db:
        return [{'id':f.id,'title':f.title,'genre':f.genre,'duration_min':f.duration_min,'age_rating':f.age_rating}
               for f in db.scalars(select(Film).order_by(Film.title)).all()]

@app.get('/health')
def health():
    return {'status':'ok','service':'cinema-analytics'}
