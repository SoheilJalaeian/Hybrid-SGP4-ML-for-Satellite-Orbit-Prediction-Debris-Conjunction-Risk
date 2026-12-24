"""The committed dashboard must also work without a local training run."""
import json
from pathlib import Path
from statistics import median

import pytest

import build_dashboard


def snapshot():
    source = build_dashboard.DEST.read_text(encoding="utf8")
    return json.loads(source.split("const DATA = ", 1)[1].strip().removesuffix(";"))


def test_dashboard_measurements():
    data = snapshot()
    metrics = data["metrics"]
    for column, method in enumerate(build_dashboard.METHODS, start=2):
        expected = metrics["forecast"]["test"][method]
        assert len(data["forecasts"]) == expected["n"]
        assert median(r[column] for r in data["forecasts"]) == pytest.approx(expected["median"], abs=1e-6)
    rule = metrics["risk"]["test"]["model"]
    alerts = [e for e in data["events"] if e[2] >= rule["threshold"]]
    assert len(data["events"]) == metrics["risk"]["counts"]["test"]["size"]
    assert len(alerts) == rule["alerts"]
    assert sum(e[4] for e in alerts) == rule["tp"]


def test_dashboard_coverage():
    data = snapshot()
    cat = data["metrics"]["catalog"]
    assert sum(b["active"] + b["debris"] for b in data["bands"]) == sum(cat["sizes"].values())
    assert len(data["pairs"]) == cat["screen"]["flagged"]
    objects = {o["id"]: o for o in data["tracks"]["objects"]}
    duration = data["config"]["catalog"]["duration_s"]
    for obj in objects.values():
        assert (len(obj["xyz"]) // 3 - 3) * data["tracks"]["step"] >= duration
    for pair in data["pairs"]:
        assert objects[pair["debris_id"]]["debris"]
        assert not objects[pair["active_id"]]["debris"]
        assert pair["miss_km"] <= data["config"]["catalog"]["threshold_km"]
        assert "score" not in pair


@pytest.mark.skipif(not Path("outputs/run.json").exists(), reason="build local results first")
def test_dashboard_builder():
    result = build_dashboard.build(Path("outputs"))
    run = json.loads(Path("outputs/run.json").read_text(encoding="utf8"))
    assert result["snapshot"] == run["snapshot_utc"]
    assert result["metrics"] == run["metrics"]
    assert len(result["pairs"]) == run["metrics"]["catalog"]["screen"]["flagged"]
    assert "</script>" not in build_dashboard.javascript({"name": "</script>"})
