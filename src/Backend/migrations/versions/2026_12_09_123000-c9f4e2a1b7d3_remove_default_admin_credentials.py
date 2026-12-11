"""remove legacy default admin credentials and support env bootstrap

Revision ID: c9f4e2a1b7d3
Revises: a8f0b99f1234
Create Date: 2026-12-09 12:30:00.000000+00:00

"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import typing
import uuid

import bcrypt
import sqlalchemy as sa
from alembic import op

logger = logging.getLogger(__name__)

# revision identifiers, used by Alembic.
revision: str = "c9f4e2a1b7d3"
down_revision: str = "a8f0b99f1234"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None

# SHA-256 hex digest of the fixed salted bcrypt hash once inserted by 818ae2edd204.
_LEGACY_DEFAULT_ADMIN_HASH_SHA256 = (
    "d807234b8f35a09b8adc30a263e9bab5fb6c86fa91ea64240d334bcbd98edfd4"
)
_EMAIL_ENV_VAR = "_INITIAL_ADMIN_EMAIL"
_PASSWORD_ENV_VAR = "_INITIAL_ADMIN_PASSWORD"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_MAX_EMAIL_LENGTH = 100
_MIN_PASSWORD_LENGTH = 12
_MAX_PASSWORD_BYTES = 72
_BCRYPT_ROUNDS = 12
_SCAN_BATCH_SIZE = 1000


def _load_initial_admin_credentials() -> tuple[str, str] | None:
    """Read, validate, and hash opt-in initial admin credentials from the environment.

    Returns ``None`` when neither variable is configured. Fails closed without
    echoing credential values when configuration is partial or invalid.
    """
    email_env = os.environ.get(_EMAIL_ENV_VAR)
    password_env = os.environ.get(_PASSWORD_ENV_VAR)
    raw_email = email_env.strip() if email_env is not None else ""
    raw_password = password_env if password_env is not None else ""

    if not raw_email and not raw_password:
        return None
    if not raw_email or not raw_password:
        raise RuntimeError(
            f"Both {_EMAIL_ENV_VAR} and {_PASSWORD_ENV_VAR} must be set together "
            "to provision an initial admin user."
        )

    email = raw_email.lower()
    if (
        len(email) > _MAX_EMAIL_LENGTH
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in email)
        or not _EMAIL_RE.fullmatch(email)
    ):
        raise ValueError(
            f"{_EMAIL_ENV_VAR} must be a valid email address "
            f"(max {_MAX_EMAIL_LENGTH} characters)."
        )

    if not raw_password.strip():
        raise ValueError(f"{_PASSWORD_ENV_VAR} must not be blank.")
    if len(raw_password) < _MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"{_PASSWORD_ENV_VAR} must be at least "
            f"{_MIN_PASSWORD_LENGTH} characters long."
        )
    password_bytes = raw_password.encode("utf-8")
    if len(password_bytes) > _MAX_PASSWORD_BYTES:
        raise ValueError(
            f"{_PASSWORD_ENV_VAR} must not exceed {_MAX_PASSWORD_BYTES} UTF-8 bytes."
        )

    # TODO(security): Migrate password hashing repo-wide from bcrypt to Argon2/scrypt
    # alongside dependencies.py's passlib CryptContext so hashes remain consistent.
    password_hash = bcrypt.hashpw(
        password_bytes, bcrypt.gensalt(rounds=_BCRYPT_ROUNDS)
    ).decode("utf-8")
    return email, password_hash


def _purge_legacy_default_admin(connection: sa.Connection) -> int:
    """Delete any account still holding the legacy hash from revision 818ae2edd204."""
    result = connection.execute(
        sa.text("SELECT id, password FROM users WHERE password IS NOT NULL")
    )
    matched: list[tuple[typing.Any, str]] = []
    for partition in result.partitions(_SCAN_BATCH_SIZE):
        for user_id, stored_password in partition:
            if not isinstance(stored_password, str):
                continue
            digest = hashlib.sha256(stored_password.encode("utf-8")).hexdigest()
            if hmac.compare_digest(digest, _LEGACY_DEFAULT_ADMIN_HASH_SHA256):
                matched.append((user_id, stored_password))

    removed = 0
    for user_id, stored_password in matched:
        # Match on password hash as well so concurrently rotated accounts stay intact;
        # sessions.user_id cascades deletion in the same statement.
        delete_result = connection.execute(
            sa.text("DELETE FROM users WHERE id = :user_id AND password = :password"),
            {"user_id": user_id, "password": stored_password},
        )
        removed += max(delete_result.rowcount or 0, 0)
    return removed


def _provision_initial_admin(
    connection: sa.Connection, email: str, password_hash: str
) -> None:
    """Idempotently insert the initial admin user using parameterized SQL."""
    existing = connection.execute(
        sa.text("SELECT 1 FROM users WHERE lower(email_address) = :email"),
        {"email": email},
    ).fetchone()
    if existing is not None:
        logger.info("Initial admin user already exists; skipping creation.")
        return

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
    connection.execute(
        insert_stmt,
        {
            "id": uuid.uuid4(),
            "role_id": role_row[0],
            "email": email,
            "password_hash": password_hash,
        },
    )
    logger.info("Provisioned initial admin user from environment configuration.")


def upgrade() -> None:
    connection = op.get_bind()
    removed = _purge_legacy_default_admin(connection)
    if removed:
        logger.warning(
            "Removed %d user account(s) using the legacy default admin password hash.",
            removed,
        )

    credentials = _load_initial_admin_credentials()
    if credentials is None:
        logger.warning(
            "Skipping initial admin user creation; set both %s and %s in the "
            "environment to provision one.",
            _EMAIL_ENV_VAR,
            _PASSWORD_ENV_VAR,
        )
        return

    email, password_hash = credentials
    _provision_initial_admin(connection, email, password_hash)


def downgrade() -> None:
    # Intentionally a no-op: never re-introduce hardcoded default admin credentials.
    pass
