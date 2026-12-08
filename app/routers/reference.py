"""Reference data: countries (with their storage settings), warehouses, farms, sensors."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Country, Farm, Sensor, Warehouse
from app.schemas import CountryOut, CountryUpdate, FarmOut, SensorOut, WarehouseOut

router = APIRouter(tags=["reference"])


@router.get("/countries", response_model=list[CountryOut])
def list_countries(db: Session = Depends(get_db)):
    return db.query(Country).order_by(Country.id).all()


@router.get("/countries/{country_id}", response_model=CountryOut)
def get_country(country_id: int, db: Session = Depends(get_db)):
    country = db.get(Country, country_id)
    if country is None:
        raise HTTPException(status_code=404, detail="Country not found")
    return country


@router.patch("/countries/{country_id}", response_model=CountryOut)
def update_country(country_id: int, update: CountryUpdate, db: Session = Depends(get_db)):
    """Partial update: exclude_unset=True keeps the fields absent from the body."""
    country = db.get(Country, country_id)
    if country is None:
        raise HTTPException(status_code=404, detail="Country not found")
    fields = update.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(status_code=400, detail="No field to modify")
    for key, value in fields.items():
        setattr(country, key, value)
    db.commit()
    db.refresh(country)
    return country


@router.get("/warehouses", response_model=list[WarehouseOut])
def list_warehouses(country_id: Optional[int] = Query(None), db: Session = Depends(get_db)):
    q = db.query(Warehouse)
    if country_id is not None:
        q = q.filter(Warehouse.country_id == country_id)
    return q.order_by(Warehouse.id).all()


@router.get("/farms", response_model=list[FarmOut])
def list_farms(country_id: Optional[int] = Query(None), db: Session = Depends(get_db)):
    q = db.query(Farm)
    if country_id is not None:
        q = q.filter(Farm.country_id == country_id)
    return q.order_by(Farm.id).all()


@router.get("/sensors", response_model=list[SensorOut])
def list_sensors(warehouse_id: Optional[int] = Query(None), db: Session = Depends(get_db)):
    q = db.query(Sensor)
    if warehouse_id is not None:
        q = q.filter(Sensor.warehouse_id == warehouse_id)
    return q.order_by(Sensor.id).all()
