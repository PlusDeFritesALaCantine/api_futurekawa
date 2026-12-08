"""Alert summary e-mail trigger (specification III.4).

Every ALERT_CHECK_INTERVAL_SECONDS (and on POST /alerts/notify), for each country
with alerts activated: align the alert table, then e-mail the country manager if
some open alert has no email_sent_date yet. Deduplication is carried by
alert.email_sent_date, so it survives a restart.
"""
import logging

from app.database import SessionLocal
from app.models import Country
from app.services import alert_lifecycle
from app.services.alerts import compute_alerts
from app.services.email import SMTP_HOST, SMTP_PORT, build_summary_email, send_email

logger = logging.getLogger(__name__)


def check_and_notify() -> int:
    """Returns the number of summaries actually sent."""
    db = SessionLocal()
    sent = 0
    try:
        for country in db.query(Country).order_by(Country.id).all():
            if not country.alerts_activated:
                continue
            alert_lifecycle.sync(db, country.id)
            to_notify = alert_lifecycle.alerts_pending_email(db, country.id)
            if not to_notify:
                continue
            problematic_batches, out_of_range = compute_alerts(db, country.id)
            anomalies = [(m, a) for m, _r, _s, found in out_of_range for a in found]
            subject, body = build_summary_email(country, problematic_batches, anomalies)
            try:
                send_email(country.manager_email, subject, body)
            except OSError as exc:
                logger.warning("SMTP unreachable (%s:%s), retried next cycle: %s", SMTP_HOST, SMTP_PORT, exc)
                return sent
            except Exception:
                logger.exception("Failed to send the alert summary for %s", country.name)
                continue
            logger.info("Alert summary sent for %s to %s", country.name, country.manager_email)
            alert_lifecycle.mark_emailed(db, to_notify)
            sent += 1
    finally:
        db.close()
    return sent
