"""Conexão com o banco. SQLite por padrão; qualquer URL do SQLAlchemy serve."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, create_engine, event

from .models import Base

DEFAULT_URL = "sqlite:///data/sportsdata.db"


def connect(url: str = DEFAULT_URL) -> Engine:
    """Cria a engine e as tabelas que ainda não existem."""
    if url.startswith("sqlite:///") and ":memory:" not in url:
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url)

    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def _enforce_foreign_keys(connection, _record):  # o SQLite ignora FKs por padrão
            connection.execute("PRAGMA foreign_keys = ON")

    Base.metadata.create_all(engine)
    return engine
