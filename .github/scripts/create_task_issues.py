#!/usr/bin/env python3
"""T0-4: one GitHub Issue per task in docs/MASTER_PLAN.md §6 (the team's task board).

Same pattern as Ziad's issues #1-#10: title = task ID + short name, label = owner's name (lowercase).
Ziad's tasks are skipped (they already exist), and so is any task whose ID already starts
an issue title, so running this twice creates nothing new. Tasks ticked [x] in the plan
are created and then closed with a comment.

DRY RUN BY DEFAULT: prints what it would do and changes nothing on GitHub.

    brew install gh && gh auth login                       # once
    python3 .github/scripts/create_task_issues.py          # dry run
    python3 .github/scripts/create_task_issues.py --apply  # create the issues
    python3 .github/scripts/create_task_issues.py --apply --project "CHA-BAGAN OPS AI board"
        # also adds each new issue to that GitHub Project (needs: gh auth refresh -s project)
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs" / "MASTER_PLAN.md"

TEAM = ["Ziad", "Shimul", "Sher", "Nabin"]
SKIP_OWNERS = {"Ziad"}  # Ziad's ten tasks already exist as #1-#10
LABEL_COLOURS = {"ziad": "2E7D4F", "shimul": "1F6FEB", "sher": "8250DF", "nabin": "BF8700"}

# Short names for titles. The issue body carries the full task text from the plan.
NAMES = {
    "T0-1": "Repo scaffold, organiser assets and config",
    "T0-2": "docs/API.md from the frozen API contract",
    "T0-3": "Frontend scaffold and app shell",
    "T0-4": "Task board (issues) and Docker images",
    "T0-5": "Fixture checks and scenario cheat sheet",
    "T0-6": "Gemini key and Ollama backup",
    "T1-S1": "Core model, ports and SLO arithmetic (R1)",
    "T1-S2": "Fixture adapters, SQLite store, clock and first API endpoints",
    "T1-S3": "Classify, rules attribution, events and lifecycle",
    "T1-Z1": "Command Center, Observe card and SLO Config",
    "T1-Z2": "Scenario Lab",
    "T1-N1": "C4 diagrams and ADR-001 to ADR-005 drafts",
    "T1-SH1": "Part I acceptance tests and new-seed check",
    "T1-ALL": "Checkpoint 1 rehearsal (15:20)",
    "T2-S1": "Blast radius, severity, ladder, safety chain and pipeline",
    "T2-S2": "Commands, idempotency, outbox, verification and closure",
    "T2-S3": "Simulated cluster and GitOps controller, worker, chain endpoints",
    "T2-S4": "Reasoning adapters (LLM, rules, breaker) and output guardrail",
    "T2-Z1": "Incident Commander full chain",
    "T2-Z2": "Role gating and error toasts",
    "T2-SH1": "Manual test log A-H and EVIDENCE.md start",
    "T2-N1": "Two API instances, worker and nginx (R17) + kill script",
    "T2-ALL": "Checkpoint 2 rehearsal (21:15)",
    "T3-S1": "Bounded agent loop and guardrails (R15, R16)",
    "T3-S2": "Fault adapter, rules next_step and agent endpoints",
    "T3-S3": "Remediation Saga through Git (R11) and GitOps variants",
    "T3-S4": "Verify R12, multi-source attribution R10 (I, J, K, L, M)",
    "T3-S5": "72 h counter evaluator and SLO export (R8)",
    "T3-Z1": "Trajectory viewer, autonomy, kill switch, takeover, Saga timeline",
    "T3-Z2": "SLO Lab charts",
    "T3-N1": "Telemetry stack up, scenario I replay, stack runbook",
    "T3-SH1": "Part II acceptance tests (Q, R, I-M)",
    "T4-S1": "Live Prometheus, Loki and Tempo adapters and live swap",
    "T4-S2": "Self-telemetry, own SLO, dead-man's switch, 3 alerts (R13)",
    "T4-S3": "Calibration, corrections reuse, PIR and scenarios N, O, P",
    "T4-S4": "Architecture, contract, replay and chaos tests",
    "T4-Z1": "Platform and Learn pages, degraded banners, polish",
    "T4-Z2": "Demo script and rehearsal",
    "T4-N1": "Final ADRs and C4, R7 faults and R17 kill test evidence",
    "T4-SH1": "README, final EVIDENCE.md, new-seed run",
    "T5-ALL": "Freeze: bug fixes, full run, rehearsals, v1.0-freeze tag",
}

PHASES = {
    "T0": "P0 Setup, 12:00-12:45 (4 Dec)",
    "T1": "P1 Foundation, 12:45-15:20 → Checkpoint 1 at 16:00",
    "T2": "P2 Core chain, 16:15-21:15 → Checkpoint 2 at 22:00",
    "T3": "P3 Agentic + Part II core, 22:15-02:30",
    "T4": "P4 Part II rest + quality, 02:30-05:45",
    "T5": "P5 Freeze, 05:45-08:00 (5 Dec), code freeze 08:00",
}

TASK_LINE = re.compile(r"^- \[(?P<done>[ xX])\] \*\*(?P<id>T\d-[A-Z0-9]+)(?P<who>[^*]*)\*\*:?\s*(?P<text>.*)$")
ID_OWNER = {"S": "Shimul", "Z": "Ziad", "SH": "Sher", "N": "Nabin"}


def owners_of(task_id: str, who: str) -> list[str]:
    """Owner names from the bold part ("T0-1 Shimul") or, failing that, the ID letter."""
    suffix = task_id.split("-", 1)[1]
    if suffix == "ALL":
        return list(TEAM)
    named = [name for name in TEAM if re.search(rf"\b{name}\b", who)]
    if named:
        return named
    letters = re.sub(r"\d+$", "", suffix)
    return [ID_OWNER[letters]] if letters in ID_OWNER else []


def read_tasks(plan: Path = PLAN) -> list[dict]:
    tasks = []
    for line in plan.read_text(encoding="utf-8").splitlines():
        m = TASK_LINE.match(line.strip())
        if not m:
            continue
        task_id = m["id"]
        text = m["text"].strip()
        done_when = ""
        dm = re.search(r"\*\*Done:\*\*\s*(.*)$", text)
        if dm:
            done_when = dm.group(1).strip()
            text = text[: dm.start()].strip()
        tasks.append({
            "id": task_id,
            "owners": owners_of(task_id, m["who"]),
            "done": m["done"].lower() == "x",
            "text": text,
            "done_when": done_when,
            "name": NAMES.get(task_id) or re.split(r"[.;:]", re.sub(r"[`*]", "", text))[0][:70],
        })
    return tasks


def body_for(task: dict) -> str:
    phase = PHASES.get(task["id"].split("-")[0], "")
    parts = [
        f"**Owner:** {', '.join(task['owners'])}",
        f"**Phase:** {phase}",
        "",
        "**Task**",
        task["text"],
    ]
    if task["done_when"]:
        parts += ["", "**Done when**", task["done_when"]]
    parts += ["", "Source: `docs/MASTER_PLAN.md` §6. Tick the checkbox there too when this closes."]
    return "\n".join(parts)


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def repo_from_git() -> str:
    url = subprocess.run(["git", "-C", str(ROOT), "remote", "get-url", "origin"],
                         capture_output=True, text=True).stdout.strip()
    m = re.search(r"github\.com[:/](.+?)(?:\.git)?$", url)
    return m.group(1) if m else ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="create the issues (default: dry run)")
    ap.add_argument("--repo", default=repo_from_git(), help="owner/name (default: from git remote origin)")
    ap.add_argument("--project", help="also add each new issue to this GitHub Project (title)")
    ap.add_argument("--plan", type=Path, default=PLAN, help="plan file to read (default: docs/MASTER_PLAN.md)")
    args = ap.parse_args()

    tasks = [t for t in read_tasks(args.plan) if not (set(t["owners"]) <= SKIP_OWNERS)]
    have_gh = shutil.which("gh") is not None

    existing_ids: set[str] = set()
    existing_labels: dict[str, str] = {}
    if have_gh:
        try:
            issues = json.loads(gh("issue", "list", "--repo", args.repo, "--state", "all",
                                   "--limit", "500", "--json", "number,title"))
            for issue in issues:
                m = re.match(r"\s*(T\d-[A-Z0-9]+)\b", issue["title"])
                if m:
                    existing_ids.add(m.group(1))
            labels = json.loads(gh("label", "list", "--repo", args.repo, "--limit", "200", "--json", "name"))
            existing_labels = {lab["name"].lower(): lab["name"] for lab in labels}
        except subprocess.CalledProcessError as e:
            print(f"gh failed: {e.stderr.strip()}", file=sys.stderr)
            return 1
    elif args.apply:
        print("gh (GitHub CLI) not found. Install it: brew install gh && gh auth login", file=sys.stderr)
        return 1
    else:
        print("note: gh not found, so existing issues could not be checked; showing every task.\n")

    todo = [t for t in tasks if t["id"] not in existing_ids]
    print(f"repo {args.repo}: {len(tasks)} tasks (Ziad's skipped), "
          f"{len(tasks) - len(todo)} already have issues, {len(todo)} to create")
    print("mode: " + ("APPLY" if args.apply else "dry run (nothing is changed; pass --apply)") + "\n")

    needed = sorted({o.lower() for t in todo for o in t["owners"]})
    for owner in needed:
        if owner in existing_labels:
            continue
        print(f"label  + {owner}")
        if args.apply:
            gh("label", "create", owner, "--repo", args.repo, "--color", LABEL_COLOURS.get(owner, "EDEDED"),
               "--description", f"Owner: {owner.capitalize()}")
            existing_labels[owner] = owner

    for t in todo:
        title = f"{t['id']} {t['name']}"
        labels = [existing_labels.get(o.lower(), o.lower()) for o in t["owners"]]
        state = "closed (ticked in plan)" if t["done"] else "open"
        print(f"issue  + {title}   [{', '.join(labels)}]   {state}")
        if not args.apply:
            continue
        cmd = ["issue", "create", "--repo", args.repo, "--title", title, "--body", body_for(t)]
        for label in labels:
            cmd += ["--label", label]
        if args.project:
            cmd += ["--project", args.project]
        url = gh(*cmd).strip()
        print(f"         {url}")
        if t["done"]:
            gh("issue", "close", url, "--repo", args.repo,
               "--comment", "Done: ticked in docs/MASTER_PLAN.md §6 before the board was created.")

    if not args.apply:
        print("\nDry run only. Re-run with --apply to create these on GitHub.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
