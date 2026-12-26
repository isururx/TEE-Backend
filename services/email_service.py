import html
import logging
import os
import smtplib
from email.message import EmailMessage
from email.utils import formataddr
from typing import Optional, TYPE_CHECKING
from dotenv import load_dotenv

if TYPE_CHECKING:
    from app.db.models.inventory_items import InventoryItem

load_dotenv()

logger = logging.getLogger(__name__)


def _send_email(msg: EmailMessage) -> None:
    """Send an EmailMessage through the configured SMTP server."""
    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER")
    smtp_password = os.getenv("SMTP_PASSWORD")
    from_name = os.getenv("SMTP_FROM_NAME", "TEE Estate System")
    from_email = os.getenv("SMTP_FROM_EMAIL") or smtp_user

    if not smtp_user or not smtp_password:
        raise RuntimeError("SMTP credentials are not configured")

    msg["From"] = f"{from_name} <{from_email}>"

    with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
        server.starttls()
        server.login(smtp_user, smtp_password)
        server.send_message(msg)


def send_otp_email(recipient_email: str, otp: str, purpose: str = "2FA") -> None:
    """Send a six-digit OTP email through the configured SMTP server."""
    if purpose == "password reset":
        subject = "TEE Estate System - Password Reset Code"
        intro = "Use this code to reset your TEE Estate System password:"
    elif purpose == "registration":
        subject = "TEE Estate System - Email Verification Code"
        intro = "Use this code to verify your email and complete your TEE Estate System registration:"
    else:
        subject = "TEE Estate System - Your 2FA Verification Code"
        intro = "Your TEE Estate System verification code is:"

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["To"] = recipient_email
    msg.set_content(
        f"{intro} {otp}\n\n"
        "This code will expire in 5 minutes.\n"
        "If you did not request this code, please ignore this email."
    )
    _send_email(msg)

def send_low_stock_alert(
    item: "InventoryItem",
    recipient_email: Optional[str] = None,
) -> bool:
    """Format and send a low stock alert email for an inventory item."""
    target_email = (
        recipient_email
        or os.getenv("ALERT_RECIPIENT_EMAIL")
        or os.getenv("SMTP_USER")
    )
    if not target_email:
        logger.warning("Low stock alert skipped: no recipient email configured")
        return False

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

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["To"] = target_email
    msg.set_content(body)
    msg.add_alternative(html_body, subtype="html")
    _send_email(msg)
    return True



def send_welcome_credentials_email(
    recipient_email: str,
    username: str,
    temporary_password: str,
    role: str = "Worker",
) -> None:
    """Send a styled welcome email with username and temporary password."""
    safe_user = html.escape(username)
    safe_email = html.escape(recipient_email)
    safe_pw = html.escape(temporary_password)
    safe_role = html.escape(role)

    msg = EmailMessage()
    msg["Subject"] = "Welcome to TEE Estate System - Your Account Credentials"
    msg["To"] = recipient_email
    msg.set_content(
        f"Welcome to TEE Estate System, {username}!\n\n"
        "Your account has been created by an administrator.\n\n"
        f"Role: {role}\n"
        f"Username: {username}\n"
        f"Email: {recipient_email}\n"
        f"Temporary Password: {temporary_password}\n\n"
        "Please sign in and change your temporary password from your Profile page as soon as possible.\n"
    )
    msg.add_alternative(
        f"""\
<!DOCTYPE html>
<html>
  <body style="margin:0;padding:24px;background:#f4f7f4;font-family:Arial,Helvetica,sans-serif;color:#1f2937;">
    <div style="max-width:560px;margin:0 auto;background:#ffffff;border-radius:12px;overflow:hidden;border:1px solid #e5e7eb;">
      <div style="background:linear-gradient(135deg,#1B5E20,#2E7D32);padding:24px 28px;color:#ffffff;">
        <h1 style="margin:0;font-size:20px;">Welcome to TEE Estate System</h1>
        <p style="margin:6px 0 0;font-size:13px;opacity:0.9;">Tea Estate Management &amp; Disease Detection Platform</p>
      </div>
      <div style="padding:24px 28px;">
        <p style="margin:0 0 14px;font-size:15px;">Hello <strong>{safe_user}</strong>,</p>
        <p style="margin:0 0 18px;font-size:14px;line-height:1.5;color:#4b5563;">
          Your account has been created by an administrator. You can sign in using the credentials below:
        </p>
        <div style="background:#f0f7f1;border:1px solid #bbf7d0;border-radius:8px;padding:16px 18px;margin-bottom:18px;">
          <p style="margin:0 0 8px;font-size:13px;"><strong>Role:</strong> {safe_role}</p>
          <p style="margin:0 0 8px;font-size:13px;"><strong>Username:</strong> {safe_user}</p>
          <p style="margin:0 0 8px;font-size:13px;"><strong>Email:</strong> {safe_email}</p>
          <p style="margin:0;font-size:13px;"><strong>Temporary Password:</strong> <code style="background:#ffffff;padding:2px 6px;border-radius:4px;border:1px solid #d1d5db;">{safe_pw}</code></p>
        </div>
        <p style="margin:0;font-size:13px;color:#6b7280;line-height:1.5;">
          For your security, please log in and change your temporary password from your <strong>Profile</strong> page.
        </p>
      </div>
    </div>
  </body>
</html>
""",
        subtype="html",
    )
    _send_email(msg)
