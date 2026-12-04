# CHA-BAGAN OPS AI · Project status

_As of **4 Dec 21:15 BST**, at the CP2 code freeze (21:30). Checkpoint 2 is at **00:00 BST, 5 Dec**. `main` = `e90d9c0` (PRs #55 frontend and #56 backend merged)._

## Bottom line

- **The core chain runs end to end on the real backend, from the UI:** detect → attribute → plan → safety chain → approve → execute → idempotent replay → verify → close, with an append-only audit history that survives a restart.
- **AI runs live:** Gemini through an OpenAI-compatible adapter, with an output guardrail and a circuit breaker that falls back to rules. The UI shows which source wrote each note (`LLM · gemini-3.5-flash-lite` or `RULES FALLBACK · <reason>`).
- **Not done yet:**
  - the bounded agent loop (trajectory, take over, plan edit);
  - Part II scenarios I–Q;
  - the 72 h SLO Lab;
  - the Learn page;
  - running two APIs behind nginx.

## CP2 demo readiness

| Demo step | State |
|---|---|
| A: SEV-1 → attribution 200→20 `a41f9c2` → evidence drawer → approve → execute → replay "no effect" → verify → close | ✅ live |
| F: refused, recent human change (tanvir, 22 min, f3e8d21) + EMERGENCY guard | ✅ live |
| G: roll_back REFUSED by SelfHealOwnershipGuard → resume → open_revert_pr → Git saga | ✅ live |
| H: escalated, no loop, "No · escalated to a human" | ✅ live |
| AI narrative + "still unknown" from Gemini; labelled rules fallback on 429/timeout | ✅ live (flash-lite about 7 s) |
| Restart the backend → incidents and budget still there | ✅ (EV-07) |
| Autonomy held at L2 → executed at L3 | 🟠 UI simulated only; backend bug #51 |
| Trajectory replay, take over, plan edit | 🟠 UI built, simulated only; backend T3-S1/S2 |

## Status by owner

| Owner | Done | Open |
|---|---|---|
| **Shimul** (backend) | T0-1; T1-S1/S2/S3; T2-S1 safety chain and pipeline; **T2-S2** commands, idempotency, verification, closure; **T2-S3** simulated cluster, Git saga, chain endpoints; **T2-S4** Gemini adapter, output guardrail, breaker | T0-2 API.md; T3-S1/S2 agent loop and agent endpoints; T3-S3…S5; T4-S1…S4; bugs #46–#51, #54 |
| **Ziad** (frontend, presenting) | T0-3; **T0-6** (Gemini live, Ollama dropped); T1-Z1; T1-Z2; **T2-Z1** full chain UI; **T2-Z2** role gating + real error toasts; Changes, Platform, Services pages; AI adapter badge + Ask AI again | T3-Z1 live wiring (UI built); T3-Z2 SLO Lab (needs `/slo/advanced`); T4-Z1 Learn (needs `/calibration`); T4-Z2 final script; frontend halves of #46, #50 |
| **Sher** (QA) | T0-5; T1-SH1; T2-SH1 (UI test log A–H, EVIDENCE.md); README from a fresh clone | T3-SH1 Part II tests (in progress); T4-SH1 |
| **Nabin** (DevOps) | T0-4; T1-N1 (C4, ADR-001…005) | T2-N1 two APIs + nginx (written on `dev-ops`, not run); T3-N1 telemetry stack |

## AI integration

- **Models:**
  - `gemini-3.5-flash-lite` is used for the live demo: about 7 s per call.
  - `gemini-3.5-flash` timed out at 30 s on the free tier during testing.
- **Keys:** each teammate uses their own key in their own git-ignored `.env`. The free-tier limit is per Google Cloud project.
- **Observed limitation:** HTTP 429 on a shared key, and one flash timeout. In both cases the breaker counted the failure, the note was labelled `RULES FALLBACK · provider failed: …`, and the rules analysis stayed.
- **Ollama:** dropped. It is not feasible on team hardware (macOS 13).
- **GPT4All:** proposed and under evaluation only.
- **Decision document:** PR #52.

## Open bugs

| # | Bug | Owner |
|---|---|---|
| 46 | Report canary health (B) and shed rate (C), errata #9 | Shimul (field) + Ziad (show it) |
| 47 | D corrected: severity reason contradicts the ladder | Shimul |
| 48 | `PUT /config/slo` can fail on Windows | Shimul |
| 49 | Replaying I–Q creates a blank incident | Shimul |
| 50 | Owner shows "unknown" for B and E | Shimul (field) + Ziad |
| 51 | Autonomy L2 runs an L2 action without approval | Shimul |
| 54 | The Git revert PR executes without a recorded human approval | Shimul |

Fixed since CP1: #45 and #53 (frontend).

## How to run

- Backend: `cd backend && .venv/bin/uvicorn app.main:app --port 8001`
- Put `LLM_ENDPOINT`, `LLM_MODEL=gemini-3.5-flash-lite` and `LLM_API_KEY` in the root `.env`.
- UI: `cd frontend && npm run dev` → http://localhost:5173. The sidebar must say **Operational**.
- The **Simulated backend** switch (sidebar) is only for features the backend doesn't have yet. It is labelled whenever it is on.
