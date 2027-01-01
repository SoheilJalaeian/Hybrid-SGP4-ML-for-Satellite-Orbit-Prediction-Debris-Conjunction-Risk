"""Immutable input cache and source provenance."""
import hashlib
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

RAW = Path("data/raw")
# Zenodo record 4463683, re-downloaded and matched to outputs/sources.json.
ESA_SIZE = 221128642
ESA_SHA256 = "df1500146705305006ea506eeccc97f5c2e9593928d6650c503c4f5b5529d0bb"
ESA_MD5 = "d19dc8875229f2f6893253c38adddc87"
BASE = "https://celestrak.org/"
HISTORY = {"noaa-15": 25338, "noaa-16": 26536, "landsat5": 14780}
DESIGNATORS = {25338: "98030A", 26536: "00055A", 14780: "84021A"}
GROUPS = ("active", "cosmos-2251-debris")
URLS = {
    "esa.zip": "https://zenodo.org/records/4463683/files/Collision%20Avoidance%20Challenge%20-%20Dataset.zip?download=1",
    **{f"{k}.zip": BASE + f"NORAD/archives/legacy/{k}.zip" for k in HISTORY},
    "weather.csv": BASE + "SpaceData/SW-All.csv",
    **{f"{k}.csv": BASE + f"NORAD/elements/gp.php?GROUP={k}&FORMAT=csv" for k in GROUPS},
}


def now():
    return datetime.now(UTC).isoformat()


def digest(path, algorithm="sha256"):
    with path.open("rb") as f:
        return hashlib.file_digest(f, algorithm).hexdigest()


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n", encoding="utf8")
    tmp.replace(path)


def verify_esa(path, sha):
    if path.stat().st_size != ESA_SIZE or sha != ESA_SHA256:
        raise ValueError("ESA archive size or SHA-256 mismatch")


def download(name, url, file):
    import requests

    fixed = name == "esa.zip"
    with tempfile.TemporaryDirectory(dir=file.parent) as folder:
        tmp = Path(folder) / "pending"
        total = 0
        sha = hashlib.sha256()
        with requests.get(url, headers={"Accept-Encoding": "gzip"},
                          allow_redirects=fixed, stream=True, timeout=(20, 180)) as r:
            if r.status_code != 200:
                raise RuntimeError(f"{url}: HTTP {r.status_code}. Stopping downloads.")
            with tmp.open("xb") as writer:
                for chunk in r.iter_content(1024 * 256):
                    total += len(chunk)
                    if fixed and total > ESA_SIZE:
                        raise ValueError("ESA archive exceeds expected size")
                    sha.update(chunk)
                    writer.write(chunk)
            meta = dict(url=url, retrieved_utc=now(), server_date=r.headers.get("Date"),
                        last_modified=r.headers.get("Last-Modified"), bytes=total,
                        sha256=sha.hexdigest())
        if fixed:
            verify_esa(tmp, meta["sha256"])
            meta["md5"] = digest(tmp, "md5")
            if meta["md5"] != ESA_MD5:
                raise ValueError("Archive differs from the published Zenodo MD5")
        os.link(tmp, file)
        return meta


def cache(fetch=False, only=None):
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / "manifest.json"
    manifest = json.loads(path.read_text()) if path.exists() else {}
    for name, url in URLS.items():
        if only and name not in only:
            continue
        file = RAW / name
        if name in manifest:
            sha = digest(file)
            if name == "esa.zip":
                verify_esa(file, sha)
            if manifest[name]["url"] != url or sha != manifest[name]["sha256"]:
                raise ValueError(f"Cache provenance mismatch: {file}")
            continue
        if not fetch or file.exists():
            raise FileNotFoundError(f"Missing verified cache entry: {file}")
        print("Downloading", url, flush=True)
        meta = download(name, url, file)
        manifest[name] = meta
        save(path, manifest)
        print(name, meta, flush=True)
    return manifest



def parse_tles(lines, expected):
    from collections import Counter
    from sgp4.api import Satrec
    from sgp4.io import compute_checksum
    from datetime import timedelta
    from sgp4.conveniences import check_satrec

    counts, records = Counter(), {}
    for i, first in enumerate(lines):
        if first.startswith("2 ") and (not i or not lines[i-1].startswith("1 ")):
            counts["orphan_second"] += 1
        if not first.startswith("1 "):
            continue
        counts["rows"] += 1
        second = lines[i+1] if i+1 < len(lines) else ""
        if (not second.startswith("2 ") or first[2:7] != second[2:7]
                or not first[2:7].strip().isdigit() or int(first[2:7]) != expected):
            counts["bad_pair"] += 1
            continue
        if any(len(x) < 69 or x[68] != str(compute_checksum(x)) for x in (first, second)):
            counts["bad_checksum"] += 1
            continue
        if expected in DESIGNATORS and first[9:17].strip() not in ("", DESIGNATORS[expected]):
            counts["wrong_designator"] += 1
            continue
        try:
            sat = Satrec.twoline2rv(first, second)
            check_satrec(sat)
            if sat.error or sat.no_kozai <= 0 or not 0 <= sat.ecco < 1:
                raise ValueError
            # Exactly 864 microseconds per last TLE epoch digit (10^-8 day).
            year = sat.epochyr + (1900 if sat.epochyr >= 57 else 2000)
            epoch = datetime(year, 1, 1, tzinfo=UTC) + timedelta(
                days=int(first[20:23])-1, microseconds=int(first[24:32])*864)
        except (ValueError, OverflowError):
            counts["invalid"] += 1
            continue
        if epoch in records:
            counts["duplicates"] += 1
            if records[epoch][1:] != (first, second):
                counts["conflicts"] += 1
            continue
        records[epoch] = (sat, first, second)
    return sorted((t, v[0]) for t, v in records.items()), dict(counts)


def history(manifest):
    from zipfile import ZipFile
    for name, num in HISTORY.items():
        key = name + ".zip"
        with ZipFile(RAW / key) as archive:
            lines = [line for member in archive.namelist()
                     for line in archive.read(member).decode("ascii").splitlines()]
        rows, counts = parse_tles(lines, num)
        if not rows:
            raise ValueError(f"No valid TLEs: {key} {counts}")
        manifest[key].update(counts, norad=num, valid=len(rows),
                             first=rows[0][0].isoformat(), last=rows[-1][0].isoformat())
        print(key, manifest[key], flush=True)
        yield num, rows
