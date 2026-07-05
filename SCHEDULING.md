# Running debugging every 6 hours

Two layers, use one or both:

1. **healthcheck.py** (included) — deterministic diagnostics: is the scanner
   alive, is data fresh, are spot prices current, did any source error, are
   there ERRORs in the log, is the skip rate suspicious, do the tests pass.
   Cheap, reliable, runs in seconds. This should be the thing on the schedule.
2. **An agent (Claude Code)** — optional second stage that only fires when the
   health check fails, reads the report + logs, investigates, and can propose
   or apply fixes. Don't run an agent blindly every 6 hours when a script can
   tell you nothing is wrong.

---

## Linux / macOS (cron)

```bash
crontab -e
```

Add (adjust the path; keep the venv python if you use one):

```cron
# Metal Scout health check every 6 hours (00:00, 06:00, 12:00, 18:00)
0 */6 * * * cd /path/to/metal_scout && /usr/bin/python3 healthcheck.py --with-tests >> reports/cron.log 2>&1
```

Exit code is 0 when healthy, 1 when anything failed — chain on it:

```cron
0 */6 * * * cd /path/to/metal_scout && ./debug_cycle.sh >> reports/cron.log 2>&1
```

macOS note: cron works, but launchd survives reboots/sleep better; if your Mac
sleeps, wrap the same command in a LaunchAgent with StartInterval 21600.

## Windows (Task Scheduler)

```powershell
schtasks /Create /TN "MetalScoutHealth" /SC HOURLY /MO 6 ^
  /TR "cmd /c cd /d C:\path\to\metal_scout && python healthcheck.py --with-tests >> reports\cron.log 2>&1"
```

(Or use the GUI: Trigger = Daily, repeat every 6 hours; Action = start
`python` with arguments `healthcheck.py --with-tests`, "Start in" = project
folder. Set EBAY_* variables at the *system* level so scheduled runs see them.)

---

## Stage 2: agent debugging with Claude Code (optional)

Claude Code can run non-interactively and be pointed at the health report and
logs. The included `debug_cycle.sh` shows the pattern: run the health check;
only if it fails, invoke Claude Code in headless/print mode with a focused
prompt and access limited to this project directory.

Cautions before you enable it:

* Scope it: run it inside the project directory only, and keep its allowed
  tools minimal (read files, edit files, run the test suite). Review what
  tools you grant — an unattended agent with broad shell access is a bigger
  failure mode than a stalled scraper.
* Let it fix parser/code issues and write a summary to `reports/`, but keep
  actions like changing config credentials, enabling disabled scrapers, or
  installing packages for a human.
* Unattended runs consume API/subscription usage every failure cycle; the
  health-check gate keeps that to genuinely broken states.
* Verify current CLI flags and setup in the official docs before relying on
  them, as they evolve: https://docs.claude.com/en/docs/claude-code/overview

A cron line using the gate:

```cron
0 */6 * * * cd /path/to/metal_scout && ./debug_cycle.sh >> reports/cron.log 2>&1
```

## What "fixed itself" looks like

Each run leaves `reports/healthcheck_latest.txt` (human) and
`healthcheck_latest.json` (machine). Timestamped copies accumulate so you can
see when something broke. If you add the agent stage, have it append its
findings to `reports/agent_notes.md` so there's a paper trail of what it
changed and why.
