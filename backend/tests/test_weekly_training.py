from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
import json

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai import weekly_training as weekly
from app.ai.evaluation import HORIZONS, METHODS, Metrics
from app.ai.registry import forecast
from app.ai.reviewed_history import FIELDS, read_reviewed_history
from app.ai.series import Observation, Series
from app.ai.training_schedule import TRAINING_LOCK, run_due


SUNDAY = datetime(2026, 12, 6, 8, tzinfo=UTC)


def file_with_rows(tmp_path, *rows):
    path = tmp_path / "observations.csv"
    path.write_text("\n".join([",".join(FIELDS), *rows]) + "\n", encoding="utf-8")
    return path


def test_only_observed_and_available_values_enter_training(tmp_path):
    path = file_with_rows(tmp_path,
                          "product,TAB,pza,2026-12-01,2026-12-02,observed,0",
                          "product,TAB,pza,2026-12-02,2026-12-03,censored,",
                          "product,TAB,pza,2026-12-03,2026-12-07,observed,30",
                          "direct,CABLE,m,2026-12-04,2026-12-06,observed,2.375")
    cable, product = read_reviewed_history(path, SUNDAY.date())
    assert cable.observed_before(SUNDAY.date()) == {date(2026, 12, 4): Decimal("2.375")}
    assert product.observed_before(SUNDAY.date()) == {date(2026, 12, 1): Decimal(0)}
    path = file_with_rows(tmp_path, "direct,CABLE,m,2026-12-04,2026-12-06,censored,0")
    with pytest.raises(ValueError, match="fila 2"):
        read_reviewed_history(path, SUNDAY.date())


def test_sunday_schedule_and_persistent_run_marker(temporary_engine, tmp_path):
    path = file_with_rows(tmp_path, "product,TAB,pza,2026-12-01,2026-12-02,observed,1")
    registry = tmp_path / "models"
    with Session(temporary_engine) as db:
        assert run_due(db, path, registry, time(2), now=SUNDAY - timedelta(seconds=1))["status"] == "fuera_de_horario"
        assert run_due(db, path, registry, time(2), now=SUNDAY + timedelta(days=1))["status"] == "fuera_de_horario"
        result = run_due(db, path, registry, time(2), now=SUNDAY)
    assert result == {"status": "finalizado", "cutoff": "2026-12-06", "series": {"product/TAB": "historial_insuficiente"}}
    assert json.loads((registry / "weekly-runs" / "2026-12-06.json").read_text()) == result
    with Session(temporary_engine) as db:
        assert run_due(db, path, registry, time(2), now=SUNDAY)["status"] == "ya_ejecutado"


def test_training_lock_excludes_another_worker(temporary_engine, tmp_path):
    with Session(temporary_engine) as leader, Session(temporary_engine) as follower:
        leader.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": TRAINING_LOCK})
        result = run_due(follower, tmp_path / "missing.csv", tmp_path, time(2), now=SUNDAY)
        assert result["status"] == "ocupado"


def test_compares_at_historical_origins_and_keeps_last_one_for_holdout(monkeypatch):
    cutoff = SUNDAY.date()
    history = tuple(Observation(cutoff - timedelta(days=i), Decimal(10), "observed",
                                cutoff - timedelta(days=i - 1)) for i in range(200, 0, -1))
    series = Series("product", "TAB", "pza", history)

    def candidates(series, origin):
        assert max(series.observed_before(origin)) == origin - timedelta(days=1)
        return {method: (10 if method == "regression_tree/direct" else 12,) * 90 for method in METHODS}

    monkeypatch.setattr(weekly, "forecast_candidates", candidates)
    name, validation, holdout, origins = weekly.compare(series, cutoff)
    assert name == "regression_tree/direct"
    assert len(origins) == 3 and origins == sorted(origins)
    assert validation[name][90] == Metrics(2, 0, 0, 0)
    assert holdout[name][90] == Metrics(1, 0, 0, 0)


def test_weekly_artifact_is_readable_and_failed_fit_keeps_previous(monkeypatch, tmp_path):
    cutoff = SUNDAY.date()
    history = tuple(Observation(cutoff - timedelta(days=i), Decimal(8 + i % 7), "observed",
                                cutoff - timedelta(days=i - 1)) for i in range(220, 0, -1))
    series = Series("product", "TAB", "pza", history)
    candidate = "regression_tree/direct"
    validation = {m: {h: Metrics(2, 0 if m == candidate else 2, 0, 0) for h in HORIZONS} for m in METHODS}
    holdout = {m: {h: Metrics(1, 0 if m == candidate else 2, 0, 0) for h in HORIZONS} for m in METHODS}
    monkeypatch.setattr(weekly, "compare", lambda *_: (candidate, validation, holdout, ["old", "middle", "last"]))
    assert weekly.train_series(series, cutoff, tmp_path) == candidate
    artifact = tmp_path / "product" / "TAB" / f"{cutoff}.json"
    saved = artifact.read_bytes()
    assert forecast(series, cutoff, 7, tmp_path)[0].quality_status == "validated_model"
    next_sunday = cutoff + timedelta(days=7)
    assert weekly.train_series(series, next_sunday, tmp_path) == "sin_datos_nuevos"
    updated = Series("product", "TAB", "pza", history + (Observation(cutoff, Decimal(9), "observed", cutoff + timedelta(days=1)),))

    def failed(*args):
        raise ValueError("Fallo de entrenamiento")

    monkeypatch.setattr(weekly, "fit_candidate", failed)
    assert weekly.train_series(updated, next_sunday, tmp_path) == "ajuste_fallido"
    assert artifact.read_bytes() == saved
    assert forecast(updated, next_sunday, 7, tmp_path)[0].quality_status == "validated_model"
