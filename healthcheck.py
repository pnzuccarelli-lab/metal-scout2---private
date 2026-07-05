#!/usr/bin/env python3
"""Metal Scout health check — designed to run unattended on a schedule.

Checks (stdlib only, so it works even if project deps are broken):
  1. data.json exists and is fresh (scanner actually scanning)
  2. dashboard HTTP server responds
  3. spot prices present and not stale
  4. every enabled source reported ok on the last scan
  5. recent ERROR lines in metal_scout.log
  6. SQLite DB reachable; listing counts and skip rate
  7. (--with-tests) unit test suite passes

Output:
  * human-readable report -> reports/healthcheck_latest.txt (+ timestamped copy)
  * machine-readable      -> reports/healthcheck_latest.json
  * exit code 0 = healthy, 1 = problems found (cron/Task Scheduler can act on it)

Usage:
  python healthcheck.py [--with-tests] [--config config.yaml]
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPORTS = ROOT / "reports"

OK, WARN, FAIL = "OK", "WARN", "FAIL"


def load_cfg(path: Path) -> dict:
    """Minimal YAML-ish read without PyYAML dependence: try yaml, fall back
    to defaults so the health check itself never dies on a missing dep."""
    try:
        import yaml  # type: ignore
        with open(path, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception:
        return {}


def check_data_json(cfg, results):
    p = ROOT / "dashboard_out" / "data.json"
    interval_min = int(cfg.get("scan_interval_minutes", 12) or 12)
    if not p.exists():
        results.append((FAIL, "data.json",
                        "missing — scanner has never completed a scan (is run.py running?)"))
        return None
    age_min = (time.time() - p.stat().st_mtime) / 60
    limit = interval_min * 3
    lvl = OK if age_min <= limit else FAIL
    results.append((lvl, "data.json",
                    f"age {age_min:.0f} min (limit {limit} min at {interval_min}-min scans)"
                    + ("" if lvl == OK else " — scanner appears stalled or stopped")))
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        results.append((FAIL, "data.json", f"unreadable/corrupt: {e}"))
        return None


def check_server(cfg, results):
    dash = cfg.get("dashboard") or {}
    host = dash.get("host", "127.0.0.1")
    port = dash.get("port", 8765)
    url = f"http://{host}:{port}/dashboard.html"
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            lvl = OK if r.status == 200 else FAIL
            results.append((lvl, "http server", f"{url} -> {r.status}"))
    except Exception as e:
        results.append((FAIL, "http server",
                        f"{url} unreachable ({e}) — run.py not running?"))


def check_spot(data, results):
    if data is None:
        return
    spot = data.get("spot") or {}
    for metal in ("gold", "silver"):
        q = spot.get(metal)
        if not q:
            results.append((FAIL, f"spot {metal}",
                            f"no price ever fetched"
                            + (f" — last error: {spot.get('error')}" if spot.get("error") else "")))
        elif q.get("stale"):
            results.append((WARN, f"spot {metal}",
                            f"STALE {q.get('age_minutes', '?')} min old "
                            f"(provider {q.get('provider')}) — melt values suspect"))
        else:
            results.append((OK, f"spot {metal}",
                            f"${q['usd_per_ozt']:.2f}/ozt, {q.get('age_minutes', '?')} min old"))


def check_sources(data, results):
    if data is None:
        return
    sources = data.get("sources") or []
    if not sources:
        results.append((WARN, "sources", "no sources ran on last scan (all disabled?)"))
    for s in sources:
        lvl = OK if s.get("ok") else FAIL
        msg = f"{s.get('listings_found', 0)} listings, {s.get('listings_skipped', 0)} skipped"
        if not s.get("ok"):
            msg = f"errored: {s.get('message', '')[:160]}"
        results.append((lvl, f"source {s.get('source')}", msg))


def check_log(results, hours=6.0):
    p = ROOT / "metal_scout.log"
    if not p.exists():
        results.append((WARN, "log", "metal_scout.log not found"))
        return
    cutoff = time.time() - hours * 3600
    errors = []
    ts_re = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")
    try:
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines()[-4000:]:
            if " ERROR " not in line and " CRITICAL " not in line:
                continue
            m = ts_re.match(line)
            if m:
                t = time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"))
                if t < cutoff:
                    continue
            errors.append(line.strip())
    except Exception as e:
        results.append((WARN, "log", f"could not parse: {e}"))
        return
    if errors:
        sample = "; ".join(e[:110] for e in errors[:3])
        results.append((WARN, "log",
                        f"{len(errors)} ERROR lines in last {hours:.0f}h — e.g. {sample}"))
    else:
        results.append((OK, "log", f"no ERROR lines in last {hours:.0f}h"))


def check_db(results):
    p = ROOT / "metal_scout.db"
    if not p.exists():
        results.append((WARN, "db", "metal_scout.db not found (no scan yet?)"))
        return
    try:
        conn = sqlite3.connect(str(p))
        total = conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
        fresh = conn.execute(
            "SELECT COUNT(*) FROM listings WHERE last_seen >= ?",
            (time.time() - 6 * 3600,)).fetchone()[0]
        skipped = conn.execute(
            "SELECT COUNT(*) FROM skipped WHERE ts >= ?",
            (time.time() - 6 * 3600,)).fetchone()[0]
        conn.close()
        lvl = OK
        note = ""
        if fresh == 0 and total > 0:
            lvl, note = WARN, " — nothing seen in 6h; scanner or sources may be down"
        if fresh and skipped > fresh * 0.5:
            lvl, note = WARN, " — high skip rate; parser may need attention (see skip log)"
        results.append((lvl, "db",
                        f"{total} listings total, {fresh} seen in last 6h, "
                        f"{skipped} skipped in last 6h{note}"))
    except Exception as e:
        results.append((FAIL, "db", f"unreadable: {e}"))


def check_tests(results):
    try:
        r = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
            cwd=ROOT, capture_output=True, text=True, timeout=120)
        if r.returncode == 0:
            results.append((OK, "unit tests", "suite passed"))
        else:
            tail = (r.stderr or r.stdout).strip().splitlines()[-1:]
            results.append((FAIL, "unit tests", f"suite FAILED: {' '.join(tail)}"))
    except Exception as e:
        results.append((WARN, "unit tests", f"could not run: {e}"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--with-tests", action="store_true")
    ap.add_argument("--config", default="config.yaml")
    args = ap.parse_args()

    cfg = load_cfg(ROOT / args.config)
    results: list[tuple[str, str, str]] = []

    data = check_data_json(cfg, results)
    check_server(cfg, results)
    check_spot(data, results)
    check_sources(data, results)
    check_log(results)
    check_db(results)
    if args.with_tests:
        check_tests(results)

    worst = FAIL if any(l == FAIL for l, _, _ in results) else (
        WARN if any(l == WARN for l, _, _ in results) else OK)

    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    lines = [f"Metal Scout health check — {stamp} — overall: {worst}", "-" * 72]
    lines += [f"[{lvl:<4}] {name:<16} {msg}" for lvl, name, msg in results]
    report = "\n".join(lines) + "\n"

    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "healthcheck_latest.txt").write_text(report, encoding="utf-8")
    (REPORTS / f"healthcheck_{time.strftime('%Y%m%d_%H%M%S')}.txt").write_text(
        report, encoding="utf-8")
    (REPORTS / "healthcheck_latest.json").write_text(json.dumps({
        "ts": time.time(), "overall": worst,
        "checks": [{"level": l, "name": n, "message": m} for l, n, m in results],
    }, indent=2), encoding="utf-8")

    print(report)
    sys.exit(0 if worst == OK else 1)


if __name__ == "__main__":
    main()
