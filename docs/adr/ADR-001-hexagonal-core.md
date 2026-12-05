# ADR-001: Hexagonal core (ports and adapters)

| | |
|---|---|
| Status | Accepted |
| Date | 2026-12-04 |
| Drafted by | Nabin (T1-N1) |
| Requirements | Statement Section 19 (mandatory style and ports), R1 configurability, R7/R9 live adapters |

## Context

- Section 19 makes Ports and Adapters the mandatory style. The domain core "imports no framework, database driver, HTTP client, LLM SDK, telemetry client, Git or Kubernetes library".
- During judging, one port must be switched to a second adapter **by configuration only**, and the same incident run again.
- The same logic has to run on fixture files (default, no network) and on a live Prometheus, Loki and Tempo stack.
- Judges regenerate fixtures with a new seed and change the objective. The rules must work from content and configuration, so they need fast tests that run without any infrastructure.
- Four people build in parallel for 20 hours. Clear module boundaries limit merge conflicts.

## Decision

1. **`backend/core/` is pure Python.** It imports only the standard library and other `core` modules. Standard-library modules that do I/O are also banned in core: `sqlite3`, `urllib`, `http`, `socket`, `ssl`, `subprocess` and the mail and FTP clients.
2. **The core owns the ports**, defined as `typing.Protocol` classes in `core/ports.py`:
   - driven: `MetricsQuery`, `LogQuery`, `TraceQuery`, `ChangeEventSource`, `Remediation`, `Reasoning`, `Notification`, `AuditStore`, `Clock`;
   - driving: `IncidentCommand`, used by the REST API and therefore by the UI.
   - One `TelemetrySource` port loads the observed window the pipeline analyses (from the fixtures). Since 5 Dec the three query ports and ChangeEventSource also have live adapters that answer evidence queries (`/api/telemetry`); they do not yet feed the pipeline.
3. **Adapters live in `backend/adapters/`**, at least two per telemetry port:

   | Port | Adapters |
   |---|---|
   | MetricsQuery / LogQuery / TraceQuery | fixtures, prometheus / loki / tempo |
   | ChangeEventSource | fixtures (git, gitops, k8s_audit, feature_flag), git |
   | Remediation | simulated_cluster, git_pr |
   | Reasoning | llm, rules, fault (with a circuit breaker around llm) |
   | AuditStore | sqlite |
   | Notification | console, in_app |
   | Clock | scenario (fixture decision time), system |

4. **Wiring happens only in `backend/app/`.** A small DI container reads `config/adapters.yaml` (and `reasoning.adapter` in `config/agent.yaml`) and builds the object graph. `PUT /config/adapters` rebuilds it, which is the live swap.
5. **Anti-corruption layer at the boundary.** Adapters translate vendor names and formats into core types (`http.status_code` → `http.response.status_code`, Envoy cluster strings → service names). Raw model text enters the core only as a string, and core guardrails parse it.
6. **Configuration is parsed outside the core.** YAML is loaded in `app/` and passed to the core as plain dicts or dataclasses, because PyYAML is not allowed in core.

## Consequences

**Good**
- Swapping a port is a config change, so the Section 19 live-swap demo needs no code change.
- The core is unit-tested in milliseconds with fake adapters and a fixed clock, so tests run on a new seed with no Docker.
- The boundary also follows the team plan: Shimul's first Claude Code session owns `core/`, the second owns `adapters/`, and nobody else edits them.
- The model, the database and the telemetry backend can each be replaced without touching the safety chain or the SLO arithmetic.

**Costs**
- Some types are mapped twice: API schemas in `app/`, dataclasses in `core/model.py`.
- Every new external capability needs a port, an adapter and a fake.
- The I/O ban includes standard-library modules, so even "just call `subprocess` for git" has to go through the Remediation port.

## Alternatives considered

| Option | Why not |
|---|---|
| Layered FastAPI app (routes → services → database) | Services would import the framework and the driver. There would be no live swap, and Section 19 would be failed outright. |
| One service per pipeline stage | Eight deployables and a message bus are too much to run on a laptop for a 20-hour build. Pipes and Filters inside one core gives the same stage boundaries. |
| Plugin discovery through entry points | It does more than we need. A config file naming the adapter per port is easier to explain and to demo. |

## How we check it

- `backend/tests/test_architecture.py` (**exists**) parses every file under `backend/core/` with `ast`. It fails on any import outside the standard library and `core`, including the banned I/O modules and our own `adapters`, `app` and `worker`. A second test proves the checker catches `fastapi`, `sqlite3`, `yaml`, `adapters.store` and `urllib.request`.
- Before freeze, add `import fastapi` in core on a scratch branch and record the failing run in `docs/EVIDENCE.md` (MASTER_PLAN §8.3).
- Live adapter tests against a fake HTTP transport and a throwaway Git repository (`tests/unit/test_live_adapters.py`, `test_git_changes.py`, `test_git_pr.py`). Fixture-against-live contract tests per port are still planned (T4-S4).
- Live swap: change `metrics_query: fixtures` to `prometheus` in `config/adapters.yaml` and call `GET /api/telemetry`. Re-running an incident on live data is not built (T4-S1).
