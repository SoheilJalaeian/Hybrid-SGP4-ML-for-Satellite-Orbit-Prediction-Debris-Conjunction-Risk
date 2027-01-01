"""Test offline replay control flow without redistributing the historical cache."""
import hashlib
import json
from pathlib import Path
import socket
import sys
from unittest.mock import MagicMock

import pytest
import requests

import run
from src import data


def test_fixed_source():
    esa = json.loads(Path("outputs/sources.json").read_text())["esa.zip"]
    assert (esa["bytes"], esa["sha256"], esa["md5"]) == (
        data.ESA_SIZE, data.ESA_SHA256, data.ESA_MD5)


def test_archive_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "RAW", tmp_path)
    monkeypatch.setattr(data, "ESA_SIZE", 4)
    monkeypatch.setattr(data, "ESA_SHA256", hashlib.sha256(b"good").hexdigest())
    monkeypatch.setattr(data, "ESA_MD5", hashlib.md5(b"good").hexdigest())
    response = MagicMock(status_code=200, headers={})
    response.__enter__.return_value = response
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: response)
    for payload in (b"goo", b"good!", b"fake"):
        response.iter_content.return_value = [payload[:2], payload[2:]]
        with pytest.raises(ValueError, match="ESA archive"):
            data.cache(True, {"esa.zip"})
        assert not list(tmp_path.iterdir())
    response.iter_content.return_value = [b"go", b"od"]
    manifest = data.cache(True, {"esa.zip"})
    assert data.cache(False, {"esa.zip"}) == manifest
    path = tmp_path / "esa.zip"
    path.write_bytes(b"fake")
    manifest["esa.zip"]["sha256"] = data.digest(path)
    data.save(tmp_path / "manifest.json", manifest)
    with pytest.raises(ValueError, match="mismatch"):
        data.cache(False, {"esa.zip"})


def test_replay_command(tmp_path, monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("network request in offline replay")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    monkeypatch.chdir(tmp_path)
    data.RAW.mkdir(parents=True)
    Path("requirements.txt").write_text("")
    snapshot = "2026-01-01T00:00:00+00:00"
    manifest = {}
    for name, url in data.URLS.items():
        path = data.RAW / name
        path.write_bytes(b"fixture")
        manifest[name] = dict(url=url, retrieved_utc=snapshot, sha256=data.digest(path))
    monkeypatch.setattr(data, "ESA_SIZE", 7)
    monkeypatch.setattr(data, "ESA_SHA256", manifest["esa.zip"]["sha256"])
    data.save(data.RAW / "manifest.json", manifest)
    prior = dict(config={"split_fractions": [0.7, 0.15, 0.15]}, snapshot_utc=snapshot,
                 hashes={k: v["sha256"] for k, v in manifest.items()},
                 sample_ids=[1], forecast_splits=[2], event_splits=[3],
                 metrics=dict(forecast=1, risk=2, catalog=3), tables={})
    for name in ("forecasts", "events", "oof", "sample", "bands", "approaches"):
        prior["tables"][name] = hashlib.sha256(b"row").hexdigest()

    def forecast(cfg, sources, out, splits):
        assert splits == [2]
        for name in prior["tables"]:
            (out / (name + ".csv")).write_bytes(b"row")
        return None, 1, splits

    monkeypatch.setattr(run.forecast, "analyze", forecast)
    monkeypatch.setattr(run.risk, "analyze", lambda *args: (None, 2, args[-1]))
    monkeypatch.setattr(run.catalog, "analyze", lambda *args: (None, None, 3, args[-1]))
    monkeypatch.setattr(run.report, "write", lambda *args: None)
    monkeypatch.setattr(sys, "argv", ["run.py", "--offline", "--replay", "prior.json",
                                     "--out", "replayed"])
    data.save(Path("prior.json"), prior)
    run.main()
    replay = json.loads(Path("replayed/run.json").read_text())
    assert replay["replay_verified"] and replay["tables"] == prior["tables"]
    prior["hashes"]["weather.csv"] = "changed"
    data.save(Path("prior.json"), prior)
    with pytest.raises(ValueError, match="raw.weather.csv"):
        run.main()
