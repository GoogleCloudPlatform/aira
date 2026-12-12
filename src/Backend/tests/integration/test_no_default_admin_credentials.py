"""Integration and regression tests ensuring database migrations do not contain
or leave behind hardcoded default admin credentials (CWE-798).
"""

from __future__ import annotations

import datetime
import importlib.util
import pathlib
import re
import types
import typing
import uuid
from unittest import mock

import bcrypt
import pytest
import sqlalchemy as sa
from alembic import operations as alembic_ops
from alembic.config import Config as AlembicConfig
from alembic.runtime import migration as alembic_migration
from alembic.script import ScriptDirectory
from api import models, ports
from api.helpers import admin_bootstrap, auth
from api.typings import SessionFactory
from httpx import AsyncClient

BACKEND_ROOT = pathlib.Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parents[1]
MIGRATION_DIRS = (
    BACKEND_ROOT / "migrations" / "versions",
    BACKEND_ROOT / "versions",
)
LEGACY_ADMIN_MIGRATION_NAME = "2023_05_13_133554-818ae2edd204_add_default_admin_user.py"
REMEDIATION_MIGRATION_NAME = (
    "2026_12_09_123000-c9f4e2a1b7d3_remove_default_admin_credentials.py"
)
PUBLISHING_DOC = REPO_ROOT / "docs" / "publishing-aira.md"
_BCRYPT_LITERAL_RE = re.compile(r"\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}")


def _legacy_default_admin_hash() -> str:
    """Reconstruct the exact legacy migration hash solely to test remediation."""
    salt = b"$2b$12$" + b"T8qK2VOaETPE1tZ0YhQnOe"
    return bcrypt.hashpw(b"admin", salt).decode("utf-8")


def _load_migration_module(path: pathlib.Path) -> types.ModuleType:
    assert path.exists(), f"Expected migration file at {path}"
    spec = importlib.util.spec_from_file_location(f"mig_{path.stem}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_migration_fn(
    sync_conn: sa.Connection,
    fn: typing.Callable[[], None],
) -> None:
    migration_ctx = alembic_migration.MigrationContext.configure(sync_conn)
    with alembic_ops.Operations.context(migration_ctx):
        fn()


async def _make_sync_engine(session_factory: SessionFactory) -> sa.Engine:
    """Build a synchronous psycopg2 engine mirroring migrations/env.py."""
    async with session_factory() as session:
        async_bind = session.get_bind()
        url = (
            async_bind.engine.url
            if isinstance(async_bind, sa.Connection)
            else async_bind.url
        )
        sync_url = url.render_as_string(hide_password=False).replace("+asyncpg", "")
    return sa.create_engine(sync_url, poolclass=sa.pool.NullPool)


def test_no_migration_contains_hardcoded_default_admin_or_bcrypt_hash() -> None:
    """Migrations must never embed admin@example.com or bcrypt hash literals."""
    for directory in MIGRATION_DIRS:
        for migration_file in sorted(directory.glob("*.py")):
            source = migration_file.read_text(encoding="utf-8")
            assert (
                "admin@example.com" not in source.lower()
            ), f"Hardcoded default admin email found in {migration_file}"
            assert (
                _BCRYPT_LITERAL_RE.search(source) is None
            ), f"Hardcoded bcrypt hash literal found in {migration_file}"


def test_publishing_doc_omits_default_admin_password() -> None:
    """Deployment docs must not advertise hardcoded default admin credentials."""
    content = PUBLISHING_DOC.read_text(encoding="utf-8").lower()
    assert "admin@example.com" not in content
    assert "password is admin" not in content
    assert "_initial_admin_email" in content
    assert "_initial_admin_password" in content


def test_alembic_revision_chain_remains_single_head() -> None:
    """Legacy 818ae2edd204 and c9f4e2a1b7d3 stay linked under the single head."""
    config = AlembicConfig(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    script_dir = ScriptDirectory.from_config(config)

    assert script_dir.get_heads() == ["f1b8c3d4e5a6"]

    legacy_rev = script_dir.get_revision("818ae2edd204")
    assert legacy_rev is not None
    assert legacy_rev.down_revision == "23190f5d61ae"

    remediation_rev = script_dir.get_revision("c9f4e2a1b7d3")
    assert remediation_rev is not None
    assert remediation_rev.down_revision == "a8f0b99f1234"

    rubrics_rev = script_dir.get_revision("e4a7c2b91f30")
    assert rubrics_rev is not None
    assert rubrics_rev.down_revision == "c9f4e2a1b7d3"

    ref_materials_rev = script_dir.get_revision("f1b8c3d4e5a6")
    assert ref_materials_rev is not None
    assert ref_materials_rev.down_revision == "e4a7c2b91f30"


def test_legacy_818ae2edd204_migration_is_noop() -> None:
    """Running legacy 818ae2edd204 upgrade or downgrade issues no SQL operations."""
    pg_dialect = sa.create_mock_engine(
        "postgresql://", executor=lambda *args, **kwargs: None
    ).dialect
    for directory in MIGRATION_DIRS:
        module = _load_migration_module(directory / LEGACY_ADMIN_MIGRATION_NAME)
        fake_conn = mock.MagicMock(spec=sa.Connection)
        fake_conn.dialect = pg_dialect
        _run_migration_fn(fake_conn, module.upgrade)
        _run_migration_fn(fake_conn, module.downgrade)
        fake_conn.execute.assert_not_called()


@pytest.mark.asyncio
async def test_remediation_purges_unrotated_default_admin_and_revokes_session(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    test_app: typing.Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rows carrying the legacy hardcoded hash are deleted along with active sessions,
    while accounts whose passwords were rotated remain intact."""
    monkeypatch.delenv("_INITIAL_ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("_INITIAL_ADMIN_PASSWORD", raising=False)

    remediation = _load_migration_module(
        BACKEND_ROOT / "migrations" / "versions" / REMEDIATION_MIGRATION_NAME
    )
    sync_engine = await _make_sync_engine(session_factory)

    role = models.Role(
        name=f"role-{uuid.uuid4()}",
        display_name={"en-US": "Admin"},
        description={"en-US": "Admin"},
        scopes=["admin"],
    )
    unrotated_email = f"legacy-admin-{uuid.uuid4().hex[:8]}@example.com"
    unrotated_user = models.User(
        external_id=None,
        customer_id=None,
        type=models.UserType.PASSWORD,
        name="Admin",
        email_address=unrotated_email,
        role_id=role.id,
        region=None,
        state=None,
    )
    unrotated_user._password = _legacy_default_admin_hash()

    rotated_email = f"rotated-admin-{uuid.uuid4().hex[:8]}@example.com"
    rotated_password = f"RotatedStrong!{uuid.uuid4().hex[:8]}"
    rotated_user = models.User(
        external_id=None,
        customer_id=None,
        type=models.UserType.PASSWORD,
        name="Admin Rotated",
        email_address=rotated_email,
        role_id=role.id,
        region=None,
        state=None,
    )
    rotated_user._password = bcrypt.hashpw(
        rotated_password.encode("utf-8"), bcrypt.gensalt(rounds=12)
    ).decode("utf-8")

    now = datetime.datetime.now(datetime.UTC)
    unrotated_session = models.Session(
        id=uuid.uuid4(),
        user_id=unrotated_user.id,
        expires_at=now + datetime.timedelta(hours=1),
    )
    rotated_session = models.Session(
        id=uuid.uuid4(),
        user_id=rotated_user.id,
        expires_at=now + datetime.timedelta(hours=1),
    )

    try:
        async with session_factory() as session:
            session.add(role)
            await session.flush()
            session.add_all([unrotated_user, rotated_user])
            await session.flush()
            session.add_all([unrotated_session, rotated_session])
            await session.commit()

        secret_manager = test_app.state.injector.get(ports.SecretManager)
        private_key = await secret_manager.read("private-key")
        assert private_key is not None
        unrotated_token = auth.create_token(
            issued_at=now,
            certificate=private_key,
            subject=str(unrotated_session.id),
            audience="test-project",
            scopes={"admin"},
            duration=datetime.timedelta(hours=1),
        )
        rotated_token = auth.create_token(
            issued_at=now,
            certificate=private_key,
            subject=str(rotated_session.id),
            audience="test-project",
            scopes={"admin"},
            duration=datetime.timedelta(hours=1),
        )

        with sync_engine.begin() as sync_conn:
            _run_migration_fn(sync_conn, remediation.upgrade)

        login_resp = await unauthenticated_client.post(
            "/api/v1/auth/token",
            json={"email_address": unrotated_email, "password": "admin"},
        )
        assert login_resp.status_code == 401

        me_unrotated = await unauthenticated_client.get(
            "/api/v1/users/me",
            headers={"Authorization": f"Bearer {unrotated_token}"},
        )
        assert me_unrotated.status_code == 401

        me_rotated = await unauthenticated_client.get(
            "/api/v1/users/me",
            headers={"Authorization": f"Bearer {rotated_token}"},
        )
        assert me_rotated.status_code == 200

        with sync_engine.begin() as sync_conn:
            _run_migration_fn(sync_conn, remediation.downgrade)
            restored = sync_conn.execute(
                sa.text("SELECT 1 FROM users WHERE id = :uid"),
                {"uid": unrotated_user.id},
            ).fetchone()
            assert restored is None
    finally:
        with sync_engine.begin() as sync_conn:
            sync_conn.execute(
                sa.text("DELETE FROM users WHERE id IN (:u1, :u2)"),
                {"u1": unrotated_user.id, "u2": rotated_user.id},
            )
            sync_conn.execute(
                sa.text("DELETE FROM roles WHERE id = :rid"),
                {"rid": role.id},
            )
        sync_engine.dispose()


@pytest.mark.asyncio
async def test_remediation_provisions_env_admin_idempotently(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When both env vars are valid, remediation provisions a bcrypt-hashed admin once
    and allows authentication with the supplied password only."""
    remediation = _load_migration_module(
        BACKEND_ROOT / "migrations" / "versions" / REMEDIATION_MIGRATION_NAME
    )
    sync_engine = await _make_sync_engine(session_factory)
    mixed_email = f"Bootstrap.Admin+{uuid.uuid4().hex[:8]}@School.Org"
    normalized_email = mixed_email.lower()
    strong_password = f"ValidAdminPass!{uuid.uuid4().hex[:8]}"
    created_role_id: uuid.UUID | None = None

    monkeypatch.setenv("_INITIAL_ADMIN_EMAIL", f"  {mixed_email}  ")
    monkeypatch.setenv("_INITIAL_ADMIN_PASSWORD", strong_password)

    try:
        with sync_engine.begin() as sync_conn:
            row = sync_conn.execute(
                sa.text("SELECT id FROM roles WHERE name = 'admin' LIMIT 1")
            ).fetchone()
            if row is None:
                created_role_id = uuid.uuid4()
                sync_conn.execute(
                    sa.text(
                        """
                        INSERT INTO roles (
                            id, name, display_name, description, scopes,
                            created_at, updated_at
                        )
                        VALUES (
                            :id, 'admin', '{}'::json, '{}'::json,
                            '["admin"]'::jsonb, now(), now()
                        )
                        """
                    ),
                    {"id": created_role_id},
                )

        with sync_engine.begin() as sync_conn:
            _run_migration_fn(sync_conn, remediation.upgrade)
            stored = sync_conn.execute(
                sa.text(
                    "SELECT email_address, password FROM users "
                    "WHERE lower(email_address) = :email"
                ),
                {"email": normalized_email},
            ).fetchone()
            assert stored is not None
            assert stored[0] == normalized_email
            first_hash = stored[1]
            assert isinstance(first_hash, str)
            assert first_hash.startswith("$2b$12$")
            assert first_hash != strong_password

        # Re-running with a case-variant email and new password must not overwrite.
        monkeypatch.setenv("_INITIAL_ADMIN_EMAIL", normalized_email.upper())
        monkeypatch.setenv("_INITIAL_ADMIN_PASSWORD", "AnotherStrongPass!9999")
        with sync_engine.begin() as sync_conn:
            _run_migration_fn(sync_conn, remediation.upgrade)
            after_rerun = sync_conn.execute(
                sa.text(
                    "SELECT password FROM users WHERE lower(email_address) = :email"
                ),
                {"email": normalized_email},
            ).fetchall()
            assert [row[0] for row in after_rerun] == [first_hash]

        bad_login = await unauthenticated_client.post(
            "/api/v1/auth/token",
            json={"email_address": normalized_email, "password": "admin"},
        )
        assert bad_login.status_code == 401

        good_login = await unauthenticated_client.post(
            "/api/v1/auth/token",
            json={"email_address": normalized_email, "password": strong_password},
        )
        assert good_login.status_code == 200
        assert "admin" in good_login.json()["scopes"]
    finally:
        with sync_engine.begin() as sync_conn:
            sync_conn.execute(
                sa.text("DELETE FROM users WHERE lower(email_address) = :email"),
                {"email": normalized_email},
            )
            if created_role_id is not None:
                sync_conn.execute(
                    sa.text("DELETE FROM roles WHERE id = :rid"),
                    {"rid": created_role_id},
                )
        sync_engine.dispose()


@pytest.mark.parametrize(
    ("email", "password", "exc_type"),
    [
        ("admin@school.org", None, RuntimeError),
        ("admin@school.org", "", RuntimeError),
        (None, "StrongPassword!1234", RuntimeError),
        ("   ", "StrongPassword!1234", RuntimeError),
        ("not-an-email", "StrongPassword!1234", ValueError),
        ("bad email@school.org", "StrongPassword!1234", ValueError),
        ("bad\n@school.org", "StrongPassword!1234", ValueError),
        (f"{'a' * 91}@school.org", "StrongPassword!1234", ValueError),
        ("admin@school.org", "admin", ValueError),
        ("admin@school.org", "short11char", ValueError),
        ("admin@school.org", "            ", ValueError),
        ("admin@school.org", "A" * 73, ValueError),
    ],
)
def test_remediation_rejects_partial_or_weak_env_credentials(
    email: str | None,
    password: str | None,
    exc_type: type[Exception],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Partial, malformed, blank, weak, or oversized env values fail closed safely."""
    remediation = _load_migration_module(
        BACKEND_ROOT / "migrations" / "versions" / REMEDIATION_MIGRATION_NAME
    )
    if email is None:
        monkeypatch.delenv("_INITIAL_ADMIN_EMAIL", raising=False)
    else:
        monkeypatch.setenv("_INITIAL_ADMIN_EMAIL", email)
    if password is None:
        monkeypatch.delenv("_INITIAL_ADMIN_PASSWORD", raising=False)
    else:
        monkeypatch.setenv("_INITIAL_ADMIN_PASSWORD", password)

    with pytest.raises(exc_type) as exc_info:
        remediation._load_initial_admin_credentials()
    if password and password.strip():
        assert password not in str(exc_info.value)


@pytest.mark.asyncio
async def test_remediation_fails_closed_when_admin_role_missing(
    session_factory: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Provisioning fails explicitly when the admin role is absent."""
    remediation = _load_migration_module(
        BACKEND_ROOT / "migrations" / "versions" / REMEDIATION_MIGRATION_NAME
    )
    sync_engine = await _make_sync_engine(session_factory)
    email = f"missing-role-{uuid.uuid4().hex[:8]}@school.org"
    monkeypatch.setenv("_INITIAL_ADMIN_EMAIL", email)
    monkeypatch.setenv("_INITIAL_ADMIN_PASSWORD", "ValidAdminPass!9876")

    try:
        with sync_engine.connect() as sync_conn:
            trans = sync_conn.begin()
            try:
                sync_conn.execute(sa.text("DELETE FROM roles WHERE name = 'admin'"))
                with pytest.raises(RuntimeError, match="admin"):
                    _run_migration_fn(sync_conn, remediation.upgrade)
            finally:
                trans.rollback()
    finally:
        sync_engine.dispose()


def test_backend_ignore_files_preserve_migrations_versions() -> None:
    """Ignore files must only exclude root /versions/, never migrations/versions/."""
    for filename in (".gcloudignore", ".dockerignore"):
        ignore_file = BACKEND_ROOT / filename
        assert ignore_file.exists(), f"Expected {ignore_file} to exist"
        lines = [
            line.strip()
            for line in ignore_file.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        assert "versions/" not in lines, (
            f"Unanchored 'versions/' in {filename} excludes migrations/versions/"
        )
        assert "versions" not in lines, (
            f"Unanchored 'versions' in {filename} excludes migrations/versions/"
        )
        assert "migrations/versions/" not in lines
        assert "migrations/" not in lines
        assert "/versions/" in lines


@pytest.mark.asyncio
async def test_startup_bootstrap_provisions_admin_after_migration_already_at_head(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Operators can still bootstrap an admin via env vars on startup even when
    revision c9f4e2a1b7d3 already ran without env vars and purged the legacy admin."""
    sync_engine = await _make_sync_engine(session_factory)
    sync_url = sync_engine.url.render_as_string(hide_password=False)
    mixed_email = f"Recovery.Admin+{uuid.uuid4().hex[:8]}@School.Org"
    normalized_email = mixed_email.lower()
    strong_password = f"RecoveryAdmin!{uuid.uuid4().hex[:8]}"
    created_role_id: uuid.UUID | None = None

    monkeypatch.delenv("_INITIAL_ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("_INITIAL_ADMIN_PASSWORD", raising=False)

    try:
        # Unset env vars must be a zero-effect no-op.
        assert admin_bootstrap.bootstrap_initial_admin_from_env(sync_url) is False

        with sync_engine.begin() as sync_conn:
            row = sync_conn.execute(
                sa.text("SELECT id FROM roles WHERE name = 'admin' LIMIT 1")
            ).fetchone()
            if row is None:
                created_role_id = uuid.uuid4()
                sync_conn.execute(
                    sa.text(
                        """
                        INSERT INTO roles (
                            id, name, display_name, description, scopes,
                            created_at, updated_at
                        )
                        VALUES (
                            :id, 'admin', '{}'::json, '{}'::json,
                            '["admin"]'::jsonb, now(), now()
                        )
                        """
                    ),
                    {"id": created_role_id},
                )

        # Before bootstrap, login fails with 401.
        before_login = await unauthenticated_client.post(
            "/api/v1/auth/token",
            json={"email_address": normalized_email, "password": strong_password},
        )
        assert before_login.status_code == 401

        # Bootstrap on startup (without re-running c9f4e2a1b7d3) provisions the admin.
        monkeypatch.setenv("_INITIAL_ADMIN_EMAIL", f"  {mixed_email}  ")
        monkeypatch.setenv("_INITIAL_ADMIN_PASSWORD", strong_password)
        assert admin_bootstrap.bootstrap_initial_admin_from_env(sync_url) is True

        # Repeating startup with a case-variant email and new password is a no-op.
        monkeypatch.setenv("_INITIAL_ADMIN_EMAIL", normalized_email.upper())
        monkeypatch.setenv("_INITIAL_ADMIN_PASSWORD", "DifferentStrongPass!9999")
        assert admin_bootstrap.bootstrap_initial_admin_from_env(sync_url) is False

        # Login succeeds only with the originally provisioned password.
        wrong_login = await unauthenticated_client.post(
            "/api/v1/auth/token",
            json={
                "email_address": normalized_email,
                "password": "DifferentStrongPass!9999",
            },
        )
        assert wrong_login.status_code == 401

        good_login = await unauthenticated_client.post(
            "/api/v1/auth/token",
            json={"email_address": normalized_email, "password": strong_password},
        )
        assert good_login.status_code == 200
        assert "admin" in good_login.json()["scopes"]
    finally:
        with sync_engine.begin() as sync_conn:
            sync_conn.execute(
                sa.text("DELETE FROM users WHERE lower(email_address) = :email"),
                {"email": normalized_email},
            )
            if created_role_id is not None:
                sync_conn.execute(
                    sa.text("DELETE FROM roles WHERE id = :rid"),
                    {"rid": created_role_id},
                )
        sync_engine.dispose()


def test_startup_bootstrap_fails_closed_on_invalid_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Partial/weak env vars or missing DB URI fail closed without echoing secrets."""
    secret_pw = "WeakShort1!"
    monkeypatch.setenv("_INITIAL_ADMIN_EMAIL", "admin@school.org")
    monkeypatch.setenv("_INITIAL_ADMIN_PASSWORD", secret_pw)
    with pytest.raises(ValueError) as exc_info:
        admin_bootstrap.bootstrap_initial_admin_from_env(
            "postgresql://postgres:postgres@localhost:5433/postgres"
        )
    assert secret_pw not in str(exc_info.value)

    monkeypatch.setenv("_INITIAL_ADMIN_PASSWORD", "ValidStrongPassword!1234")
    with pytest.raises(RuntimeError, match="database URI"):
        admin_bootstrap.bootstrap_initial_admin_from_env("")
