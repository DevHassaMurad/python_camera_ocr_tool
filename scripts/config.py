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
