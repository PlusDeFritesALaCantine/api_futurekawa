"""Sensor readings. Bounded and filtered in SQL, {items, total, limit, offset} envelope."""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Measurement, Sensor, Warehouse
from app.schemas import MeasurementOut, MeasurementPage
from app.services.alerts import latest_measurements, sensors_with_country

router = APIRouter(prefix="/measurements", tags=["measurements"])

DEFAULT_LIMIT = 100
MAX_LIMIT = 1000


@router.get("", response_model=MeasurementPage)
def list_measurements(
    country_id: Optional[int] = Query(None),
    warehouse_id: Optional[int] = Query(None),
    sensor_id: Optional[int] = Query(None),
    batch_id: Optional[int] = Query(None),
    start: Optional[datetime] = Query(None, description="Lower bound on timestamp (inclusive)"),
    end: Optional[datetime] = Query(None, description="Upper bound on timestamp (inclusive)"),
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    q = db.query(Measurement)
    if country_id is not None or warehouse_id is not None:
        q = q.join(Sensor, Measurement.sensor_id == Sensor.id).join(Warehouse, Sensor.warehouse_id == Warehouse.id)
        if country_id is not None:
            q = q.filter(Warehouse.country_id == country_id)
        if warehouse_id is not None:
            q = q.filter(Warehouse.id == warehouse_id)
    if sensor_id is not None:
        q = q.filter(Measurement.sensor_id == sensor_id)
    if batch_id is not None:
        q = q.filter(Measurement.batch_id == batch_id)
    if start:
        q = q.filter(Measurement.timestamp >= start)
    if end:
        q = q.filter(Measurement.timestamp <= end)
    total = q.count()
    items = q.order_by(desc(Measurement.timestamp)).offset(offset).limit(limit).all()
    return MeasurementPage(items=items, total=total, limit=limit, offset=offset)


@router.get("/latest", response_model=list[MeasurementOut])
def latest_per_sensor(country_id: Optional[int] = Query(None), db: Session = Depends(get_db)):
    sensor_ids = sensors_with_country(db, country_id).keys() if country_id is not None else None
    return latest_measurements(db, sensor_ids)
