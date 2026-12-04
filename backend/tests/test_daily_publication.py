from datetime import datetime, time, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import daily_publication
from app.ai.daily_publication import MEXICO_CITY, run_daily_publication
from app.ai.training_schedule import run_due
from app.models import AuditEvent
from app.notifications.models import RecheckRequest
from app.replenishment.models import ForecastPublication
from test_production_bom import create_bom, create_material, create_product
from test_production_plans import activate
from test_replenishment_forecasts import input_for
from test_weekly_training import file_with_rows


def local_clock(engine):
    with Session(engine) as db:
        today = db.scalar(select(func.clock_timestamp())).astimezone(MEXICO_CITY).date()
    return datetime.combine(today, time(6), MEXICO_CITY)


def test_publication_enters_operational_projection_once_and_keeps_simulation_separate(system, tmp_path):
    material, product = create_material(system, unit="pza"), create_product(system)
    activate(system, product, create_bom(system, product["id"], material, quantity="8").json())
    now = local_clock(system.engine)
    today, yesterday = now.date(), now.date() - timedelta(days=1)
    history = file_with_rows(tmp_path,
        f"product,{product['sku']},pza,{yesterday},{today},observed,3",
        f"direct,{material['sku']},pza,{yesterday},{today},observed,5",
        f"direct,INEXISTENTE,pza,{yesterday},{today},observed,100")
    registry = tmp_path / "models"
    with Session(system.engine) as db:
        before = db.scalar(select(func.count()).select_from(RecheckRequest))
        assert run_daily_publication(db, history, registry, time(6), "admin",
                                     now=now - timedelta(seconds=1))["status"] == "fuera_de_horario"
        assert run_daily_publication(db, history, registry, time(6), "compras",
                                     now=now)["status"] == "administrador_no_disponible"
        result = run_daily_publication(db, history, registry, time(6), "admin", now=now)
        assert result["series"] == {"direct/INEXISTENTE": "catalogo_incompatible",
                                    f"direct/{material['sku']}": "baseline", f"product/{product['sku']}": "baseline"}
        retry = run_daily_publication(db, history, registry, time(6), "admin", now=now)
        assert retry["series"][f"product/{product['sku']}"] == "ya_publicado"
        assert db.scalar(select(func.count()).select_from(RecheckRequest)) == before + 2
        audits = db.scalars(select(AuditEvent).where(AuditEvent.operation == "replenishment.forecast.scheduled")).all()
        assert len(audits) == 2
        assert {event.actor_id for event in audits} == {system.users["admin"]}
        assert {row.source for row in db.scalars(select(ForecastPublication))} == {"operational"}

    path = f"/replenishment/projections/{material['id']}"
    headers = system.headers("compras")
    normal = system.client.get(path, params={"horizon": 2}, headers=headers).json()
    assert [Decimal(day["known_demand"]) for day in normal["projection"]["days"]] == [29, 29]
    assert all(row["quality"] == "baseline" and row["horizon"] == 90 for row in normal["forecast_sources"])
    simulation = system.client.get(path, params={"horizon": 2, "forecast_source": "simulation"}, headers=headers).json()
    assert simulation["forecast_sources"] == []


def test_unavailable_series_replaces_yesterdays_forecast_but_preserves_manual_same_day(system, tmp_path):
    item = create_material(system, unit="pza")
    manual = create_material(system, sku="MANUAL", unit="pza")
    now = local_clock(system.engine)
    today, yesterday = now.date(), now.date() - timedelta(days=1)
    for material, cutoff in ((item, yesterday), (manual, today)):
        payload = input_for(cutoff, material_id=material["id"], source="operational",
                            quantities=["9"] * 90, method="naive", quality="baseline")
        assert system.client.post("/replenishment/forecasts", json=payload, headers=system.headers()).status_code == 201
    history = file_with_rows(tmp_path,
        f"direct,{item['sku']},pza,{yesterday},{today},censored,",
        f"direct,{manual['sku']},pza,{yesterday},{today},observed,4")
    with Session(system.engine) as db:
        result = run_daily_publication(db, history, tmp_path, time(6), "admin", now=now)
        assert result["series"] == {f"direct/{item['sku']}": "unavailable", "direct/MANUAL": "ya_publicado"}
    headers = system.headers()
    path = f"/replenishment/projections/{item['id']}"
    normal = system.client.get(path, headers=headers, params={"horizon": 1}).json()
    assert normal["forecast_sources"][0]["quality"] == "unavailable"
    assert normal["projection"]["days"][0]["complete"] is False


def test_daily_cut_is_rolled_back_on_failure_in_second_series(system, tmp_path, monkeypatch):
    first = create_material(system, sku="A", unit="pza")
    second = create_material(system, sku="B", unit="pza")
    now = local_clock(system.engine)
    today, yesterday = now.date(), now.date() - timedelta(days=1)
    history = file_with_rows(tmp_path, *(f"direct,{item['sku']},pza,{yesterday},{today},observed,1"
                                        for item in (first, second)))
    original = daily_publication.forecast

    def fails_on_second(series, *args):
        if series.code == "B":
            raise ValueError("Fallo controlado")
        return original(series, *args)

    monkeypatch.setattr(daily_publication, "forecast", fails_on_second)
    with pytest.raises(ValueError, match="Fallo controlado"), Session(system.engine) as db:
        run_daily_publication(db, history, tmp_path, time(6), "admin", now=now)
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(ForecastPublication)) == 0
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.operation == "replenishment.forecast.scheduled")) == 0


def test_publishes_real_model_from_sunday_training(system, tmp_path):
    product = create_product(system)
    today = local_clock(system.engine).date()
    cutoff = today - timedelta(days=(today.weekday() + 1) % 7)
    start = cutoff - timedelta(days=370)
    rows = []
    for index in range(370):
        day = start + timedelta(days=index)
        amount = 6 + 2 * (index % 7) + index // 14
        rows.append(f"product,{product['sku']},pza,{day},{day + timedelta(days=1)},observed,{amount}")
    history = file_with_rows(tmp_path, *rows)
    registry = tmp_path / "registry"
    with Session(system.engine) as db:
        trained = run_due(db, history, registry, time(2), now=datetime.combine(cutoff, time(2), MEXICO_CITY))
        assert trained["series"] == {f"product/{product['sku']}": "gradient_regression/recursive"}
    with Session(system.engine) as db:
        published = run_daily_publication(db, history, registry, time(6), "admin",
                                          now=datetime.combine(cutoff, time(6), MEXICO_CITY))
        assert published["series"] == {f"product/{product['sku']}": "validated_model"}
        row = db.scalars(select(ForecastPublication)).one()
        assert row.payload["training_cutoff"] == cutoff.isoformat()
        assert len(row.payload["model_version"]) == 64
        assert len(row.payload["quantities"]) == 90
        first_days = ", ".join(f"{Decimal(value):.2f}" for value in row.payload["quantities"][:3])
        print(f"Modelo validado: {row.payload['method']} | Corte de entrenamiento: {cutoff} | Horizonte: 90 días")
        print(f"Demanda pronosticada para los primeros 3 días: {first_days} pza")
