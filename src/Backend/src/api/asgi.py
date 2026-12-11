"""ASGI entrypoint for the AIRA backend service."""

import logging

import alembic.config
import bcrypt

# Apply monkeypatch to bcrypt for passlib compatibility in Python 3.13
if not hasattr(bcrypt, "__about__"):

    class _BcryptAbout:
        __version__ = getattr(bcrypt, "__version__", "")

    bcrypt.__about__ = _BcryptAbout()  # type: ignore[attr-defined]

from . import dependencies, factory, typings  # noqa: E402
from .helpers import admin_bootstrap  # noqa: E402

alembic_args = [
    "-c",
    "alembic.ini",
    "--raiseerr",
    "upgrade",
    "head",
]
try:
    alembic.config.main(argv=alembic_args)
except Exception as e:
    logging.getLogger(__name__).warning("Alembic migration skipped in worker: %s", e)


container = dependencies.create_container()
_settings = container.get(typings.Settings)
_database_uri = (
    _settings.get("database_test_uri")
    if _settings.get("test_mode") == "1"
    else _settings.get("database_uri")
)
admin_bootstrap.bootstrap_initial_admin_from_env(_database_uri)

app = factory.create_app(container)
