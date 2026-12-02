"""
Prepara o schema do banco antes de a API subir (chamado pelo init.sh).

- Banco novo (sem a tabela alembic_version): cria o schema atual com create_all e marca a
  revisão head, como o init.sh fazia antes.
- Banco existente (com alembic_version): roda `alembic upgrade head`. É o caso do banco restaurado
  do RDS, que está em c1d2e3f4a5b6, e de qualquer deploy com migration nova. O antigo
  `create_all` + `stamp head` marcaria as migrations como aplicadas sem rodá-las (por exemplo,
  b8c9d0e1f2a3 não criaria alocacao.google_owner_id).

Uma migration que falhar sai com código diferente de zero, e o init.sh (set -e) impede a subida.

Bancos de desenvolvimento que já passaram por `stamp head` com b8c9d0e1f2a3 no repositório estão
sem a coluna google_owner_id. Para corrigir (de backend/):
    alembic stamp a7b8c9d0e1f2 && alembic upgrade head
"""
import os
import sys

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect

from app.try_database import Base, engine
from app.models import *  # noqa: F401,F403 - registra todos os modelos

ALEMBIC_INI = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'alembic.ini'))


def current_revision(bind) -> str | None:
    with bind.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def prepare(bind, alembic_cfg) -> str:
    """Devolve "upgrade" ou "create" conforme o caminho seguido."""
    # print em vez de logging: o env.py do Alembic chama fileConfig, que desliga os loggers já criados
    if inspect(bind).has_table("alembic_version"):
        before = current_revision(bind)
        print(f"Banco existente na revisão {before}: aplicando migrations (alembic upgrade head)", flush=True)
        command.upgrade(alembic_cfg, "head")
        print(f"Revisão {before} -> {current_revision(bind)}", flush=True)
        return "upgrade"

    print("Banco sem alembic_version: criando o schema atual e marcando head", flush=True)
    Base.metadata.create_all(bind=bind)
    command.stamp(alembic_cfg, "head")
    print(f"Schema criado na revisão {current_revision(bind)}", flush=True)
    return "create"


def main() -> None:
    prepare(engine, Config(ALEMBIC_INI))


if __name__ == "__main__":
    main()
