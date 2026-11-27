"""Programmatic Alembic runner so installed builds migrate on start without a CLI."""
from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy.engine import Engine

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def alembic_config(engine: Engine) -> AlembicConfig:
    cfg = AlembicConfig()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    # str(URL) percent-encodes the path (C:\ -> C%3A%5C, spaces -> %20) and Alembic stores options in
    # a ConfigParser that treats "%" as interpolation syntax, so escape it. Without this, migrations
    # crash on Windows and on macOS ("Application Support" has a space). env.py uses the engine anyway.
    cfg.set_main_option("sqlalchemy.url", engine.url.render_as_string(hide_password=False).replace("%", "%%"))
    cfg.attributes["engine"] = engine
    return cfg


def upgrade_to_head(engine: Engine) -> None:
    command.upgrade(alembic_config(engine), "head")


def make_revision(engine: Engine, message: str) -> None:  # developer helper
    command.revision(alembic_config(engine), message=message, autogenerate=True)
