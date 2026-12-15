from datetime import datetime, date
from decimal import Decimal
from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer,
    Numeric, String, UniqueConstraint, text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base

class Film(Base):
    __tablename__ = 'films'
    id: Mapped[int] = mapped_column('film_id', Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    genre: Mapped[str] = mapped_column(String(80), nullable=False)
    duration_min: Mapped[int] = mapped_column(Integer, nullable=False)
    age_rating: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rental_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    rental_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    shows: Mapped[list['Show']] = relationship(back_populates='film')
    __table_args__ = (CheckConstraint('duration_min > 0'), CheckConstraint('age_rating IN (0,6,12,16,18)'),)

class Hall(Base):
    __tablename__ = 'halls'
    id: Mapped[int] = mapped_column('hall_id', Integer, primary_key=True)
    name: Mapped[str] = mapped_column('hall_name', String(50), unique=True, nullable=False)
    seats: Mapped[list['Seat']] = relationship(back_populates='hall', order_by='Seat.row_num, Seat.seat_num')
    shows: Mapped[list['Show']] = relationship(back_populates='hall')

class Seat(Base):
    __tablename__ = 'seats'
    id: Mapped[int] = mapped_column('seat_id', Integer, primary_key=True)
    hall_id: Mapped[int] = mapped_column(ForeignKey('halls.hall_id', ondelete='RESTRICT'), nullable=False)
    row_num: Mapped[int] = mapped_column(Integer, nullable=False)
    seat_num: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    hall: Mapped[Hall] = relationship(back_populates='seats')
    __table_args__ = (UniqueConstraint('hall_id', 'row_num','seat_num'), CheckConstraint('row_num > 0'), CheckConstraint('seat_num > 0'))

class Show(Base):
    __tablename__ = 'shows'
    id: Mapped[int] = mapped_column('show_id', Integer, primary_key=True)
    film_id: Mapped[int] = mapped_column(ForeignKey('films.film_id', ondelete='RESTRICT'), nullable=False)
    hall_id: Mapped[int] = mapped_column(ForeignKey('halls.hall_id', ondelete='RESTRICT'), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    base_price: Mapped[Decimal] = mapped_column(Numeric(10,2), nullable=False)
    status: Mapped[str] = mapped_column('show_status', String(16), nullable=False, default='draft')
    film: Mapped[Film] = relationship(back_populates='shows')
    hall: Mapped[Hall] = relationship(back_populates='shows')
    show_seats: Mapped[list['ShowSeat']] = relationship(back_populates='show', cascade='all, delete-orphan')
    __table_args__ = (CheckConstraint('base_price >= 0'), CheckConstraint('ends_at > starts_at'), CheckConstraint("show_status IN ('draft','published','finished','cancelled')"))

class ShowSeat(Base):
    __tablename__ = 'show_seats'
    id: Mapped[int] = mapped_column('show_seat_id', Integer, primary_key=True)
    show_id: Mapped[int] = mapped_column(ForeignKey('shows.show_id', ondelete='RESTRICT'), nullable=False)
    seat_id: Mapped[int] = mapped_column(ForeignKey('seats.seat_id', ondelete='RESTRICT'), nullable=False)
    can_sell: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    show: Mapped[Show] = relationship(back_populates='show_seats')
    seat: Mapped[Seat] = relationship()
    tickets: Mapped[list['Ticket']] = relationship(back_populates='show_seat')
    __table_args__ = (UniqueConstraint('show_id', 'seat_id'),)

class Sale(Base):
    __tablename__ = 'sales'
    id: Mapped[int] = mapped_column('sale_id', Integer, primary_key=True)
    sold_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)
    channel: Mapped[str] = mapped_column(String(10), nullable=False)
    tickets: Mapped[list['Ticket']] = relationship(back_populates='sale')
    __table_args__ = (CheckConstraint("channel IN ('cash','online')"),)

class Ticket(Base):
    __tablename__ = 'tickets'
    id: Mapped[int] = mapped_column('ticket_id', Integer, primary_key=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey('sales.sale_id', ondelete='RESTRICT'), nullable=False)
    show_seat_id: Mapped[int] = mapped_column(ForeignKey('show_seats.show_seat_id', ondelete='RESTRICT'), nullable=False)
    list_price: Mapped[Decimal] = mapped_column(Numeric(10,2), nullable=False)
    discount: Mapped[Decimal] = mapped_column(Numeric(10,2), default=0, nullable=False)
    status: Mapped[str] = mapped_column('ticket_status', String(16), nullable=False, default='active')
    sale: Mapped[Sale] = relationship(back_populates='tickets')
    show_seat: Mapped[ShowSeat] = relationship(back_populates='tickets')
    refund: Mapped['Refund | None'] = relationship(back_populates='ticket', uselist=False)
    __table_args__ = (
        CheckConstraint('list_price >= 0'),
        CheckConstraint('discount >= 0 AND discount <= list_price'),
        CheckConstraint("ticket_status IN ('active','refunded')"),
    )
    @property
    def paid(self):
        return self.list_price-self.discount

Index('uq_active_ticket_per_show_seat', Ticket.show_seat_id, unique=True,
    sqlite_where=Ticket.status == 'active', postgresql_where=Ticket.status == 'active')

class Refund(Base):
    __tablename__ = 'refunds'
    id: Mapped[int] = mapped_column('refund_id', Integer, primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey('tickets.ticket_id', ondelete='RESTRICT'), unique=True, nullable=False)
    refunded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)
    amount: Mapped[Decimal] = mapped_column('refund_amount', Numeric(10,2), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255))
    ticket: Mapped[Ticket] = relationship(back_populates='refund')
    __table_args__ = (CheckConstraint('refund_amount >= 0'),)
