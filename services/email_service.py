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


def send_account_status_email(
    recipient_email: str,
    username: str,
    approved: bool,
    role: str = "Worker",
) -> None:
    """Send a branded HTML email notifying a user whether their registration was approved or rejected."""
    safe_user = html.escape(username)
    safe_role = html.escape(role)

    if approved:
        subject = "TEE Estate System - Your Account Has Been Approved"
        header_bg = "linear-gradient(135deg,#1B5E20,#2E7D32)"
        heading = "Account Approved"
        badge_bg = "#DCFCE7"
        badge_color = "#166534"
        badge_text = "Approved"
        body_text = (
            f"Hello {username},\n\n"
            f"Great news! Your TEE Estate System account ({role}) has been approved by an administrator.\n"
            "You can now sign in to the platform using your registered username and password.\n"
        )
        message_html = (
            f"Great news! Your <strong>TEE Estate System</strong> account has been approved by an administrator. "
            f"You can now sign in using your registered credentials."
        )
        footer_note = "Welcome aboard! If you have any trouble signing in, please contact your estate administrator."
    else:
        subject = "TEE Estate System - Registration Status Update"
        header_bg = "linear-gradient(135deg,#991B1B,#DC2626)"
        heading = "Registration Not Approved"
        badge_bg = "#FEE2E2"
        badge_color = "#991B1B"
        badge_text = "Rejected"
        body_text = (
            f"Hello {username},\n\n"
            f"Thank you for registering with the TEE Estate System ({role}).\n"
            "Unfortunately, your account registration was not approved by an administrator at this time.\n"
            "If you believe this was a mistake, please contact your estate administrator.\n"
        )
        message_html = (
            f"Thank you for registering with the <strong>TEE Estate System</strong>. "
            f"Unfortunately, your account registration was not approved by an administrator at this time."
        )
        footer_note = "If you believe this was a mistake or need assistance, please contact your estate administrator."

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["To"] = recipient_email
    msg.set_content(body_text)
    msg.add_alternative(
        f"""\
<!DOCTYPE html>
<html>
  <body style="margin:0;padding:24px;background:#f4f7f4;font-family:Arial,Helvetica,sans-serif;color:#1f2937;">
    <div style="max-width:560px;margin:0 auto;background:#ffffff;border-radius:12px;overflow:hidden;border:1px solid #e5e7eb;">
      <div style="background:{header_bg};padding:24px 28px;color:#ffffff;">
        <h1 style="margin:0;font-size:20px;">{heading}</h1>
        <p style="margin:6px 0 0;font-size:13px;opacity:0.9;">TEE Estate Management &amp; Disease Detection Platform</p>
      </div>
      <div style="padding:24px 28px;">
        <p style="margin:0 0 14px;font-size:15px;">Hello <strong>{safe_user}</strong>,</p>
        <p style="margin:0 0 18px;font-size:14px;line-height:1.5;color:#4b5563;">
          {message_html}
        </p>
        <div style="background:#f9fafb;border:1px solid #e5e7eb;border-radius:8px;padding:14px 18px;margin-bottom:18px;">
          <p style="margin:0 0 6px;font-size:13px;"><strong>Username:</strong> {safe_user}</p>
          <p style="margin:0 0 6px;font-size:13px;"><strong>Role:</strong> {safe_role}</p>
          <p style="margin:0;font-size:13px;"><strong>Status:</strong> <span style="display:inline-block;padding:2px 10px;border-radius:999px;background:{badge_bg};color:{badge_color};font-weight:600;font-size:12px;">{badge_text}</span></p>
        </div>
        <p style="margin:0;font-size:13px;color:#6b7280;line-height:1.5;">
          {footer_note}
        </p>
      </div>
    </div>
  </body>
</html>
""",
        subtype="html",
    )
    _send_email(msg)


def send_profile_updated_email(
    recipient_email: str,
    username: str,
    changed_fields: list[str],
) -> None:
    """Send a branded HTML email when an administrator updates a user's profile."""
    safe_user = html.escape(username)
    changes_text = ", ".join(changed_fields)
    changes_items = "".join(f"<li style='margin:4px 0;'>{html.escape(item)}</li>" for item in changed_fields)

    msg = EmailMessage()
    msg["Subject"] = "TEE Estate System - Your Profile Was Updated"
    msg["To"] = recipient_email
    msg.set_content(
        f"Hello {username},\n\n"
        "An administrator has updated your TEE Estate System profile.\n"
        f"Updated details: {changes_text}\n\n"
        "If you did not expect these changes, please contact your estate administrator.\n"
    )
    msg.add_alternative(
        f"""\
<!DOCTYPE html>
<html>
  <body style="margin:0;padding:24px;background:#f4f7f4;font-family:Arial,Helvetica,sans-serif;color:#1f2937;">
    <div style="max-width:560px;margin:0 auto;background:#ffffff;border-radius:12px;overflow:hidden;border:1px solid #e5e7eb;">
      <div style="background:linear-gradient(135deg,#1B5E20,#2E7D32);padding:24px 28px;color:#ffffff;">
        <h1 style="margin:0;font-size:20px;">Profile Updated</h1>
        <p style="margin:6px 0 0;font-size:13px;opacity:0.9;">TEE Estate Management &amp; Disease Detection Platform</p>
      </div>
      <div style="padding:24px 28px;">
        <p style="margin:0 0 14px;font-size:15px;">Hello <strong>{safe_user}</strong>,</p>
        <p style="margin:0 0 14px;font-size:14px;line-height:1.5;color:#4b5563;">
          An administrator has updated your profile details. Summary of changes:
        </p>
        <ul style="background:#f0f7f1;border:1px solid #bbf7d0;border-radius:8px;padding:14px 24px;margin:0 0 18px;font-size:13px;color:#1f2937;">
          {changes_items}
        </ul>
        <p style="margin:0;font-size:13px;color:#6b7280;line-height:1.5;">
          If you did not expect these changes, please contact your estate administrator.
        </p>
      </div>
    </div>
  </body>
</html>
""",
        subtype="html",
    )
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
