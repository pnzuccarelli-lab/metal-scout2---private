#!/usr/bin/env bash
# Metal Scout 6-hourly debug cycle:
#   1) run the deterministic health check
#   2) only if it FAILS, hand the report to Claude Code for investigation
#
# Requires: Claude Code installed and authenticated on this machine
#   (see https://docs.claude.com/en/docs/claude-code/overview — verify the
#   current install command and CLI flags there; they evolve.)
set -u
cd "$(dirname "$0")"

python3 healthcheck.py --with-tests
STATUS=$?

if [ "$STATUS" -eq 0 ]; then
  echo "[debug_cycle] healthy — no agent run needed."
  exit 0
fi

echo "[debug_cycle] health check failed — invoking agent…"

# Headless ("print") mode: -p runs a single non-interactive turn.
# Keep permissions tight: this prompt asks for diagnosis + safe fixes only.
# Review your Claude Code permission settings so unattended runs cannot take
# actions you haven't sanctioned (no package installs, no config/credential
# changes, no enabling disabled scrapers).
claude -p "You are debugging the Metal Scout auction scanner in this directory.
Read reports/healthcheck_latest.txt and the tail of metal_scout.log.
Diagnose the failures. You may fix bugs in metal_scout/ source files and run
'python3 -m unittest discover -s tests' to verify. Do NOT modify config.yaml,
credentials, or enable any disabled scraper — if the fix requires those,
describe it instead. Append a dated summary of findings and any changes to
reports/agent_notes.md." || echo "[debug_cycle] agent invocation failed — is Claude Code installed and authenticated?"
