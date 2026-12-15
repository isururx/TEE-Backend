import html
import logging
import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional, TYPE_CHECKING
from dotenv import load_dotenv

if TYPE_CHECKING:
    from app.db.models.inventory_items import InventoryItem

load_dotenv()

logger = logging.getLogger(__name__)

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM_EMAIL = os.getenv("SMTP_FROM_EMAIL", SMTP_USER)
ALERT_RECIPIENT_EMAIL = os.getenv("ALERT_RECIPIENT_EMAIL", SMTP_USER)


def send_email(
    to_email: str,
    subject: str,
    body: str,
    html_body: Optional[str] = None,
) -> bool:
    """Send an email using configured SMTP settings. Returns True if sent, False otherwise."""
    if not to_email:
        logger.warning("No recipient email provided; skipping email '%s'.", subject)
        return False

    if not SMTP_USER or not SMTP_PASSWORD:
        logger.warning(
            "SMTP credentials not configured; skipping email '%s' to %s.",
            subject,
            to_email,
        )
        return False

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = SMTP_FROM_EMAIL or SMTP_USER
    msg["To"] = to_email

    msg.attach(MIMEText(body, "plain"))
    if html_body:
        msg.attach(MIMEText(html_body, "html"))

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(msg["From"], [to_email], msg.as_string())
        return True
    except Exception as exc:
        logger.error("Failed to send email '%s' to %s: %s", subject, to_email, exc)
        return False


def send_low_stock_alert(
    item: "InventoryItem",
    recipient_email: Optional[str] = None,
) -> bool:
    """Format and send a low stock alert email for an inventory item."""
    target_email = recipient_email or ALERT_RECIPIENT_EMAIL
    subject = f"[Low Stock Alert] {item.name} ({item.quantity} {item.unit} remaining)"

    supplier = getattr(item, "supplier", None)
    supplier_name = getattr(supplier, "name", None) if supplier else None
    supplier_line = f"\nSupplier: {supplier_name}" if supplier_name else ""

    body = (
        f"Low Stock Alert\n\n"
        f"Item: {item.name}\n"
        f"Category: {item.category}\n"
        f"Current Quantity: {item.quantity} {item.unit}\n"
        f"Minimum Threshold: {item.min_threshold} {item.unit}"
        f"{supplier_line}\n\n"
        f"Please restock this item promptly."
    )

    escaped_name = html.escape(str(item.name))
    escaped_category = html.escape(str(item.category))
    escaped_unit = html.escape(str(item.unit))
    supplier_html = (
        f"<li><strong>Supplier:</strong> {html.escape(str(supplier_name))}</li>"
        if supplier_name
        else ""
    )

    html_body = (
        f"<html><body>"
        f"<h3>Low Stock Alert</h3>"
        f"<p>The following inventory item has reached or fallen below its minimum threshold:</p>"
        f"<ul>"
        f"<li><strong>Item:</strong> {escaped_name}</li>"
        f"<li><strong>Category:</strong> {escaped_category}</li>"
        f"<li><strong>Current Quantity:</strong> {item.quantity} {escaped_unit}</li>"
        f"<li><strong>Minimum Threshold:</strong> {item.min_threshold} {escaped_unit}</li>"
        f"{supplier_html}"
        f"</ul>"
        f"<p>Please restock this item promptly.</p>"
        f"</body></html>"
    )

    return send_email(
        to_email=target_email,
        subject=subject,
        body=body,
        html_body=html_body,
    )

