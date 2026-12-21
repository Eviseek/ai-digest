"""The digest email: subject, message and delivery through Gmail."""

import re
import smtplib
import ssl
from datetime import date, timedelta
from email.message import EmailMessage

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
TIMEOUT_SECONDS = 60

# Not strftime("%b"), which follows the locale.
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

# What render.py adds to untrusted text: a backslash before these characters, then these entities.
ESCAPED = re.compile(r"\\([\\`*_\[\]#])|&(amp|lt|gt);")
ENTITIES = {"amp": "&", "lt": "<", "gt": ">"}

# No text or background colours, so that the mail client's light or dark theme applies.
DOCUMENT = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
</head>
<body>
<div style="max-width: 40em; margin: 0 auto; line-height: 1.5; overflow-wrap: break-word; \
font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif">
{body}
</div>
</body>
</html>
"""
# Inline, because mail clients support few CSS selectors. Opacity mutes in both themes.
FOOTER_STYLE = "font-size: 0.85em; opacity: 0.7"


def subject_for(end: date, degraded: bool) -> str:
    """Return the subject for the week that ends on `end`."""
    days = [f"{MONTHS[day.month - 1]} {day.day}" for day in (end - timedelta(days=7), end)]
    prefix = "[degraded] " if degraded else ""
    return f"{prefix}AI this week — {'–'.join(days)}"


def _plain_text(markdown_text: str) -> str:
    """Undo render.py's escaping, so that titles read as written."""
    # One pass, so that a backslash or "&lt;" that is part of a title is not undone a second time.
    return ESCAPED.sub(lambda match: match[1] or ENTITIES[match[2]], markdown_text)


def _document(html: str) -> str:
    """Wrap the digest's HTML fragment in a complete document, with its footer muted."""
    # The last rule starts the footer; all text is escaped, so none of it can look like one.
    body, rule, footer = html.rpartition("<hr />")
    if rule:
        html = f'{body}{rule}\n<div style="{FOOTER_STYLE}">{footer}\n</div>'
    return DOCUMENT.format(body=html)


def build_message(subject: str, markdown_text: str, html: str, address: str) -> EmailMessage:
    """Return the email from `address` to itself, as plain text with an HTML alternative."""
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = address
    message["To"] = address
    message.set_content(_plain_text(markdown_text))
    message.add_alternative(_document(html), subtype="html")
    return message


def send_email(message: EmailMessage, address: str, app_password: str) -> None:
    """Send `message` through Gmail. Raises on failure, so that the run fails."""
    # Google shows app passwords in groups; pasted spaces, even non-breaking ones, don't belong.
    password = "".join(app_password.split())
    context = ssl.create_default_context()
    with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT_SECONDS, context=context) as smtp:
        smtp.login(address, password)
        smtp.send_message(message)
