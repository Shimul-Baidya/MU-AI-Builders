# Final presentation · 3 minutes + 2 minutes Q&A (T4-Z2)

Presenter: **Ziad** drives the UI. Shimul answers architecture and AI questions, Sher answers tests and evidence, Nabin answers deployment and R17.
Rubric reminder: the final presentation is worth 15 marks. Development is scored separately (85 marks), so the demo has to *show* the working product, not describe it.

## Before you start (5 minutes before)

1. Backend: `cd backend && .venv/bin/uvicorn app.main:app --port 8001` (or the nginx stack on :8080). The root `.env` holds `LLM_ENDPOINT`, `LLM_MODEL`, `LLM_API_KEY` (your own key, never the shared one).
2. UI: `cd frontend && npm run dev` → http://localhost:5173. The sidebar must say **Operational** and **Real API** (not "Simulated backend").
3. Scenario Lab: inject **A, B, F, G, H** (part1) once. Open A, F, G in separate tabs.
4. Top bar: role **SRE on-call**, autonomy **L1**, kill switch off. Judge hints **off** (Shift H turns them on if a judge asks "where is R…").
5. Open the GitHub repo and the project board in a second window.
6. Backup: the screen recording on the laptop and the phone hotspot.

## The script (3:00)

| Time | Say | Do |
|---|---|---|
| **0:00–0:20** Hook | "02:05. payments-api fails 14.2% of payments. Its pods are green. The on-call engineer restarted the wrong service for 22 minutes. Our platform answers three questions in the first minute." | **Overview**: incident A at the top, SEV-1. |
| **0:20–0:50** D1: is it burning? | "We count only what real users feel: the waterfall removes canary, rate-limited and retried requests, and shows the indicator without each rule. Both windows burn at 142×, so tier 1 pages. Scenario B looks like 14% too, but users see 0.7%, so it doesn't page. We still report that the canary is 100% failing." | Open **A** → D1 waterfall + ladder. Switch to **B** tab → "Reported alongside the indicator" line. |
| **0:50–1:25** D2: what is broken? | "Not payments-api. The cause is DestinationRule/ledger-service, maxConnections 200 → 20, commit a41f9c2, with evidence. Every chip opens the query and the raw record. Gemini reads the commit intent and writes the narrative and what is still unknown; code checks every answer, and the badge says which model wrote it." | **D2** card → click one evidence chip → close → point at the Sardar note and the **LLM** badge. |
| **1:25–2:10** D3: is it safe? | "The revert is held: a human changed it 4 minutes ago. An SRE approves these exact arguments; the hash binds the approval. Execute returns 202, and executing twice changes nothing. F is blocked by an emergency change. G is refused because Argo CD would undo a live fix, so we fix it through Git." | **D3** → Approve → Execute → Re-submit (toast: replayed, no effect). F tab: red RECENT_HUMAN_CHANGE toast. G tab: Resume → Execute → saga fills in. |
| **2:10–2:40** The agent is bounded | "The agent works inside limits enforced by code. Here every action at every autonomy level: held at L1, needs approval at L2, runs itself at L3 only if every guard passes. Kill switch: everything drops to L0. Every step is recorded and replayable." | **Agent Activity** (g a): the autonomy-per-action table → press **Stop every agent (L0)** → red banner → release. Pick A in Runs → **Replay** the trajectory. If the backend has scenarios Q/R live: show the injection flagged and the rejected outputs. |
| **2:40–3:00** Close the loop | "Verify checks the cause is removed and the symptom resolved, then a human closes it: 1.64% of the budget used. The review writes itself from the audit history. The Sardar runs the work; the Owner makes the big decisions." | A: **Run verification** → **Close incident** → **Learn** (g e): PIR for A → Export .md. |

Stop at 3:00 even if a beat was skipped. Do not apologise for skipped beats.

## Q&A drill (2 minutes; answer in one sentence, then show)

| Question | Answer | Show |
|---|---|---|
| Is anything hard-coded to the fixtures? | No: logic reads labels, flags, authors and timestamps; acceptance passes on a second seed. | Scenario Lab → rephrase a commit with `EMERGENCY-` → the decision changes. |
| What does the AI decide? | Only the cause from the rule-built list, the commit intent and the narrative; code decides severity, guards, approvals, execution and closing. | Sardar note → "Show reasoning". |
| What if Gemini is down? | One failure falls back to the rules, labelled; three in a row open the breaker for 60 s; the analysis never stops. | Platform → reasoning + breaker; the top bar badge. |
| Can the model approve or close? | No tool exists for that; approvals need a named human, bound to the args hash. | Agent Activity → budgets; Platform → tool allowlist. |
| 72 h SLO (R8)? | Gap = no data, never good; resets handled; M-1007 fails inside a healthy aggregate; payout held by the low-traffic guard; export to Prometheus rules or OpenSLO. | **SLO Lab** (g s): fixture N, then the variant latency-queueing. |
| Calibration / learning (R14)? | Precision, correct abstention and evidence-path validity from stored decisions; corrections kept with a scope key; PIR export. | **Learn**. |
| Two instances (R17)? | Two APIs behind nginx; we killed one mid-incident, the other served 20/20 and a replayed action applied once. | Nabin: EVIDENCE + `scripts/kill_one_api.sh`. |
| Where is requirement X? | Turn on judge hints. | Shift H: every screen names the requirement it proves. |

## If something breaks live

- **"API unreachable" banner:** the backend on :8001 is down. Restart it; the data survives (append-only store).
- **LLM badge says RULES FALLBACK:** say it out loud, it is the designed behaviour (show Platform → breaker).
- **A step fails on the real API:** switch on **Simulated backend** in the sidebar, say "this is our in-browser simulator of the same contract", finish the beat, switch it off.
