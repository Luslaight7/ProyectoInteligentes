"""Arranque, errores, configuración y migraciones reales."""

from unittest.mock import Mock

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import OperationalError

from app.config import Settings
from app.main import create_app
from conftest import migrate


def test_health_and_openapi(system):
    response = system.client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
    assert response.headers["X-Request-ID"]
    specification = system.client.get("/openapi.json").json()
    assert "/auth/login" in specification["paths"]
    assert specification["paths"]["/users"]["get"]["security"]
    assert system.client.get("/docs").status_code == 200


def test_health_missing_migration(settings, temporary_engine):
    with TestClient(create_app(settings, engine=temporary_engine)) as client:
        assert client.get("/health").status_code == 503


def test_health_database_unavailable_no_secret(settings, caplog):
    engine = Mock()
    engine.connect.side_effect = OperationalError("SELECT 1", {}, Exception("secret-database-password"))
    with TestClient(create_app(settings, engine=engine)) as client:
        response = client.get("/health")
    assert response.status_code == 503
    assert "secret-database-password" not in response.text + caplog.text


def test_migration_upgrade_idempotent_downgrade(temporary_engine):
    migrate(temporary_engine)
    migrate(temporary_engine)
    assert set(inspect(temporary_engine).get_table_names()) == {"users", "auth_sessions", "audit_events", "materials", "stock_balances", "stock_movements", "alembic_version", "suppliers", "purchase_orders", "purchase_order_lines", "goods_receipts", "purchase_events", "stock_adjustments", "adjustment_operations", "purchase_order_reopenings", "receipt_corrections", "receipt_correction_operations", "supplier_returns", "replacement_agreements", "replacement_receipts", "finished_products", "bom_versions", "bom_lines", "production_plans", "production_plan_operations", "production_plan_change_requests", "material_replenishment_settings", "replenishment_forecast_publications",
        "replenishment_cases", "replenishment_case_events", "replenishment_order_links", "replenishment_material_history",
        "risk_incidents", "risk_incident_events", "risk_alert_deliveries", "risk_alert_group_members", "notification_runs",
        "notification_report_deliveries", "notification_recheck_requests", "notification_android_devices",
        "notification_android_deliveries"}
    with temporary_engine.connect() as connection:
        assert MigrationContext.configure(connection).get_current_revision() == "0024_group_risk_alerts"
    migrate(temporary_engine, "0001_baseline", downgrade=True)
    assert inspect(temporary_engine).get_table_names() == ["alembic_version"]
    migrate(temporary_engine)
    assert "users" in inspect(temporary_engine).get_table_names()


def test_models_match_migration(engine):
    config = Config("alembic.ini")
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.check(config)


def test_database_available(engine):
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version()" )).startswith("PostgreSQL 17.")


@pytest.mark.parametrize("field", ["postgres_password", "jwt_secret"])
def test_placeholder_rejected_without_echo(settings, field):
    values = settings.model_dump()
    values[field] = "CHANGE_ME_GENERATE_LOCALLY"
    with pytest.raises(ValidationError) as error:
        Settings(**values)
    assert "CHANGE_ME_GENERATE_LOCALLY" not in str(error.value)


def test_password_special_characters_in_url(settings):
    from pydantic import SecretStr
    value = "@:%/?#" * 8
    updated = settings.model_copy(update={"postgres_password": SecretStr(value)})
    assert updated.database_url.password == value
    assert value not in str(updated.database_url)
