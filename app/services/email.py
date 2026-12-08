"""Build and send the alert summary e-mail (specification III.4).

One e-mail per country and per check cycle: expired batches, then the
temperature/humidity state of each sensor based on its latest reading.
Locally the SMTP server is Mailpit: e-mails never reach real addresses.
"""
import os
import smtplib
from email.message import EmailMessage

from app.models import Batch, Country, Measurement

SMTP_HOST = os.getenv("SMTP_HOST", "localhost")
SMTP_PORT = int(os.getenv("SMTP_PORT", "1025"))
SMTP_FROM = os.getenv("SMTP_FROM", "alerts@futurekawa.local")


def build_summary_email(
    country: Country,
    problematic_batches: list[tuple[Batch, str]],
    threshold_anomalies: list[tuple[Measurement, dict]],
) -> tuple[str, str]:
    subject = (
        f"[FutureKawa] Alert summary {country.name} — {len(problematic_batches)} expired batch(es), "
        f"{len(threshold_anomalies)} threshold(s) exceeded"
    )
    lines = ["Hello,", "", f"Summary of active alerts for {country.name}:", "",
             f"Expired batches ({len(problematic_batches)}):"]
    if not problematic_batches:
        lines.append("  - None.")
    for batch, reason in problematic_batches:
        farm = batch.farm.name if batch.farm else "?"
        lines.append(f"  - Batch #{batch.id} ({farm}, warehouse #{batch.warehouse_id}): {reason}")
    lines += ["", f"Storage thresholds exceeded ({len(threshold_anomalies)}):"]
    if not threshold_anomalies:
        lines.append("  - None.")
    for measurement, anomaly in threshold_anomalies:
        sensor = measurement.sensor.description if measurement.sensor else f"sensor #{measurement.sensor_id}"
        lines.append(f"  - {sensor}: {anomaly['reason']} (read on {measurement.timestamp})")
    lines += ["", "Please check these items as soon as possible.", "",
              "-- FutureKawa monitoring platform (periodic summary)"]
    return subject, "\n".join(lines)


def send_email(recipient: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = SMTP_FROM
    message["To"] = recipient
    message.set_content(body)
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=5) as smtp:
        smtp.send_message(message)
