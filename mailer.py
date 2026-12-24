"""Sends email through the mailbox in MAIL_USER and MAIL_PASSWORD (Gmail unless MAIL_HOST says otherwise).

Check the settings by sending yourself a test: python mailer.py you@example.com
"""
import os
import smtplib
import ssl
import sys
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path


class NotSent(Exception):
    """The message says why, for the log. It never includes the password."""


def ready():
    return bool(os.environ.get("MAIL_USER") and os.environ.get("MAIL_PASSWORD"))


def send(to, subject, text):
    user, password = os.environ["MAIL_USER"], os.environ["MAIL_PASSWORD"]
    host, port = os.environ.get("MAIL_HOST") or "smtp.gmail.com", int(os.environ.get("MAIL_PORT") or 465)
    if host == "smtp.gmail.com":
        password = "".join(password.split())  # Google shows app passwords with spaces in them
    message = EmailMessage()
    message["Subject"], message["From"], message["To"] = subject, os.environ.get("MAIL_FROM") or user, to
    message["Date"], message["Message-ID"] = formatdate(), make_msgid(domain=user.rpartition("@")[2] or None)
    message.set_content(text)
    secure = ssl.create_default_context()  # smtplib doesn't check who it's talking to without this
    try:
        with (smtplib.SMTP_SSL(host, port, timeout=10, context=secure) if port == 465 else smtplib.SMTP(host, port, timeout=10)) as server:
            if port != 465:
                server.starttls(context=secure)
            server.login(user, password)
            server.send_message(message, to_addrs=[to])
    except smtplib.SMTPAuthenticationError as e:
        raise NotSent("The mailbox refused MAIL_USER and MAIL_PASSWORD. Gmail needs an app password, not the normal one.") from e
    except smtplib.SMTPRecipientsRefused as e:
        raise NotSent("The mail server refused the recipient's address.") from e
    except smtplib.SMTPException as e:
        raise NotSent(f"The mail server refused the message ({type(e).__name__}).") from e
    except OSError as e:
        raise NotSent(f"Can't connect to {host} on port {port} ({type(e).__name__}).") from e


def main():
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).with_name(".env"))
    if len(sys.argv) != 2:
        sys.exit("Say where to send the test: python mailer.py you@example.com")
    if not ready():
        sys.exit("Add MAIL_USER and MAIL_PASSWORD to .env first. .env.example shows how.")
    try:
        send(sys.argv[1], "Plan My Course test", "Email from Plan My Course works.\n")
    except NotSent as e:
        sys.exit(f"Not sent. {e}")
    print("Sent. If it isn't in the inbox, check the spam folder.")


if __name__ == "__main__":
    main()
