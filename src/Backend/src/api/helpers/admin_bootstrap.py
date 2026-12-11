"""Idempotent, fail-closed initial admin provisioning from process environment."""

from __future__ import annotations

import logging
import os
import re
import uuid

import bcrypt
import sqlalchemy as sa
from sqlalchemy import exc as sa_exc

logger = logging.getLogger(__name__)

EMAIL_ENV_VAR = "_INITIAL_ADMIN_EMAIL"
PASSWORD_ENV_VAR = "_INITIAL_ADMIN_PASSWORD"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_MAX_EMAIL_LENGTH = 100
_MIN_PASSWORD_LENGTH = 12
_MAX_PASSWORD_BYTES = 72
_BCRYPT_ROUNDS = 12


def load_initial_admin_credentials() -> tuple[str, str] | None:
    """Read, validate, and hash opt-in initial admin credentials from the environment.

    Returns ``None`` when neither variable is configured. Fails closed without
    echoing credential values when configuration is partial or invalid.
    """
    email_env = os.environ.get(EMAIL_ENV_VAR)
    password_env = os.environ.get(PASSWORD_ENV_VAR)
    raw_email = email_env.strip() if email_env is not None else ""
    raw_password = password_env if password_env is not None else ""

    if not raw_email and not raw_password:
        return None
    if not raw_email or not raw_password:
        raise RuntimeError(
            f"Both {EMAIL_ENV_VAR} and {PASSWORD_ENV_VAR} must be set together "
            "to provision an initial admin user."
        )

    email = raw_email.lower()
    if (
        len(email) > _MAX_EMAIL_LENGTH
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in email)
        or not _EMAIL_RE.fullmatch(email)
    ):
        raise ValueError(
            f"{EMAIL_ENV_VAR} must be a valid email address "
            f"(max {_MAX_EMAIL_LENGTH} characters)."
        )

    if not raw_password.strip():
        raise ValueError(f"{PASSWORD_ENV_VAR} must not be blank.")
    if len(raw_password) < _MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"{PASSWORD_ENV_VAR} must be at least "
            f"{_MIN_PASSWORD_LENGTH} characters long."
        )
    password_bytes = raw_password.encode("utf-8")
    if len(password_bytes) > _MAX_PASSWORD_BYTES:
        raise ValueError(
            f"{PASSWORD_ENV_VAR} must not exceed {_MAX_PASSWORD_BYTES} UTF-8 bytes."
        )

    # TODO(security): Migrate password hashing repo-wide from bcrypt to Argon2/scrypt
    # alongside dependencies.py's passlib CryptContext so hashes remain consistent.
    password_hash = bcrypt.hashpw(
        password_bytes, bcrypt.gensalt(rounds=_BCRYPT_ROUNDS)
    ).decode("utf-8")
    return email, password_hash


def provision_initial_admin(
    connection: sa.Connection, email: str, password_hash: str
) -> bool:
    """Idempotently insert the initial admin user using parameterized SQL.

    Returns ``True`` if a new admin user row was inserted, ``False`` if an
    account with the same case-insensitive email already existed.
    """
    existing = connection.execute(
        sa.text("SELECT 1 FROM users WHERE lower(email_address) = :email"),
        {"email": email},
    ).fetchone()
    if existing is not None:
        logger.info("Initial admin user already exists; skipping creation.")
        return False

    role_row = connection.execute(
        sa.text("SELECT id FROM roles WHERE name = 'admin' LIMIT 1")
    ).fetchone()
    if role_row is None:
        raise RuntimeError(
            "Cannot provision initial admin user: 'admin' role does not exist."
        )

    insert_stmt = sa.text(
        """
        INSERT INTO users (
            id, external_id, customer_id, type, role_id, name,
            email_address, password, last_login, created_at, updated_at
        )
        VALUES (
            :id, NULL, NULL, 'PASSWORD', :role_id, 'Admin',
            :email, :password_hash, NULL, now(), now()
        )
        ON CONFLICT (email_address) DO NOTHING
        """
    ).bindparams(
        sa.bindparam("id", type_=sa.UUID()),
        sa.bindparam("role_id", type_=sa.UUID()),
    )
    try:
        with connection.begin_nested():
            result = connection.execute(
                insert_stmt,
                {
                    "id": uuid.uuid4(),
                    "role_id": role_row[0],
                    "email": email,
                    "password_hash": password_hash,
                },
            )
    except sa_exc.IntegrityError:
        logger.info("Initial admin user already exists concurrently; skipping.")
        return False

    created = (result.rowcount or 0) > 0
    if created:
        logger.warning(
            "Provisioned initial admin user from environment configuration. "
            "Unset %s once verified.",
            PASSWORD_ENV_VAR,
        )
    return created


def bootstrap_initial_admin_from_env(database_uri: str | None) -> bool:
    """Provision an initial admin user on startup when bootstrap env vars are set.

    This is a zero-cost no-op when neither ``_INITIAL_ADMIN_EMAIL`` nor
    ``_INITIAL_ADMIN_PASSWORD`` is configured. When configured, it works even
    after Alembic revision ``c9f4e2a1b7d3`` has already been applied.
    """
    credentials = load_initial_admin_credentials()
    if credentials is None:
        return False

    if not database_uri or not database_uri.strip():
        raise RuntimeError(
            "Cannot provision initial admin user: database URI is not configured."
        )

    email, password_hash = credentials
    sync_uri = database_uri.replace("+asyncpg", "")
    engine = sa.create_engine(sync_uri, poolclass=sa.pool.NullPool)
    try:
        with engine.begin() as connection:
            return provision_initial_admin(connection, email, password_hash)
    finally:
        engine.dispose()
