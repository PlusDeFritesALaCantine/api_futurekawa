"""Business evaluation rules: measurement quality and batch shelf life.

Thresholds come from the `country` row (ideal value ± threshold). The schema has
no per-country shelf life, so it is a constant here.
"""
from datetime import datetime, timezone

from sqlalchemy import func

from app.models import Batch, Country, Measurement, Sensor, Warehouse

SHELF_LIFE_DAYS = 365

# Quality scale, best to worst. Beyond the threshold the measurement is out of
# range; only "low" and "critical" raise an alert (Alerts page + e-mail).
QUALITY_ORDER = ["excellent", "good", "fair", "low", "critical"]
ALERTING_TIERS = {"low", "critical"}
# Beyond this multiple of the threshold, the deviation goes from "low" to "critical".
CRITICAL_MULTIPLIER = 2.0

_METRICS = (("temperature", "°C"), ("humidity", "%"))


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def batch_age_days(storage_date: datetime) -> int:
    return (datetime.now(timezone.utc) - _aware(storage_date)).days


def compute_batch_status(storage_date: datetime) -> str:
    return "expired" if batch_age_days(storage_date) > SHELF_LIFE_DAYS else "ok"


def expiration_reason(batch: Batch) -> str:
    """The message of an expiration alert. It starts with "Batch #<id>": the
    alert table has no batch column, so that prefix is how an open expiration
    alert is matched back to its batch (cf. alert_lifecycle.batch_id_of)."""
    age = batch_age_days(batch.storage_date)
    return (
        f"Batch #{batch.id} expired: stored for {age} days "
        f"(limit {SHELF_LIFE_DAYS} days, exceeded by {age - SHELF_LIFE_DAYS} days)"
    )


def _classify(deviation_abs: float, threshold: float) -> str:
    if deviation_abs <= threshold * 0.25:
        return "excellent"
    if deviation_abs <= threshold * 0.6:
        return "good"
    if deviation_abs <= threshold:
        return "fair"
    if deviation_abs <= threshold * CRITICAL_MULTIPLIER:
        return "low"
    return "critical"


def _ideal_and_threshold(country: Country, metric: str) -> tuple[float, float]:
    if metric == "temperature":
        return country.ideal_temperature, country.temperature_threshold
    return country.ideal_humidity, country.humidity_threshold


def evaluate_quality(temperature: float, humidity: float, country: Country) -> list[dict]:
    """Classifies both metrics; always returns 2 entries
    {"type", "value", "tier", "direction", "reason"}."""
    values = {"temperature": temperature, "humidity": humidity}
    results = []
    for metric, unit in _METRICS:
        value = values[metric]
        ideal, threshold = _ideal_and_threshold(country, metric)
        deviation = value - ideal
        tier = _classify(abs(deviation), threshold)
        if tier in ALERTING_TIERS:
            direction = "too high" if deviation > 0 else "too low"
            reason = (
                f"{metric} {direction}: {value:.1f}{unit} "
                f"(threshold {ideal - threshold:.1f}–{ideal + threshold:.1f}{unit})"
            )
        else:
            direction = None
            reason = f"{metric} {tier}: {value:.1f}{unit} (ideal {ideal:.1f}{unit} ±{threshold:.1f}{unit})"
        results.append({"type": metric, "value": value, "tier": tier, "direction": direction, "reason": reason})
    return results


def evaluate_measurement(temperature: float, humidity: float, country: Country) -> list[dict]:
    """Anomalies requiring an alert ("low" or "critical" tier)."""
    return [a for a in evaluate_quality(temperature, humidity, country) if a["tier"] in ALERTING_TIERS]


def severity_of(anomalies: list[dict]) -> str:
    return "critical" if any(a["tier"] == "critical" for a in anomalies) else "low"


def sensors_with_country(db, country_id: int | None = None) -> dict[int, Country]:
    """sensor id -> country, through sensor -> warehouse -> country."""
    q = (
        db.query(Sensor.id, Country)
        .join(Warehouse, Sensor.warehouse_id == Warehouse.id)
        .join(Country, Warehouse.country_id == Country.id)
    )
    if country_id is not None:
        q = q.filter(Country.id == country_id)
    return {sensor_id: country for sensor_id, country in q.all()}


def latest_measurements(db, sensor_ids=None) -> list[Measurement]:
    """The latest reading of each sensor, optionally restricted to some sensors."""
    sub = db.query(Measurement.sensor_id, func.max(Measurement.timestamp).label("max_ts"))
    if sensor_ids is not None:
        if not sensor_ids:
            return []
        sub = sub.filter(Measurement.sensor_id.in_(list(sensor_ids)))
    sub = sub.group_by(Measurement.sensor_id).subquery()
    return (
        db.query(Measurement)
        .join(sub, (Measurement.sensor_id == sub.c.sensor_id) & (Measurement.timestamp == sub.c.max_ts))
        .all()
    )


def batches_of_country(db, country_id: int | None = None):
    q = db.query(Batch)
    if country_id is not None:
        q = q.join(Warehouse, Batch.warehouse_id == Warehouse.id).filter(Warehouse.country_id == country_id)
    return q


def compute_alerts(db, country_id: int | None = None):
    """Current anomalies: expired batches, and the latest reading of each sensor
    when it is "low"/"critical". Only the latest reading counts: an alert
    reflects the current state, not every past breach.

    Returns ([(batch, reason)], [(measurement, reason, severity, anomalies)]).
    """
    problematic_batches = []
    for batch in batches_of_country(db, country_id).all():
        batch.status = compute_batch_status(batch.storage_date)
        if batch.status == "expired":
            problematic_batches.append((batch, expiration_reason(batch)))

    countries = sensors_with_country(db, country_id)
    out_of_range = []
    for measurement in latest_measurements(db, countries.keys()):
        anomalies = evaluate_measurement(measurement.temperature, measurement.humidity, countries[measurement.sensor_id])
        if anomalies:
            reason = " / ".join(a["reason"] for a in anomalies)
            out_of_range.append((measurement, reason, severity_of(anomalies), anomalies))
    return problematic_batches, out_of_range
