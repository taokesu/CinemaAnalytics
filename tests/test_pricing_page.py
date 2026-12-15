from datetime import datetime, timedelta
from decimal import Decimal
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from cinema.db import Base
from cinema import main
from cinema.services import add_film, add_hall, create_show, update_show_status


def test_ticket_price_and_asset_version_in_html(tmp_path, monkeypatch):
    engine = create_engine(f'sqlite:///{tmp_path / "site.sqlite3"}', connect_args={'check_same_thread': False})
    @event.listens_for(engine, 'connect')
    def fk_on(dbapi, record):
        dbapi.execute('PRAGMA foreign_keys=ON')
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(main, 'SessionLocal', Session)
    with Session() as db:
        film = add_film(db, 'Тест', 'Драма', 105, 12)
        hall = add_hall(db, 'Тестовый зал', 2, 3)
        show = create_show(db, film.id, hall.id, datetime.now() + timedelta(days=2), Decimal('350.50'))
        update_show_status(db, show.id, 'published')
        show_id = show.id
    client = TestClient(main.app)
    response = client.get(f'/sales/{show_id}')
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    assert 'data-unit-price-cents="35050"' in response.text
    assert 'app.v3.js?v=20261123-3' in response.text
    assert 'Учебная версия' not in response.text
    assert 'Курсовой проект' not in response.text
    assert 'Демонстрационная версия' not in response.text
    assert '350,50 ₽' in response.text
    assert client.get('/static/app.v3.js').status_code == 200
    engine.dispose()
