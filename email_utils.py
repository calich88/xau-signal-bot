from __future__ import annotations

import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

try:
    import streamlit as st
except Exception:  # Allows bot.py to run outside Streamlit
    st = None


def get_secret(name: str, default: Optional[str] = None) -> Optional[str]:
    # Priority: environment variables, then Streamlit secrets.
    if os.getenv(name):
        return os.getenv(name)
    if st is not None:
        try:
            return st.secrets.get(name, default)
        except Exception:
            return default
    return default


def send_email(subject: str, markdown_body: str, to_email: Optional[str] = None) -> bool:
    smtp_host = get_secret("SMTP_HOST", "smtp.gmail.com")
    smtp_port = int(get_secret("SMTP_PORT", "587"))
    smtp_user = get_secret("SMTP_USER")
    smtp_password = get_secret("SMTP_PASSWORD")
    recipient = to_email or get_secret("EMAIL_TO", "calich88@gmail.com")

    if not smtp_user or not smtp_password or not recipient:
        raise RuntimeError("Missing SMTP_USER, SMTP_PASSWORD, or EMAIL_TO in secrets/environment variables.")

    # Simple markdown-to-plain email. Gmail will display it clearly enough.
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = smtp_user
    msg["To"] = recipient
    msg.attach(MIMEText(markdown_body, "plain", "utf-8"))

    with smtplib.SMTP(smtp_host, smtp_port) as server:
        server.starttls()
        server.login(smtp_user, smtp_password)
        server.sendmail(smtp_user, [recipient], msg.as_string())
    return True
