"""Outgoing email. SMTP when configured (see .env.example); otherwise each email is saved as an .eml
file in mail_outbox/, so password resets can be tried on one PC without a mail server."""
import html
import logging
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from scripts import config

OUTBOX = config.ROOT / 'mail_outbox'


def send(to, subject, text, html_body):
    message = EmailMessage()
    message['From'] = config.MAIL_FROM
    message['To'] = to
    message['Subject'] = subject
    message['Date'] = formatdate(localtime=True)
    message['Message-ID'] = make_msgid(domain='plate-scanner')
    message.set_content(text)
    message.add_alternative(html_body, subtype='html')

    if not config.SMTP_HOST:
        OUTBOX.mkdir(exist_ok=True)
        path = OUTBOX / f'{time.strftime("%Y%m%d-%H%M%S")}-{to.replace("@", "_at_")}.eml'
        path.write_bytes(bytes(message))
        print(f'No SMTP_HOST set: email to {to} saved as {path.relative_to(config.ROOT)}', flush=True)
        return
    context = ssl.create_default_context()
    if config.SMTP_SECURITY == 'ssl':
        server = smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, context=context, timeout=20)
    else:
        server = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20)
    with server:
        if config.SMTP_SECURITY == 'starttls':
            server.starttls(context=context)
        if config.SMTP_USER:
            server.login(config.SMTP_USER, config.SMTP_PASSWORD)
        server.send_message(message)
    logging.info('Sent "%s" to %s', subject, to)


def reset_email(username, code, link, minutes):
    """(text, html) of the password reset email."""
    text = (f'Hello {username},\n\n'
            f'Your Plate Scanner verification code is: {code}\n\n'
            f'Enter it on the sign-in page, or open this link to reset your password:\n{link}\n\n'
            f'The code and the link work once, for {minutes} minutes.\n'
            "If you didn't ask to reset your password, ignore this email: your password stays the same.\n")
    digits = ''.join(f'<span style="display:inline-block;width:42px;height:54px;line-height:54px;margin:0 4px;'
                     f'border-radius:10px;background:#f6c915;color:#15130a;font:700 28px/54px Consolas,monospace;">{d}</span>'
                     for d in code)
    name, url = html.escape(username), html.escape(link, quote=True)
    body = f'''<!DOCTYPE html><html><body style="margin:0;background:#0b0f14;padding:32px 12px;font-family:Segoe UI,Arial,sans-serif;">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center">
<table role="presentation" width="520" cellspacing="0" cellpadding="0" style="max-width:520px;background:#11151b;border:1px solid #2f3843;border-radius:16px;">
<tr><td style="padding:28px 32px 8px;">
  <span style="display:inline-block;background:#f6c915;color:#15130a;font:800 14px Arial;letter-spacing:1px;padding:6px 9px;border-radius:6px;">AB12</span>
  <span style="color:#e8ecf1;font:700 16px Segoe UI,Arial;margin-left:8px;">Plate Scanner</span>
</td></tr>
<tr><td style="padding:16px 32px 0;color:#e8ecf1;">
  <h1 style="margin:0 0 10px;font:700 22px Segoe UI,Arial;">Reset your password</h1>
  <p style="margin:0;color:#aab4bf;font:15px/1.5 Segoe UI,Arial;">Hello {name}, use this code to reset your password:</p>
</td></tr>
<tr><td align="center" style="padding:24px 32px;">{digits}</td></tr>
<tr><td align="center" style="padding:0 32px 8px;">
  <a href="{url}" style="display:inline-block;background:#f6c915;color:#15130a;text-decoration:none;font:700 15px Segoe UI,Arial;padding:12px 22px;border-radius:10px;">Reset password</a>
</td></tr>
<tr><td style="padding:18px 32px 28px;color:#6f7b88;font:13px/1.5 Segoe UI,Arial;">
  The code and the button work once, for {minutes} minutes. If you didn't ask for this, ignore this email: your password stays the same.
</td></tr></table></td></tr></table></body></html>'''
    return text, body
