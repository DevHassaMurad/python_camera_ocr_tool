"""Accounts and sign-in: JWT access tokens and rotating refresh tokens, both in httpOnly cookies.

- Access token: a short-lived JWT (ACCESS_TOKEN_MINUTES), checked on every API call, video request
  and scanner connection. It carries the user's token_version, so a password or role change, or
  deleting the user, ends their sessions at once.
- Refresh token: a random value, stored only as a hash, valid REFRESH_TOKEN_DAYS. Each refresh
  replaces it; presenting a replaced one again (a stolen copy) ends all of that user's sessions.
- Cookies are SameSite=Strict, and changes also need an allowed Origin header, against CSRF.
"""
import hashlib
import hmac
import logging
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response, WebSocket
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from scripts import mailer, plate_formats
from scripts.db import PasswordReset, RefreshToken, User, utcnow

ACCESS_COOKIE = 'access_token'
REFRESH_COOKIE = 'refresh_token'
ROLES = ('admin', 'operator')
USERNAME = re.compile(r'[A-Za-z0-9_.-]{3,32}')
EMAIL = re.compile(r'[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}')
MIN_PASSWORD = 8
# Sign-in attempts: this many failures per user name and address within the window lock it briefly
MAX_FAILURES = 5
FAILURE_WINDOW = 15 * 60
PLATE_KEY = 'plate_formats'
# Password reset: code length and lifetime, wrong codes allowed, requests per email or address
RESET_DIGITS = 6
RESET_MINUTES = 15
RESET_ATTEMPTS = 5
RESET_REQUESTS = 3
RESET_PASS_MINUTES = 10  # time to choose the new password once the code is accepted

hasher = PasswordHasher()
DUMMY_HASH = hasher.hash('timing-equaliser')


def check_username(name):
    if not isinstance(name, str) or not USERNAME.fullmatch(name):
        raise HTTPException(422, 'User names are 3 to 32 letters, digits, dots, dashes or underscores.')
    return name.lower()


def check_password(password):
    if not isinstance(password, str) or len(password) < MIN_PASSWORD:
        raise HTTPException(422, f'Passwords need at least {MIN_PASSWORD} characters.')
    if len(password) > 256:
        raise HTTPException(422, 'That password is too long.')
    return password


def check_email(email):
    email = (email or '').strip().lower()
    if len(email) > 254 or not EMAIL.fullmatch(email):
        raise HTTPException(422, 'Enter a valid email address, like name@example.com.')
    return email


def check_free(session, username=None, email=None, user_id=None):
    """409 if another account already has this user name or email."""
    for column, value, what in ((User.username, username, 'user name'), (User.email, email, 'email')):
        if value is not None:
            taken = session.scalar(select(User.id).where(column == value, User.id != (user_id or 0)).limit(1))
            if taken:
                raise HTTPException(409, f'That {what} is already used by another account.')


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Credentials(BaseModel):
    login: str = ''  # user name or email
    username: str = ''  # older name of the same field
    password: str


class SetupForm(BaseModel):
    username: str
    email: str
    password: str
    plates: dict


class PasswordChange(BaseModel):
    current: str
    new: str


class ForgotForm(BaseModel):
    email: str


class VerifyForm(BaseModel):
    email: str = ''
    code: str = ''
    token: str = ''  # from the link in the email, instead of email and code


class ResetForm(BaseModel):
    reset_token: str
    password: str


class EmailChange(BaseModel):
    email: str
    password: str


class NewUser(BaseModel):
    username: str
    email: str
    password: str
    role: str = 'operator'


class UserChange(BaseModel):
    role: str | None = None
    email: str | None = None
    password: str | None = None


class Auth:
    def __init__(self, database, secret, origins, access_minutes=30, refresh_days=7, secure=False,
                 public_url='http://localhost:8000', send_mail=None):
        self.db = database
        self.secret = secret
        self.public_url = public_url
        # send_mail(to, subject, text, html); tests pass their own
        self.send_mail = send_mail or mailer.send
        self.reset_requests = defaultdict(deque)
        self.origins = origins
        self.access_minutes = access_minutes
        self.refresh_days = refresh_days
        self.secure = secure
        self.failures = defaultdict(deque)
        self.lock = threading.Lock()
        self.router = self._routes()

    # ---------- Tokens ----------
    def access_token(self, user):
        now = int(time.time())
        claims = {'sub': str(user.id), 'name': user.username, 'role': user.role, 'ver': user.token_version,
                  'iat': now, 'exp': now + self.access_minutes * 60, 'typ': 'access'}
        return jwt.encode(claims, self.secret, algorithm='HS256')

    def user_from_token(self, token):
        """The signed-in user, or None for a missing, expired, forged or outdated token."""
        if not token:
            return None
        try:
            claims = jwt.decode(token, self.secret, algorithms=['HS256'], options={'require': ['exp', 'sub']})
        except jwt.PyJWTError:
            return None
        if claims.get('typ') != 'access':
            return None
        with self.db.Session() as session:
            user = session.get(User, int(claims['sub']))
        if not user or user.token_version != claims.get('ver'):
            return None
        return user

    def _issue(self, response, session, user):
        """Sign in: new access and refresh cookies."""
        refresh = secrets.token_urlsafe(32)
        session.add(RefreshToken(user_id=user.id, token_hash=token_hash(refresh),
                                 expires_at=utcnow() + timedelta(days=self.refresh_days)))
        cookie = {'httponly': True, 'samesite': 'strict', 'secure': self.secure}
        response.set_cookie(ACCESS_COOKIE, self.access_token(user), max_age=self.access_minutes * 60, path='/', **cookie)
        response.set_cookie(REFRESH_COOKIE, refresh, max_age=self.refresh_days * 86400, path='/api/auth', **cookie)

    def _clear(self, response):
        response.delete_cookie(ACCESS_COOKIE, path='/')
        response.delete_cookie(REFRESH_COOKIE, path='/api/auth')

    # ---------- Dependencies ----------
    def check_origin(self, request: Request):
        """Changes only from this app's own pages. Browsers always send Origin on such requests."""
        origin = request.headers.get('origin')
        if origin is not None and origin not in self.origins:
            raise HTTPException(403, 'Request from another site.')

    def current_user(self, request: Request):
        user = self.user_from_token(request.cookies.get(ACCESS_COOKIE))
        if not user:
            raise HTTPException(401, 'Sign in first.')
        return user

    def admin(self, request: Request):
        user = self.current_user(request)
        if user.role != 'admin':
            raise HTTPException(403, 'Only administrators can do that.')
        return user

    def websocket_user(self, ws: WebSocket):
        return self.user_from_token(ws.cookies.get(ACCESS_COOKIE))

    # ---------- Sign-in throttling ----------
    def _throttle_key(self, request, username):
        return f'{request.client.host if request.client else "?"}|{username.lower()}'

    def _check_throttle(self, key):
        with self.lock:
            failures = self.failures[key]
            while failures and failures[0] < time.monotonic() - FAILURE_WINDOW:
                failures.popleft()
            if len(failures) >= MAX_FAILURES:
                wait = int(failures[0] + FAILURE_WINDOW - time.monotonic()) + 1
                raise HTTPException(429, f'Too many failed sign-ins. Try again in {wait // 60 + 1} minutes.',
                                    headers={'Retry-After': str(wait)})

    def _fail(self, key):
        with self.lock:
            self.failures[key].append(time.monotonic())

    # ---------- Password reset ----------
    def _code_hash(self, user_id, code):
        """Keyed hash: a leaked database alone doesn't reveal codes (only a million exist)."""
        return hmac.new(self.secret.encode(), f'reset:{user_id}:{code}'.encode(), hashlib.sha256).hexdigest()

    def _reset_allowed(self, *keys):
        """At most RESET_REQUESTS per email and per address in the window."""
        with self.lock:
            now = time.monotonic()
            for key in keys:
                requests = self.reset_requests[key]
                while requests and requests[0] < now - FAILURE_WINDOW:
                    requests.popleft()
                if len(requests) >= RESET_REQUESTS:
                    return False
            for key in keys:
                self.reset_requests[key].append(now)
            return True

    def _send_reset(self, email, username, code, token):
        link = f'{self.public_url}/?reset={token}'
        text, body = mailer.reset_email(username, code, link, RESET_MINUTES)
        try:
            self.send_mail(email, f'{code} is your Plate Scanner verification code', text, body)
        except Exception:  # a mail failure must not reveal whether the account exists
            logging.exception('Could not send the password reset email to %s', email)

    def _reset_pass(self, reset):
        now = int(time.time())
        claims = {'sub': str(reset.user_id), 'rid': reset.id, 'typ': 'reset', 'iat': now,
                  'exp': now + RESET_PASS_MINUTES * 60}
        return jwt.encode(claims, self.secret, algorithm='HS256')

    # ---------- Plate formats ----------
    def load_plate_settings(self):
        """Apply the saved plate formats; the defaults until onboarding saves some."""
        with self.db.Session() as session:
            saved = self.db.get_setting(session, PLATE_KEY)
        if saved:
            try:
                plate_formats.set_active(saved)
            except ValueError:
                pass

    # ---------- Routes ----------
    def _routes(self):
        router = APIRouter()
        changes = [Depends(self.check_origin)]

        @router.get('/api/auth/status')
        def status(request: Request):
            with self.db.Session() as session:
                needed = self.db.user_count(session) == 0
            user = None if needed else self.user_from_token(request.cookies.get(ACCESS_COOKIE))
            # Presets: onboarding shows them before anyone has signed in
            return {'setup_needed': needed, 'user': user.public() if user else None,
                    'presets': plate_formats.PRESETS if needed else None}

        @router.post('/api/setup', dependencies=changes)
        def setup(form: SetupForm, response: Response):
            """Onboarding: the first account, an administrator, and the plate formats."""
            username, email, password = check_username(form.username), check_email(form.email), check_password(form.password)
            try:
                plates = plate_formats.clean(form.plates)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            with self.lock, self.db.Session() as session, session.begin():
                if self.db.user_count(session):
                    raise HTTPException(409, 'This scanner is already set up. Sign in instead.')
                user = User(username=username, email=email, password_hash=hasher.hash(password), role='admin',
                            last_login=utcnow())
                session.add(user)
                self.db.put_setting(session, PLATE_KEY, plates)
                session.flush()
                self._issue(response, session, user)
            plate_formats.set_active(plates)
            return {'user': user.public()}

        @router.post('/api/auth/login', dependencies=changes)
        def login(form: Credentials, request: Request, response: Response):
            name = (form.login or form.username).strip().lower()
            key = self._throttle_key(request, name)
            self._check_throttle(key)
            with self.db.Session() as session, session.begin():
                # Email or user name: user names can't contain @
                column = User.email if '@' in name else User.username
                user = session.scalar(select(User).where(column == name)) if name else None
                try:
                    hasher.verify(user.password_hash if user else DUMMY_HASH, form.password)
                    ok = user is not None
                except (VerificationError, InvalidHashError):
                    ok = False
                if not ok:
                    self._fail(key)
                    raise HTTPException(401, 'Wrong email, user name or password.')
                if hasher.check_needs_rehash(user.password_hash):
                    user.password_hash = hasher.hash(form.password)
                user.last_login = utcnow()
                self._issue(response, session, user)
            self.failures.pop(key, None)
            return {'user': user.public()}

        @router.post('/api/auth/refresh', dependencies=changes)
        def refresh(request: Request, response: Response):
            token = request.cookies.get(REFRESH_COOKIE)
            if not token:
                raise HTTPException(401, 'Sign in first.')
            with self.db.Session() as session, session.begin():
                row = session.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash(token)))
                if row and row.revoked:
                    # A replaced token came back: someone else has a copy. End every session.
                    session.execute(update(RefreshToken).where(RefreshToken.user_id == row.user_id)
                                    .values(revoked=True))
                    row = None
                user = session.get(User, row.user_id) if row and row.expires_at > utcnow() else None
                if not user:
                    reply = JSONResponse({'detail': 'Your session ended. Sign in again.'}, status_code=401)
                    self._clear(reply)
                    return reply
                row.revoked = True
                self._issue(response, session, user)
            return {'user': user.public()}

        @router.post('/api/auth/logout', dependencies=changes)
        def logout(request: Request, response: Response):
            token = request.cookies.get(REFRESH_COOKIE)
            if token:
                with self.db.Session() as session, session.begin():
                    session.execute(update(RefreshToken).where(RefreshToken.token_hash == token_hash(token))
                                    .values(revoked=True))
            self._clear(response)
            return {'ok': True}

        @router.get('/api/auth/me')
        def me(user: User = Depends(self.current_user)):
            return {'user': user.public()}

        @router.post('/api/auth/password', dependencies=changes)
        def change_password(form: PasswordChange, response: Response, user: User = Depends(self.current_user)):
            new = check_password(form.new)
            with self.db.Session() as session, session.begin():
                user = session.get(User, user.id)
                try:
                    hasher.verify(user.password_hash, form.current)
                except (VerificationError, InvalidHashError):
                    raise HTTPException(403, 'The current password is wrong.') from None
                user.password_hash = hasher.hash(new)
                user.token_version += 1  # signs out other browsers
                session.execute(update(RefreshToken).where(RefreshToken.user_id == user.id).values(revoked=True))
                self._issue(response, session, user)  # this browser stays signed in
            return {'ok': True}

        # ----- Password reset: email -> code (or link) -> new password -----
        @router.post('/api/auth/forgot', dependencies=changes)
        def forgot(form: ForgotForm, request: Request):
            email = check_email(form.email)
            address = request.client.host if request.client else '?'
            reply = {'ok': True, 'minutes': RESET_MINUTES,
                     'detail': 'If an account uses that email, a verification code is on its way.'}
            if not self._reset_allowed(f'email|{email}', f'ip|{address}'):
                raise HTTPException(429, 'Too many reset requests. Wait 15 minutes, then try again.')
            with self.db.Session() as session, session.begin():
                user = session.scalar(select(User).where(User.email == email))
                if not user:
                    return reply  # the same answer either way
                session.execute(update(PasswordReset).where(PasswordReset.user_id == user.id, PasswordReset.used.is_(False))
                                .values(used=True))  # only the newest code works
                code = f'{secrets.randbelow(10 ** RESET_DIGITS):0{RESET_DIGITS}d}'
                token = secrets.token_urlsafe(32)
                session.add(PasswordReset(user_id=user.id, code_hash=self._code_hash(user.id, code),
                                          token_hash=token_hash(token),
                                          expires_at=utcnow() + timedelta(minutes=RESET_MINUTES)))
                username = user.username
            threading.Thread(target=self._send_reset, args=(email, username, code, token), daemon=True).start()
            return reply

        @router.post('/api/auth/reset/verify', dependencies=changes)
        def verify_reset(form: VerifyForm):
            wrong = HTTPException(400, 'That code is wrong or has expired.')
            # Committed by hand: a wrong code must count even though the request fails
            with self.db.Session() as session:
                if form.token:
                    reset = session.scalar(select(PasswordReset).where(PasswordReset.token_hash == token_hash(form.token)))
                    if not reset or reset.used or reset.expires_at <= utcnow():
                        raise HTTPException(400, 'This reset link has expired or was already used. Ask for a new code.')
                    user = session.get(User, reset.user_id)
                else:
                    code = re.sub(r'\D', '', form.code)
                    user = session.scalar(select(User).where(User.email == form.email.strip().lower()))
                    reset = user and session.scalar(
                        select(PasswordReset).where(PasswordReset.user_id == user.id, PasswordReset.used.is_(False),
                                                    PasswordReset.expires_at > utcnow())
                        .order_by(PasswordReset.id.desc()).limit(1))
                    if not reset:
                        raise wrong
                    if not hmac.compare_digest(reset.code_hash, self._code_hash(user.id, code)):
                        reset.attempts += 1
                        if reset.attempts >= RESET_ATTEMPTS:
                            reset.used = True
                            session.commit()
                            raise HTTPException(400, 'Too many wrong codes. Ask for a new code.')
                        session.commit()
                        left = RESET_ATTEMPTS - reset.attempts
                        raise HTTPException(400, f'That code is wrong. {left} tr{"y" if left == 1 else "ies"} left.')
                reply = {'reset_token': self._reset_pass(reset), 'username': user.username, 'email': user.email}
                session.commit()
                return reply

        @router.post('/api/auth/reset', dependencies=changes)
        def reset_password(form: ResetForm, response: Response):
            try:
                claims = jwt.decode(form.reset_token, self.secret, algorithms=['HS256'], options={'require': ['exp', 'sub']})
            except jwt.PyJWTError:
                raise HTTPException(400, 'This reset has expired. Ask for a new code.') from None
            if claims.get('typ') != 'reset':
                raise HTTPException(400, 'This reset has expired. Ask for a new code.')
            password = check_password(form.password)
            with self.db.Session() as session, session.begin():
                reset = session.get(PasswordReset, claims.get('rid'))
                user = session.get(User, int(claims['sub']))
                if not reset or reset.used or not user or reset.user_id != user.id:
                    raise HTTPException(400, 'This reset was already used. Ask for a new code.')
                reset.used = True  # one reset per code
                user.password_hash = hasher.hash(password)
                user.token_version += 1
                user.last_login = utcnow()
                session.execute(update(RefreshToken).where(RefreshToken.user_id == user.id).values(revoked=True))
                self._issue(response, session, user)
            with self.lock:  # a successful reset lifts the sign-in lock for this name
                for key in [k for k in self.failures if k.endswith(f'|{user.username}') or k.endswith(f'|{user.email}')]:
                    self.failures.pop(key, None)
            return {'user': user.public()}

        @router.post('/api/auth/email', dependencies=changes)
        def change_email(form: EmailChange, user: User = Depends(self.current_user)):
            email = check_email(form.email)
            with self.db.Session() as session, session.begin():
                user = session.get(User, user.id)
                try:
                    hasher.verify(user.password_hash, form.password)
                except (VerificationError, InvalidHashError):
                    raise HTTPException(403, 'The password is wrong.') from None
                check_free(session, email=email, user_id=user.id)
                user.email = email
            return {'user': user.public()}

        # ----- Users (administrators) -----
        @router.get('/api/users')
        def list_users(_: User = Depends(self.admin)):
            with self.db.Session() as session:
                return [u.public() for u in session.scalars(select(User).order_by(User.id))]

        @router.post('/api/users', dependencies=changes, status_code=201)
        def add_user(form: NewUser, _: User = Depends(self.admin)):
            if form.role not in ROLES:
                raise HTTPException(422, 'Unknown role.')
            user = User(username=check_username(form.username), email=check_email(form.email),
                        password_hash=hasher.hash(check_password(form.password)), role=form.role)
            try:
                with self.db.Session() as session, session.begin():
                    check_free(session, user.username, user.email)
                    session.add(user)
            except IntegrityError:
                raise HTTPException(409, 'That user name is taken.') from None
            return user.public()

        def other_admins(session, user_id):
            return session.scalar(select(User.id).where(User.role == 'admin', User.id != user_id).limit(1))

        @router.patch('/api/users/{user_id}', dependencies=changes)
        def change_user(user_id: int, form: UserChange, me: User = Depends(self.admin)):
            with self.db.Session() as session, session.begin():
                user = session.get(User, user_id)
                if not user:
                    raise HTTPException(404, 'No such user.')
                if form.role is not None:
                    if form.role not in ROLES:
                        raise HTTPException(422, 'Unknown role.')
                    if user.role == 'admin' and form.role != 'admin' and not other_admins(session, user.id):
                        raise HTTPException(409, 'Keep at least one administrator.')
                    user.role = form.role
                if form.email is not None:
                    user.email = check_email(form.email)
                    check_free(session, email=user.email, user_id=user.id)
                if form.password is not None:
                    if user.id == me.id:
                        raise HTTPException(409, 'Change your own password under Account.')
                    user.password_hash = hasher.hash(check_password(form.password))
                user.token_version += 1
                session.execute(update(RefreshToken).where(RefreshToken.user_id == user.id).values(revoked=True))
                return user.public()

        @router.delete('/api/users/{user_id}', dependencies=changes)
        def delete_user(user_id: int, me: User = Depends(self.admin)):
            if user_id == me.id:
                raise HTTPException(409, "You can't delete your own account.")
            with self.db.Session() as session, session.begin():
                user = session.get(User, user_id)
                if not user:
                    raise HTTPException(404, 'No such user.')
                session.execute(update(RefreshToken).where(RefreshToken.user_id == user.id).values(revoked=True))
                session.delete(user)
            return {'ok': True}

        # ----- Settings -----
        @router.get('/api/settings')
        def get_settings(_: User = Depends(self.current_user)):
            return {'plates': plate_formats.active(), 'presets': plate_formats.PRESETS}

        @router.put('/api/settings', dependencies=changes)
        def put_settings(body: dict, _: User = Depends(self.admin)):
            try:
                plates = plate_formats.clean(body.get('plates'))
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            with self.db.Session() as session, session.begin():
                self.db.put_setting(session, PLATE_KEY, plates)
            plate_formats.set_active(plates)
            return {'plates': plates}

        return router

    def install(self, app):
        app.include_router(self.router)

        @app.exception_handler(SQLAlchemyError)
        def database_down(request, exc):
            return JSONResponse({'detail': "Can't reach the database. Check DATABASE_URL in .env and that MySQL "
                                           'is running.', 'database': False}, status_code=503)
