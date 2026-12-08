"""Normalised schema (2026-12-08), as specified by the team:

    country ─┬─ warehouse ─┬─ sensor ── measurement ── alert
             │             └─ batch ───┘
             └─ farm ──────────┘

Integer identity keys everywhere. A country has no slug and no shelf life: the
API identifies countries by id and the shelf life is a constant
(services/alerts.SHELF_LIFE_DAYS). An alert only points to a measurement; its
country/warehouse are reached through measurement -> sensor -> warehouse.
"""
from sqlalchemy import (
    Boolean, Column, DateTime, Float, ForeignKey, Identity, Integer, String, func,
)
from sqlalchemy.orm import relationship

from app.database import Base


def _pk():
    # BY DEFAULT (not ALWAYS): the data migration inserts explicit ids.
    return Column(Integer, Identity(always=False), primary_key=True)


def _fk(target: str) -> ForeignKey:
    return ForeignKey(target, deferrable=True, initially="IMMEDIATE")


class Country(Base):
    __tablename__ = "country"

    id = _pk()
    name = Column(String(60), nullable=False)
    ideal_temperature = Column(Float, nullable=False)
    temperature_threshold = Column(Float, nullable=False)
    ideal_humidity = Column(Float, nullable=False)
    humidity_threshold = Column(Float, nullable=False)
    manager_email = Column(String(120), nullable=False)
    alerts_activated = Column(Boolean, nullable=False, default=True, server_default="true")
    last_updated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Warehouse(Base):
    __tablename__ = "warehouse"

    id = _pk()
    address = Column(String(200))
    country_id = Column(Integer, _fk("country.id"))

    country = relationship("Country")


class Farm(Base):
    __tablename__ = "farm"

    id = _pk()
    name = Column(String(100))
    location = Column(String(255), nullable=False)
    country_id = Column(Integer, _fk("country.id"))


class Sensor(Base):
    __tablename__ = "sensor"

    id = _pk()
    description = Column(String(255), nullable=False)
    mqtt_topic = Column(String(255), nullable=False)
    warehouse_id = Column(Integer, _fk("warehouse.id"))

    warehouse = relationship("Warehouse")


class Batch(Base):
    __tablename__ = "batch"

    id = _pk()
    code = Column(String(20), nullable=False, unique=True)  # business name, e.g. LOT-BR-001
    storage_date = Column(DateTime(timezone=True), nullable=False)
    status = Column(String(20), default="ok", server_default="ok")
    warehouse_id = Column(Integer, _fk("warehouse.id"))
    farm_id = Column(Integer, _fk("farm.id"))

    warehouse = relationship("Warehouse")
    farm = relationship("Farm")


class Measurement(Base):
    __tablename__ = "measurement"

    id = _pk()
    temperature = Column(Float, nullable=False)
    humidity = Column(Float, nullable=False)
    timestamp = Column(DateTime(timezone=True), server_default=func.now())
    sensor_id = Column(Integer, _fk("sensor.id"))
    batch_id = Column(Integer, _fk("batch.id"))

    sensor = relationship("Sensor")


class Alert(Base):
    __tablename__ = "alert"

    id = _pk()
    type = Column(String(20), nullable=False)
    severity = Column(String(20), nullable=False)
    message = Column(String(255), nullable=False)
    start_date = Column(DateTime(timezone=True), server_default=func.now())
    end_date = Column(DateTime(timezone=True))
    email_sent_date = Column(DateTime(timezone=True))
    ended_by = Column(String(120))
    measurement_id = Column(Integer, _fk("measurement.id"))

    measurement = relationship("Measurement")
