import os
from logging.config import fileConfig
from sqlalchemy import engine_from_config
from sqlalchemy import pool
from alembic import context
from app.config import get_settings
from app.try_database import Base
from app.models import * 

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()

if settings.DATABASE_URL:
    config.set_main_option('sqlalchemy.url', settings.DATABASE_URL)
else:
    pass

target_metadata = Base.metadata

# Tabelas criadas fora dos modelos, que o autogenerate não deve propor apagar
_TABELAS_FORA_DOS_MODELOS = {"correcao_fuso_reservas"}  # scripts/corrigir_fuso_reservas.py


def include_object(object, name, type_, reflected, compare_to):
    return not (type_ == "table" and name in _TABELAS_FORA_DOS_MODELOS)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.
    
    O 'url' virá do 'config.set_main_option' que fizemos acima.
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        include_object=include_object,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    A 'engine' será criada a partir do 'sqlalchemy.url'
    que definimos programaticamente.
    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection, 
            target_metadata=target_metadata,
            compare_type=True,
            include_object=include_object,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()