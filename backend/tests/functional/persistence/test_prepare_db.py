"""scripts/prepare_db.py: banco novo usa create_all + stamp; banco existente roda upgrade head."""
import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine, inspect, text

_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "prepare_db.py"


@pytest.fixture(scope="module")
def prepare_db():
    spec = importlib.util.spec_from_file_location("prepare_db", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def engine(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'prepare.db'}")
    yield eng
    eng.dispose()


def test_banco_novo_cria_schema_e_marca_head(prepare_db, engine):
    with patch.object(prepare_db.command, "stamp") as stamp, \
         patch.object(prepare_db.command, "upgrade") as upgrade:
        caminho = prepare_db.prepare(engine, MagicMock())

    assert caminho == "create"
    stamp.assert_called_once()
    assert stamp.call_args.args[1] == "head"
    upgrade.assert_not_called()
    tabelas = inspect(engine).get_table_names()
    assert "usuarios" in tabelas
    assert "alocacao" in tabelas


def test_banco_existente_roda_upgrade_sem_create_all(prepare_db, engine):
    # Banco restaurado do RDS: tem alembic_version numa revisão antiga
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"))
        conn.execute(text("INSERT INTO alembic_version VALUES ('c1d2e3f4a5b6')"))

    with patch.object(prepare_db.command, "stamp") as stamp, \
         patch.object(prepare_db.command, "upgrade") as upgrade, \
         patch.object(prepare_db.Base.metadata, "create_all") as create_all:
        caminho = prepare_db.prepare(engine, MagicMock())

    assert caminho == "upgrade"
    upgrade.assert_called_once()
    assert upgrade.call_args.args[1] == "head"
    stamp.assert_not_called()
    create_all.assert_not_called()


def test_revisao_atual(prepare_db, engine):
    assert prepare_db.current_revision(engine) is None
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"))
        conn.execute(text("INSERT INTO alembic_version VALUES ('b8c9d0e1f2a3')"))
    assert prepare_db.current_revision(engine) == "b8c9d0e1f2a3"
