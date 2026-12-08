"""Lifecycle of persisted alerts: opening, update, end.

    current computed state  ->  sync()  ->  alert table

sync() is idempotent: an anomaly without an open alert opens one, an open alert
whose anomaly is still there is updated, an open alert whose anomaly is gone is
ended (end_date). "Open" means end_date IS NULL.

The schema has no dedup column and no country/batch column on `alert`, so an
alert is identified in code:
  - measurement anomaly: (type, sensor of its measurement)
  - expiration:          ("expiration", batch id parsed from "Batch #<id>" in the message)
Without a unique index, two concurrent sync() runs could open a duplicate; only
the API's single periodic loop calls it.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from app.models import Alert, Batch
from app.services.alerts import compute_alerts

_BATCH_REF = re.compile(r"^Batch #(\d+)\b")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def batch_id_of(alert: Alert) -> int | None:
    match = _BATCH_REF.match(alert.message or "")
    return int(match.group(1)) if match else None


def key_of(alert: Alert) -> tuple | None:
    if alert.type == "expiration":
        batch_id = batch_id_of(alert)
        return ("expiration", batch_id) if batch_id is not None else None
    if alert.measurement is not None:
        return (alert.type, alert.measurement.sensor_id)
    return None


def country_id_of(db, alert: Alert) -> int | None:
    """Country of an alert: measurement -> sensor -> warehouse, or the batch's
    warehouse for an expiration alert."""
    if alert.measurement is not None and alert.measurement.sensor is not None:
        warehouse = alert.measurement.sensor.warehouse
        return warehouse.country_id if warehouse else None
    batch_id = batch_id_of(alert)
    if batch_id is not None:
        batch = db.get(Batch, batch_id)
        if batch is not None and batch.warehouse is not None:
            return batch.warehouse.country_id
    return None


def _expected(db, country_id: int | None) -> dict[tuple, dict]:
    problematic_batches, out_of_range = compute_alerts(db, country_id)
    expected: dict[tuple, dict] = {}
    for batch, reason in problematic_batches:
        expected[("expiration", batch.id)] = {
            "type": "expiration", "severity": "critical", "message": reason[:255], "measurement_id": None,
        }
    for measurement, _reason, _severity, anomalies in out_of_range:
        for anomaly in anomalies:
            expected[(anomaly["type"], measurement.sensor_id)] = {
                "type": anomaly["type"],
                "severity": "critical" if anomaly["tier"] == "critical" else "low",
                "message": anomaly["reason"][:255],
                "measurement_id": measurement.id,
            }
    return expected


def open_alerts(db, country_id: int | None = None) -> list[Alert]:
    rows = db.query(Alert).filter(Alert.end_date.is_(None)).all()
    if country_id is None:
        return rows
    return [a for a in rows if country_id_of(db, a) == country_id]


def sync(db, country_id: int | None = None) -> dict[str, int]:
    expected = _expected(db, country_id)
    existing = {}
    for alert in open_alerts(db, country_id):
        key = key_of(alert)
        if key is not None:
            existing.setdefault(key, alert)

    opened = updated = ended = 0
    for key, fields in expected.items():
        alert = existing.get(key)
        if alert is None:
            db.add(Alert(start_date=_now(), **fields))
            opened += 1
        elif (alert.severity, alert.message, alert.measurement_id) != (
            fields["severity"], fields["message"], fields["measurement_id"]
        ):
            alert.severity = fields["severity"]
            alert.message = fields["message"]
            alert.measurement_id = fields["measurement_id"]
            updated += 1
    for key, alert in existing.items():
        if key not in expected:
            alert.end_date = _now()
            alert.ended_by = "system"
            ended += 1
    db.commit()
    return {"opened": opened, "updated": updated, "ended": ended}


def list_alerts(db, country_id=None, status=None, limit=100, offset=0) -> tuple[list[Alert], int]:
    q = db.query(Alert)
    if status == "open":
        q = q.filter(Alert.end_date.is_(None))
    elif status == "ended":
        q = q.filter(Alert.end_date.isnot(None))
    rows = q.order_by(Alert.start_date.desc(), Alert.id.desc()).all()
    if country_id is not None:
        # shortcut: country is derived per row in Python (no country column on alert);
        # fine for hundreds of alerts, move to a SQL join if the table grows large.
        rows = [a for a in rows if country_id_of(db, a) == country_id]
    return rows[offset:offset + limit], len(rows)


def end(db, alert_id: int, by: str | None = None) -> Alert | None:
    """Manual end from the site. If the anomaly persists, the next cycle opens
    a new alert: clicking does not make a warehouse fine."""
    alert = db.get(Alert, alert_id)
    if alert is None or alert.end_date is not None:
        return None
    alert.end_date = _now()
    alert.ended_by = by
    db.commit()
    db.refresh(alert)
    return alert


def mark_emailed(db, alerts: list[Alert]) -> None:
    timestamp = _now()
    for alert in alerts:
        alert.email_sent_date = timestamp
    db.commit()


def alerts_pending_email(db, country_id: int) -> list[Alert]:
    """Open alerts of a country whose e-mail has not been sent yet."""
    return [a for a in open_alerts(db, country_id) if a.email_sent_date is None]
