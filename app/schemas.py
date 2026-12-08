from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class _Orm(BaseModel):
    model_config = {"from_attributes": True}


# --- Reference data -------------------------------------------------------

class CountryOut(_Orm):
    id: int
    name: str
    ideal_temperature: float
    temperature_threshold: float
    ideal_humidity: float
    humidity_threshold: float
    manager_email: str
    alerts_activated: bool
    last_updated: Optional[datetime] = None


class CountryUpdate(BaseModel):
    """Partial update: the router applies model_dump(exclude_unset=True), so a
    PATCH carrying one threshold does not reset the others."""
    name: Optional[str] = Field(None, min_length=1, max_length=60)
    ideal_temperature: Optional[float] = Field(None, ge=-50, le=80)
    temperature_threshold: Optional[float] = Field(None, gt=0, le=50)
    ideal_humidity: Optional[float] = Field(None, ge=0, le=100)
    humidity_threshold: Optional[float] = Field(None, gt=0, le=50)
    manager_email: Optional[str] = Field(None, max_length=120, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    alerts_activated: Optional[bool] = None


class WarehouseOut(_Orm):
    id: int
    address: Optional[str] = None
    country_id: Optional[int] = None


class FarmOut(_Orm):
    id: int
    name: Optional[str] = None
    location: str
    country_id: Optional[int] = None


class SensorOut(_Orm):
    id: int
    description: str
    mqtt_topic: str
    warehouse_id: Optional[int] = None


# --- Batches --------------------------------------------------------------

class BatchCreate(BaseModel):
    code: str = Field(min_length=1, max_length=20, pattern=r"\S")
    storage_date: datetime
    warehouse_id: int
    farm_id: int


class BatchUpdate(BaseModel):
    """Partial update (Odoo downstream sync, head office). `status` is not
    editable: it is recomputed from the storage date."""
    storage_date: Optional[datetime] = None
    warehouse_id: Optional[int] = None
    farm_id: Optional[int] = None


class BatchOut(_Orm):
    id: int
    code: str
    storage_date: datetime
    status: str
    warehouse_id: Optional[int] = None
    farm_id: Optional[int] = None
    warehouse: Optional[WarehouseOut] = None
    farm: Optional[FarmOut] = None


# --- Measurements ---------------------------------------------------------

class MeasurementOut(_Orm):
    id: int
    temperature: float
    humidity: float
    timestamp: Optional[datetime] = None
    sensor_id: Optional[int] = None
    batch_id: Optional[int] = None
    sensor: Optional[SensorOut] = None


class MeasurementPage(BaseModel):
    items: list[MeasurementOut]
    total: int
    limit: int
    offset: int


# --- Alerts ---------------------------------------------------------------

class BatchAlert(BaseModel):
    batch: BatchOut
    reason: str


class MeasurementAlert(BaseModel):
    measurement: MeasurementOut
    reason: str
    severity: str


class AlertsResponse(BaseModel):
    """Computed view of the current state (not persisted)."""
    problematic_batches: list[BatchAlert]
    out_of_range_measurements: list[MeasurementAlert]


class AlertOut(_Orm):
    id: int
    type: str
    severity: str
    message: str
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    email_sent_date: Optional[datetime] = None
    ended_by: Optional[str] = None
    measurement_id: Optional[int] = None
    measurement: Optional[MeasurementOut] = None


class AlertPage(BaseModel):
    items: list[AlertOut]
    total: int
    limit: int
    offset: int


class AlertEndIn(BaseModel):
    by: Optional[str] = Field(None, max_length=120)


class AlertSyncOut(BaseModel):
    opened: int
    updated: int
    ended: int
