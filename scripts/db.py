"""Database: user accounts, sign-in sessions and app settings. MySQL in use; SQLite in tests."""
import json
from datetime import datetime, timezone

from sqlalchemy import (Boolean, DateTime, ForeignKey, Integer, String, Text, create_engine, func,
                        inspect, select, text)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def utcnow():
    # Stored without a time zone (MySQL DATETIME); always UTC
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = 'users'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    # Sign-in works with either. Nullable only for accounts made before emails existed.
    email: Mapped[str | None] = mapped_column(String(254), unique=True, index=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default='operator')  # admin | operator
    # Raised on password or role changes, so tokens issued before stop working
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_login: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    def public(self):
        return {'id': self.id, 'username': self.username, 'email': self.email, 'role': self.role,
                'created_at': self.created_at.isoformat() + 'Z',
                'last_login': self.last_login.isoformat() + 'Z' if self.last_login else None}


class RefreshToken(Base):
    """One sign-in on one browser. Only a hash of the token is stored."""
    __tablename__ = 'refresh_tokens'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PasswordReset(Base):
    """A password reset request: a 6-digit code and a link token, stored only as hashes."""
    __tablename__ = 'password_resets'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Setting(Base):
    __tablename__ = 'settings'
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Database:
    def __init__(self, url):
        options = {'pool_pre_ping': True}
        if url.startswith('mysql'):
            # MySQL drops idle connections after 8 hours by default
            options.update(pool_recycle=3600, pool_size=5, max_overflow=10)
        self.engine = create_engine(url, **options)
        self.Session = sessionmaker(self.engine, expire_on_commit=False)

    def create_tables(self):
        Base.metadata.create_all(self.engine)
        self._upgrade()

    def _upgrade(self):
        """Columns added after a database was first made. create_all() only makes missing tables."""
        columns = {c['name'] for c in inspect(self.engine).get_columns('users')}
        if 'email' not in columns:
            with self.engine.begin() as connection:
                connection.execute(text('ALTER TABLE users ADD COLUMN email VARCHAR(254) NULL'))
                connection.execute(text('CREATE UNIQUE INDEX ix_users_email ON users (email)'))

    def user_count(self, session):
        return session.scalar(select(func.count()).select_from(User))

    def get_setting(self, session, key, default=None):
        row = session.get(Setting, key)
        return json.loads(row.value) if row else default

    def put_setting(self, session, key, value):
        row = session.get(Setting, key)
        if row:
            row.value = json.dumps(value)
        else:
            session.add(Setting(key=key, value=json.dumps(value)))
