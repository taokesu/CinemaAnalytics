from datetime import datetime,timedelta,date
from decimal import Decimal
import pytest
from sqlalchemy import create_engine, event,select
from sqlalchemy.orm import sessionmaker
from cinema.db import Base
from cinema.models import Film,Hall,Seat,Show,ShowSeat,Sale,Ticket,Refund
from cinema.services import add_film,add_hall,create_show,update_show_status,sell_tickets,refund_ticket,report,AppError,seat_map

@pytest.fixture()
def session(tmp_path):
    engine=create_engine(f'sqlite:///{(tmp_path/"test.sqlite3").as_posix()}',connect_args={'check_same_thread':False})
    @event.listens_for(engine,'connect')
    def foreign_keys(dbapi_con,connection_record):dbapi_con.execute('PRAGMA foreign_keys=ON')
    Base.metadata.create_all(engine)
    Session=sessionmaker(bind=engine,expire_on_commit=False)
    with Session() as db:yield db
    engine.dispose()

def populate(session):
    film=add_film(session,'Тестовый фильм','Драма',100,12)
    hall=add_hall(session,'Зал 101',2,3)
    start=datetime.now()+timedelta(days=3)
    show=create_show(session,film.id,hall.id,start,'450.00')
    return film,hall,show

def test_film_and_hall(session):
    film,hall,show=populate(session)
    assert film.title=='Тестовый фильм'
    assert len(hall.seats)==6
    assert session.scalar(select(ShowSeat).where(ShowSeat.show_id==show.id)) is not None
    assert len(seat_map(session,show))==2

def test_overlapping_session_refused(session):
    film,hall,show=populate(session)
    with pytest.raises(AppError,match='пересекается'):
        create_show(session,film.id,hall.id,show.starts_at+timedelta(minutes=40),'300')
    later=create_show(session,film.id,hall.id,show.ends_at+timedelta(minutes=15),'300')
    assert later.id!=show.id

def test_buy_refund_and_resale(session):
    film,hall,show=populate(session)
    update_show_status(session,show.id,'published')
    ss=session.scalar(select(ShowSeat).where(ShowSeat.show_id==show.id))
    first=sell_tickets(session,show.id,[ss.id],discount='50.00')
    assert first[0].paid==Decimal('400.00')
    with pytest.raises(AppError,match='уже проданы'):
        sell_tickets(session,show.id,[ss.id])
    refund=refund_ticket(session,first[0].id,'Передумал')
    assert refund.amount==Decimal('400.00')
    with pytest.raises(AppError,match='уже возвращён'):
        refund_ticket(session,first[0].id)
    second=sell_tickets(session,show.id,[ss.id]);assert second[0].id!=first[0].id
    assert session.scalar(select(Ticket).where(Ticket.id==first[0].id)).status=='refunded'
    assert session.scalar(select(Ticket).where(Ticket.id==second[0].id)).status=='active'

def test_report_and_cancel_protection(session):
    _,_,show=populate(session)
    update_show_status(session,show.id,'published')
    ss=session.scalar(select(ShowSeat).where(ShowSeat.show_id==show.id))
    tickets=sell_tickets(session,show.id,[ss.id],discount='50.00')
    with pytest.raises(AppError,match='возвраты'):
        update_show_status(session,show.id,'cancelled')
    r=report(session,date.today()-timedelta(days=1),date.today()+timedelta(days=7))
    assert r['gross']==Decimal('400.00')
    assert r['sold_count']==1
    assert r['occupancy']==round(1/6*100,1)
    refund_ticket(session,tickets[0].id)
    r=report(session,date.today()-timedelta(days=1),date.today()+timedelta(days=7))
    assert r['net']==Decimal('0.00')
    update_show_status(session,show.id,'cancelled')
    assert session.get(Show,show.id).status=='cancelled'

def test_invalid_sales(session):
    _,_,show=populate(session)
    ss=session.scalar(select(ShowSeat).where(ShowSeat.show_id==show.id))
    with pytest.raises(AppError,match='опубликованные'):
        sell_tickets(session,show.id,[ss.id])
    update_show_status(session,show.id,'published')
    with pytest.raises(AppError,match='Скидка'):
        sell_tickets(session,show.id,[ss.id],discount='500')
    with pytest.raises(AppError,match='Недопустимое'):
        sell_tickets(session,show.id,[999999])
