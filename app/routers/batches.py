from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Batch, Farm, Measurement, Warehouse
from app.schemas import BatchCreate, BatchOut, BatchUpdate, MeasurementOut
from app.services.alerts import batches_of_country, compute_batch_status

router = APIRouter(prefix="/batches", tags=["batches"])


def _get(db: Session, batch_id: int) -> Batch:
    batch = db.get(Batch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch not found")
    return batch


def _check_refs(db: Session, fields: dict) -> None:
    """A batch's warehouse and farm must exist and be in the same country."""
    warehouse = db.get(Warehouse, fields["warehouse_id"]) if fields.get("warehouse_id") is not None else None
    farm = db.get(Farm, fields["farm_id"]) if fields.get("farm_id") is not None else None
    if "warehouse_id" in fields and warehouse is None:
        raise HTTPException(status_code=422, detail="Unknown warehouse")
    if "farm_id" in fields and farm is None:
        raise HTTPException(status_code=422, detail="Unknown farm")
    if warehouse and farm and warehouse.country_id != farm.country_id:
        raise HTTPException(status_code=422, detail="Warehouse and farm are in different countries")


def _out(batch: Batch) -> Batch:
    batch.status = compute_batch_status(batch.storage_date)
    return batch


@router.post("", response_model=BatchOut, status_code=201)
def create_batch(body: BatchCreate, db: Session = Depends(get_db)):
    fields = body.model_dump()
    fields["code"] = fields["code"].strip()
    if db.query(Batch.id).filter(Batch.code == fields["code"]).first():
        raise HTTPException(status_code=409, detail=f"Batch {fields['code']} already exists")
    _check_refs(db, fields)
    batch = Batch(**fields, status=compute_batch_status(body.storage_date))
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return batch


@router.get("", response_model=list[BatchOut])
def list_batches(country_id: Optional[int] = Query(None), db: Session = Depends(get_db)):
    batches = batches_of_country(db, country_id).order_by(Batch.storage_date.asc(), Batch.id).all()
    return [_out(b) for b in batches]


@router.get("/{batch_id}", response_model=BatchOut)
def get_batch(batch_id: int, db: Session = Depends(get_db)):
    return _out(_get(db, batch_id))


@router.get("/{batch_id}/measurements", response_model=list[MeasurementOut])
def list_batch_measurements(batch_id: int, db: Session = Depends(get_db)):
    _get(db, batch_id)
    return (
        db.query(Measurement).filter(Measurement.batch_id == batch_id)
        .order_by(Measurement.timestamp.desc()).all()
    )


@router.patch("/{batch_id}", response_model=BatchOut)
def update_batch(batch_id: int, update: BatchUpdate, db: Session = Depends(get_db)):
    batch = _get(db, batch_id)
    fields = update.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(status_code=400, detail="No field to modify")
    _check_refs(db, {"warehouse_id": batch.warehouse_id, "farm_id": batch.farm_id, **fields})
    for key, value in fields.items():
        setattr(batch, key, value)
    batch.status = compute_batch_status(batch.storage_date)
    db.commit()
    db.refresh(batch)
    return batch


@router.delete("/{batch_id}", status_code=204)
def delete_batch(batch_id: int, db: Session = Depends(get_db)):
    batch = _get(db, batch_id)
    # Measurements keep existing (they belong to the sensor), only unlinked.
    db.query(Measurement).filter(Measurement.batch_id == batch_id).update({"batch_id": None})
    db.delete(batch)
    db.commit()
