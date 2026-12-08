from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import (
    AlertEndIn, AlertOut, AlertPage, AlertsResponse, AlertSyncOut, BatchAlert, MeasurementAlert,
)
from app.services import alert_lifecycle
from app.services.alerts import compute_alerts

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("", response_model=AlertsResponse)
def current_alerts(country_id: Optional[int] = Query(None), db: Session = Depends(get_db)):
    """Computed view of the current anomalies. History: GET /alerts/journal."""
    problematic_batches, out_of_range = compute_alerts(db, country_id)
    return AlertsResponse(
        problematic_batches=[BatchAlert(batch=b, reason=r) for b, r in problematic_batches],
        out_of_range_measurements=[
            MeasurementAlert(measurement=m, reason=r, severity=s) for m, r, s, _ in out_of_range
        ],
    )


@router.get("/journal", response_model=AlertPage)
def alert_journal(
    country_id: Optional[int] = Query(None),
    status: Optional[str] = Query(None, pattern="^(open|ended)$"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    items, total = alert_lifecycle.list_alerts(db, country_id, status, limit, offset)
    return AlertPage(items=items, total=total, limit=limit, offset=offset)


@router.post("/sync", response_model=AlertSyncOut)
def sync_alerts(country_id: Optional[int] = Query(None), db: Session = Depends(get_db)):
    """Aligns the alert table with the current readings (also done every cycle)."""
    return AlertSyncOut(**alert_lifecycle.sync(db, country_id))


@router.patch("/{alert_id}/end", response_model=AlertOut)
def end_alert(alert_id: int, body: AlertEndIn | None = None, db: Session = Depends(get_db)):
    alert = alert_lifecycle.end(db, alert_id, body.by if body else None)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found or already ended")
    return alert


@router.post("/notify")
def notify_now():
    """Immediate check + e-mail send, outside the periodic cycle (demo)."""
    from app.services.notifier import check_and_notify
    return {"emails_sent": check_and_notify()}
