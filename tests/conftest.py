import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

os.environ.setdefault("DATABASE_URL", "sqlite:///./test.db")
os.environ.setdefault("ALERT_LOOP_ENABLED", "0")

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Batch, Country, Farm, Measurement, Sensor, Warehouse  # noqa: E402

engine = create_engine("sqlite:///./test.db", connect_args={"check_same_thread": False})
TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def days_ago(n: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=n)


@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db():
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(db):
    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def world(db):
    """Two countries, each with one warehouse, one sensor and one farm.
    Brazil: 29 °C ± 3, 55 % ± 2. Ecuador: 31 °C ± 3, 60 % ± 2."""
    brazil = Country(id=1, name="Brazil", ideal_temperature=29, temperature_threshold=3,
                     ideal_humidity=55, humidity_threshold=2, manager_email="br@futurekawa.local")
    ecuador = Country(id=2, name="Ecuador", ideal_temperature=31, temperature_threshold=3,
                      ideal_humidity=60, humidity_threshold=2, manager_email="ec@futurekawa.local")
    db.add_all([brazil, ecuador])
    db.add_all([Warehouse(id=1, country_id=1), Warehouse(id=2, country_id=2)])
    db.add_all([Farm(id=1, name="Fazenda", location="Brazil", country_id=1),
                Farm(id=2, name="Zaruma", location="Ecuador", country_id=2)])
    db.add_all([Sensor(id=1, description="BR sensor", mqtt_topic="bresil/entrepot1/mesures", warehouse_id=1),
                Sensor(id=2, description="EC sensor", mqtt_topic="equateur/entrepot1/mesures", warehouse_id=2)])
    db.commit()
    return {"brazil": brazil, "ecuador": ecuador}


def add_batch(db, warehouse_id=1, farm_id=1, age_days=10, code=None) -> Batch:
    code = code or f"LOT-T-{db.query(Batch).count() + 1:03d}"
    batch = Batch(code=code, storage_date=days_ago(age_days), warehouse_id=warehouse_id, farm_id=farm_id)
    db.add(batch)
    db.commit()
    return batch


def add_measurement(db, sensor_id=1, temperature=29.0, humidity=55.0, minutes_ago=0, batch_id=None) -> Measurement:
    m = Measurement(sensor_id=sensor_id, temperature=temperature, humidity=humidity, batch_id=batch_id,
                    timestamp=datetime.now(timezone.utc) - timedelta(minutes=minutes_ago))
    db.add(m)
    db.commit()
    return m
