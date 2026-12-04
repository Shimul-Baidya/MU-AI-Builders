# AI agent: architecture decision and model selection (for Shimul)

**From:** Ziad (team decision, 4 Dec, 20:45 BST)
**To:** Shimul. You own the AI agent work (T2-S4 LLM adapter, T3-S1/S2 agent loop and crew).
**How to use this:** paste everything below the line into your Claude Code as one message.

---

## Message for Claude Code

We have made a team decision about the AI agent and the model. Apply it in two passes:
1. **Documentation and config pass first.** Make every document in the repo say the same thing (instructions at the end).
2. **Then the implementation** (T2-S4 before checkpoint 2 at 22:00, then T3-S1/S2 tonight).

Read first: `CLAUDE.md`, `docs/PROBLEM_STATEMENT.md` (R15, R16, Section 7, "The disqualifying clarification", "Paid APIs and outages", "Submission procedure"), `docs/MASTER_PLAN.md` §4.1, §5.3 step 9, §5.11, `backend/core/ports.py` (the existing Reasoning port) and the existing rules reasoning adapter.

Before starting, run `git branch -a` and check whether `llm-adapter` or `agent-crew` branches already exist (Ziad may have started one). If they do, build on them instead of duplicating work.

### Decision 1: Architecture, "one bounded agent, four roles, run by code"

- **The Sardar (orchestrator) is code, not AI.** It lives in `backend/core/agent/` and uses the standard library only. It runs the loop Observe → Plan → Act (one typed tool) → Reflect, and it enforces:
  - budgets from `config/agent.yaml`: 12 steps, 30 tool calls, 60k tokens, 300 s, max 2 identical plans;
  - the kill switch and take-over, checked before every step;
  - autonomy L0–L3;
  - the existing safety chain, which it calls as-is and never edits;
  - trajectory recording.
- **It calls four AI roles through the Reasoning port.** Each role has its own JSON schema and prompt:

| Role | Model | Input → output | Statement §7 job |
|---|---|---|---|
| **Triage** | `gemini-3.5-flash-lite` | raw proxy-log text → `failure_mode` enum (UO/UH/UT/URX/UC/RL/genuine_upstream/unknown), `log_ids[]`, `suspected_injection` | reading unstructured proxy logs |
| **Investigator** | `gemini-3.5-flash` | rule-built candidate list + evidence bundle → `chosen_candidate_id`, `intent` (mistake / deliberate_mitigation / ambiguous), `intent_quote`, `evidence_ids[]` | reading diffs and commit intent; look-alike service names |
| **Critic** | `gemini-3.5-flash-lite` | the Investigator's claim + evidence → `agrees`, `contradictions[]` (each must cite real evidence IDs), `missing_evidence[]` | the statement's "verifier acting as critic" |
| **Scribe** | `gemini-3.5-flash` | final decision → operator `narrative` + `unknowns[]` (later also the PIR) | narrative with calibrated uncertainty |

- **One adaptive step** keeps it genuinely agentic. If the Critic returns `missing_evidence`, the model may choose **at most 2 extra read-only tool calls** (`query_logs`, `get_trace`, `query_metrics`, `list_changes`). Then the Investigator and Critic run once more. This is bounded by the budgets.
- **The rules adapter implements all four role schemas deterministically.** It is the offline fallback and is used in all tests.
- **The fault adapter** replays `fixtures/agentic/llm-faults.json` for scenario R.

### Decision 2: Model selection and the fallback chain

| Order | Reasoning source | When used |
|---|---|---|
| 1 | `gemini-3.5-flash` (Gemini free tier, OpenAI-compatible endpoint) | Default for Investigator and Scribe |
| 2 | `gemini-3.5-flash-lite` (same key) | Default for Triage and Critic; also the retry model when flash times out or returns 429 |
| 3 | **Rules adapter** (deterministic, no network) | Circuit breaker open (3 consecutive failures/timeouts → open for 60 s), output rejected by guardrails, or no key. The UI shows `attribution.ai.adapter = "rules-fallback"` |
| — | Fault adapter | Only when `reasoning: fault` is selected (scenario R demo) |

- **Endpoint:** `https://generativelanguage.googleapis.com/v1beta/openai/`, JSON mode (`response_format: json_object`), timeout 8 s.
- **Measured latency:** flash about 5.5 s, flash-lite about 0.8 s.
- **Ollama is dropped.** It doesn't run on macOS 13. Mark it "not feasible on team hardware" wherever it appears.
- **GPT4All is not in the default config.** Sher may run one time-boxed evaluation (≤45 min) after checkpoint 2. It would be used only for the Scribe role, and only if it passes: JSON valid in ≥8 of 10 runs, about 20 s or less per call, correct cause in A. Until measured, label it "proposed / under evaluation".
- **No other providers** (Groq, OpenRouter, etc.) unless the team decides later.

### Decision 3: Hard rules for the agent (from the statement; non-negotiable)

1. The model may choose **only** from rule-built candidate IDs and cite **only** evidence IDs that exist in the store. Anything else is rejected by the output guardrail.
2. No probabilities or confidence percentages in model output (strip and flag them).
3. The model can never change autonomy, approve, or close. There is **no tool** for closing an incident or changing autonomy.
4. **Disagreement rule:**
   - The Investigator's choice ≠ the rules' choice → `NEEDS_REVIEW`, with both readings shown.
   - The Critic sets `agrees=false` **and** cites at least one concrete contradiction with real evidence IDs → `NEEDS_REVIEW`.
   - Otherwise the Critic's points are shown as notes; they don't block.
5. **Five guardrails**, all in code outside the model (statement R16):
   - **Input:** wrap untrusted text in `<untrusted source="…">`, run a regex injection detector, emit an `injection_flagged` event.
   - **Tool:** allowlist plus argument schema; write tools need `dry_run` and an `idempotency_key`.
   - **Output:** JSON schema, evidence IDs exist, no probabilities.
   - **Policy:** the existing safety chain.
   - **Budget:** limits plus loop detection, then escalate.
6. **Prompts use invented example IDs and service names only.** Never put real fixture IDs (e.g. `a41f9c2`, `REQ-…`, `LOG-A1`) in prompts; that looks like hard-coding and breaks on a regenerated seed.
7. **At most 4 LLM calls per incident, plus at most 2 in the adaptive step.** Cache results per incident. **Never call the real LLM in tests or calibration**: use mocks, the rules adapter, or recorded outputs.
8. **Record every model call** as an `agent_step` event: role, model, adapter, input digest, raw-output digest, parsed result, guardrail decisions, tokens, `duration_ms`. A demo then still shows real recorded AI output if a live call fails during judging.
9. **Secrets:** `LLM_API_KEY` lives only in the backend `.env` (git-ignored). Never in any `VITE_` variable (those ship to the browser). Check history with `git log -p | grep -n "AIza"`, and if it was ever committed, tell the team immediately so the key can be rotated.
10. **Freeze:** model names, prompts and `config/agent.yaml` are implementation. They are locked by 07:50 and never changed after 08:00 (statement: changing prompts or models after freeze is prohibited).
11. **The fallback is not the demo.** The statement says a deterministic fallback does not replace demonstrating the AI component, so Gemini must work live at the final review.

### Config to add or align

`config/agent.yaml` (keep any existing keys, and add or align these):
```yaml
reasoning:
  adapter: llm            # llm | rules | fault
  endpoint_env: LLM_ENDPOINT
  key_env: LLM_API_KEY
  timeout_s: 8
  roles:
    triage:       { model: gemini-3.5-flash-lite }
    investigator: { model: gemini-3.5-flash }
    critic:       { model: gemini-3.5-flash-lite }
    scribe:       { model: gemini-3.5-flash }
  retry_model: gemini-3.5-flash-lite
  max_llm_calls_per_incident: 4
  max_adaptive_extra_tool_calls: 2
  cache_per_incident: true
breaker:
  failure_threshold: 3
  open_seconds: 60
```
`.env.example` (placeholders only):
```
LLM_ENDPOINT=https://generativelanguage.googleapis.com/v1beta/openai/
LLM_API_KEY=<your-gemini-api-key>
```

### Implementation order
1. **Before 22:00 (T2-S4):**
   - `adapters/reasoning/llm.py` (OpenAI-compatible httpx client, retry on flash-lite);
   - `adapters/reasoning/breaker.py`;
   - `adapters/reasoning/prompts.py`;
   - `core/agent/output_guard.py` (stdlib);
   - the **Investigator + Scribe** roles wired into attribution, with fallback to rules;
   - tests with mocked HTTP.

   Demo target: scenario A shows a real Gemini narrative; removing the key shows the "rules-fallback" label.
2. **Tonight (T3-S1/S2):**
   - `core/agent/loop.py` (the Sardar), Triage + Critic, the adaptive step;
   - guardrails, `adapters/reasoning/fault.py`;
   - endpoints: `/agent/run`, `/agent/takeover`, `/kill-switch`, `/autonomy`, `/trajectory`.

   Check `frontend/src/api` for the trajectory shape the UI already expects, and add `role`, `model` and `adapter` to each step.

   Tests: kill switch stops within one step; R rejected by output/tool/policy/budget respectively; Q flagged in both commit and log with attribution still 200→20; critic disagreement → NEEDS_REVIEW; LLM call cap respected.

---

### Documentation and config pass (do this FIRST, then commit as one change)

Goal: **every file in the repo describes the same decision.** No contradictions, nothing claimed as done that isn't done.

1. **Search** the whole repo (excluding `node_modules`, `.venv` and `fixtures`) for: `ollama`, `Ollama`, `qwen`, `llama3`, `gpt4all`, `GPT4All`, `groq`, `Groq`, `openrouter`, `OpenRouter`, `LLM_`, `gemini`, `Gemini`, `reasoning adapter`, `T2-S4`, `T3-S1`, `T3-S2`. List every hit.
2. **Update these files** to match Decisions 1–3:
   - `docs/MASTER_PLAN.md`:
     - §4.1 LLM line (Gemini flash/flash-lite, rules fallback, Ollama dropped);
     - §5.11 (four roles, adaptive step, disagreement rule, call cap, recording);
     - §6 owners for T2-S4 and T3-S1/S2 = Shimul;
     - §12 risks (Wi-Fi/LLM → flash-lite → rules; no Ollama).
   - `docs/adr/ADR-006-ai-agent-and-model-selection.md`, **new**. Context, decision, alternatives considered, consequences:
     - alternatives: multi-agent frameworks rejected (core purity, bounding, time); Ollama infeasible on macOS 13; GPT4All under evaluation; LLM-driven tool selection for every step rejected (latency and quota);
     - link ADR-003 (guardrails outside the model).
   - `docs/c4.md`: the external LLM box = "Google Gemini API (flash, flash-lite) via OpenAI-compatible endpoint"; rules adapter shown as the internal fallback.
   - `config/agent.yaml` and `.env.example`, as above.
   - `README.md`, "AI approach" section. It must state:
     - the model names;
     - the inputs and outputs of each role;
     - **where rules decide and where the model decides**;
     - the fallback chain;
     - the external dependency (Gemini API free tier; all data is synthetic);
     - **one observed limitation** (fill it in only from a real observation; until then leave the placeholder `[to be filled from measured run]`).
   - `docs/EVIDENCE.md`. Add or adjust entries with honest labels:
     - Gemini latency = measured (5.5 s / 0.8 s);
     - Ollama = "not feasible on team hardware (macOS 13)";
     - GPT4All = "proposed / under evaluation";
     - LLM adapter and agent loop = "planned" until code and tests exist, then "implemented".
   - `STATUS.md` and `frontend/PROGRESS.md` (if present): owner and state of T2-S4 and T3-S1/S2.
   - `CLAUDE.md`: add one line under the non-negotiable rules: *"Prompts use invented example IDs only; never fixture IDs. Model names and prompts are frozen with the code."*
3. **Do NOT edit:**
   - `docs/PROBLEM_STATEMENT.md` (the source of truth);
   - `fixtures/`, `tools/`, `stack/`;
   - anything under `frontend/` except `PROGRESS.md`. If the UI needs a change (e.g. showing `role`/`model` in trajectory steps), open a GitHub Issue for Ziad instead.
4. **Don't invent.** Mark nothing as implemented, tested or measured unless the code or a recorded run proves it. If a document disagrees with this decision and you're not sure which is right, list it in the report; don't guess.
5. **Commit:** `docs: AI agent architecture and model selection (ADR-006), align all docs` on your branch, then open a PR so the team sees the diff.
6. **Report back** with:
   - every file changed, one line each;
   - every remaining mention of Ollama, GPT4All or other providers, and why it's correct to keep it;
   - any contradiction you found and didn't resolve.
