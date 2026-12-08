from unittest.mock import patch

from app.models import Alert, Country
from app.services import alert_lifecycle
from app.services.alerts import evaluate_quality
from app.services.email import build_summary_email
from tests.conftest import add_batch, add_measurement


# --- Quality scale (pure) ----------------------------------------------------

def _country():
    return Country(name="Brazil", ideal_temperature=29, temperature_threshold=3,
                   ideal_humidity=55, humidity_threshold=2, manager_email="x@y.z")


def test_quality_tiers():
    tiers = lambda t: evaluate_quality(t, 55, _country())[0]["tier"]  # noqa: E731
    assert [tiers(29.5), tiers(30.5), tiers(31.9), tiers(34), tiers(36)] == [
        "excellent", "good", "fair", "low", "critical"]


def test_quality_reason_gives_direction_and_bounds():
    temp = evaluate_quality(25, 55, _country())[0]
    assert temp["direction"] == "too low"
    assert "26.0–32.0" in temp["reason"]


# --- Lifecycle ---------------------------------------------------------------

def test_sync_opens_updates_and_ends(db, world):
    add_measurement(db, sensor_id=1, temperature=40, humidity=55)
    assert alert_lifecycle.sync(db) == {"opened": 1, "updated": 0, "ended": 0}
    assert alert_lifecycle.sync(db) == {"opened": 0, "updated": 0, "ended": 0}  # idempotent

    add_measurement(db, sensor_id=1, temperature=34, humidity=55)  # still out of range, now "low"
    assert alert_lifecycle.sync(db) == {"opened": 0, "updated": 1, "ended": 0}
    [alert] = db.query(Alert).all()
    assert alert.severity == "low"

    add_measurement(db, sensor_id=1, temperature=29, humidity=55)  # back to normal
    assert alert_lifecycle.sync(db) == {"opened": 0, "updated": 0, "ended": 1}
    assert alert.end_date is not None and alert.ended_by == "system"


def test_two_metrics_two_alerts(db, world):
    add_measurement(db, sensor_id=1, temperature=40, humidity=70)
    assert alert_lifecycle.sync(db)["opened"] == 2


def test_expiration_alert_is_deduplicated_by_batch(db, world):
    batch = add_batch(db, age_days=400)
    assert alert_lifecycle.sync(db)["opened"] == 1
    assert alert_lifecycle.sync(db)["opened"] == 0
    [alert] = db.query(Alert).all()
    assert alert.type == "expiration" and alert.measurement_id is None
    assert alert_lifecycle.batch_id_of(alert) == batch.id
    assert alert_lifecycle.country_id_of(db, alert) == 1


def test_sync_by_country_leaves_other_countries_alone(db, world):
    add_measurement(db, sensor_id=1, temperature=40, humidity=55)
    add_measurement(db, sensor_id=2, temperature=40, humidity=60)
    assert alert_lifecycle.sync(db, country_id=1)["opened"] == 1
    assert alert_lifecycle.sync(db, country_id=2)["opened"] == 1
    assert alert_lifecycle.sync(db, country_id=1) == {"opened": 0, "updated": 0, "ended": 0}


def test_manual_end_then_reopened_if_anomaly_persists(client, db, world):
    add_measurement(db, sensor_id=1, temperature=40, humidity=55)
    alert_lifecycle.sync(db)
    alert_id = db.query(Alert).one().id
    r = client.patch(f"/alerts/{alert_id}/end", json={"by": "noa"})
    assert r.status_code == 200 and r.json()["ended_by"] == "noa"
    assert client.patch(f"/alerts/{alert_id}/end").status_code == 404
    assert alert_lifecycle.sync(db)["opened"] == 1


def test_journal_filters_status_and_country(client, db, world):
    add_measurement(db, sensor_id=1, temperature=40, humidity=55)
    add_measurement(db, sensor_id=2, temperature=40, humidity=60)
    alert_lifecycle.sync(db)
    first = db.query(Alert).first().id
    client.patch(f"/alerts/{first}/end")
    assert client.get("/alerts/journal?status=open").json()["total"] == 1
    assert client.get("/alerts/journal?status=ended").json()["total"] == 1
    page = client.get("/alerts/journal?country_id=2").json()
    assert page["total"] == 1
    assert page["items"][0]["measurement"]["sensor"]["warehouse_id"] == 2
    assert client.get("/alerts/journal?status=acknowledged").status_code == 422


# --- E-mail ------------------------------------------------------------------

def test_summary_email_content(db, world):
    batch = add_batch(db, age_days=400)
    from app.services.alerts import compute_alerts
    add_measurement(db, sensor_id=1, temperature=40, humidity=55)
    batches, out_of_range = compute_alerts(db, 1)
    anomalies = [(m, a) for m, _r, _s, found in out_of_range for a in found]
    subject, body = build_summary_email(world["brazil"], batches, anomalies)
    assert "Brazil" in subject and "1 expired batch(es)" in subject
    assert f"Batch #{batch.id}" in body
    assert "BR sensor: temperature too high" in body


def test_notifier_emails_once_per_new_alert(db, world, monkeypatch):
    import app.services.notifier as notifier
    monkeypatch.setattr(notifier, "SessionLocal", lambda: _NoClose(db))
    add_measurement(db, sensor_id=1, temperature=40, humidity=55)
    with patch.object(notifier, "send_email") as send:
        assert notifier.check_and_notify() == 1
        assert notifier.check_and_notify() == 0  # already e-mailed
    assert send.call_args.args[0] == "br@futurekawa.local"
    assert db.query(Alert).one().email_sent_date is not None


def test_notifier_skips_countries_with_alerts_off(db, world, monkeypatch):
    import app.services.notifier as notifier
    monkeypatch.setattr(notifier, "SessionLocal", lambda: _NoClose(db))
    world["brazil"].alerts_activated = False
    db.commit()
    add_measurement(db, sensor_id=1, temperature=40, humidity=55)
    with patch.object(notifier, "send_email") as send:
        assert notifier.check_and_notify() == 0
    send.assert_not_called()


class _NoClose:
    """The notifier closes its session; the test still needs it afterwards."""
    def __init__(self, db):
        self._db = db

    def __getattr__(self, name):
        return getattr(self._db, name)

    def close(self):
        pass
