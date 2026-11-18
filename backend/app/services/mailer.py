"""Send short service emails (password reset codes) from Tally's own Gmail inbox over SMTP.
The same app password that reads alerts over IMAP also sends; nothing else is sent from it."""
import smtplib
import ssl
from email.message import EmailMessage

from app.config import Settings


class MailNotConfigured(Exception):
    pass


def send(settings: Settings, to: str, subject: str, text: str) -> None:
    if not settings.imap_password:
        raise MailNotConfigured("Email sending is not set up")
    msg = EmailMessage()
    msg["From"] = f"Tally <{settings.inbox_address}>"
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    with smtplib.SMTP_SSL(settings.smtp_host, 465, context=ssl.create_default_context(), timeout=15) as s:
        s.login(settings.inbox_address, settings.imap_password)
        s.send_message(msg)
