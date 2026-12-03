"""Ejecutar migraciones; credenciales solo desde configuración del entorno."""

from alembic import context

from app.config import Settings
from app.database import Base, make_engine
from app import models  # noqa: F401: registrar entidades para autogeneración/check.
from app.materials import models as material_models  # noqa: F401
from app.inventory import models as inventory_models  # noqa: F401
from app.purchasing import models as purchasing_models  # noqa: F401
from app.adjustments import models as adjustment_models  # noqa: F401
from app.production import models as production_models  # noqa: F401
from app.replenishment import models as replenishment_models  # noqa: F401
from app.notifications import models as notification_models  # noqa: F401

config = context.config


def run_on(connection):
    context.configure(connection=connection, target_metadata=Base.metadata,
                      compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(url=Settings().database_url, target_metadata=Base.metadata,
                      literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()
elif config.attributes.get("connection") is not None:
    run_on(config.attributes["connection"])
else:
    engine = make_engine(Settings())
    with engine.connect() as connection:
        run_on(connection)
    engine.dispose()
