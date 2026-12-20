"""Settings from the environment or the .env file next to server.py (see .env.example)."""
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / '.env')

# e.g. mysql+pymysql://plates:password@localhost:3306/plate_scanner
DATABASE_URL = os.getenv('DATABASE_URL', '')

ACCESS_MINUTES = int(os.getenv('ACCESS_TOKEN_MINUTES', '30'))
REFRESH_DAYS = int(os.getenv('REFRESH_TOKEN_DAYS', '7'))
# Set to true when the scanner is served over HTTPS
COOKIE_SECURE = os.getenv('COOKIE_SECURE', 'false').lower() in ('1', 'true', 'yes')

HOST = os.getenv('HOST', '127.0.0.1')
PORT = int(os.getenv('PORT', '8000'))
# Pages allowed to use the API, besides this server itself and the Vite dev server
EXTRA_ORIGINS = {o.strip().rstrip('/') for o in os.getenv('ALLOWED_ORIGINS', '').split(',') if o.strip()}


# Outgoing email, for password resets. Without SMTP_HOST, emails are saved in mail_outbox/ instead.
SMTP_HOST = os.getenv('SMTP_HOST', '')
SMTP_PORT = int(os.getenv('SMTP_PORT', '587'))
SMTP_USER = os.getenv('SMTP_USER', '')
SMTP_PASSWORD = os.getenv('SMTP_PASSWORD', '')
SMTP_SECURITY = os.getenv('SMTP_SECURITY', 'starttls').lower()  # starttls | ssl | none
MAIL_FROM = os.getenv('MAIL_FROM', SMTP_USER or 'Plate Scanner <no-reply@localhost>')
# Address of the scanner as users open it, for links in emails
PUBLIC_URL = os.getenv('PUBLIC_URL', f'http://localhost:{os.getenv("PORT", "8000")}').rstrip('/')


def jwt_secret():
    """JWT_SECRET from the environment; otherwise one made on first run and kept in .jwt_secret."""
    secret = os.getenv('JWT_SECRET')
    if secret:
        if len(secret) < 32:
            raise SystemExit('JWT_SECRET must be at least 32 characters.')
        return secret
    path = ROOT / '.jwt_secret'
    if not path.exists():
        path.write_text(secrets.token_urlsafe(48))
    return path.read_text().strip()


JWT_SECRET = jwt_secret()
