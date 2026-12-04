# Architecture decision records

Statement Section 19 asks for five ADRs, including one on how remediation avoids fighting the GitOps controller and one on how guardrails are enforced outside the model. Owner: Nabin (drafted in T1-N1, finalised in T4-N1). The diagrams are in [`docs/c4.md`](../c4.md).

| ADR | Decision | Statement |
|---|---|---|
| [ADR-001](ADR-001-hexagonal-core.md) | The domain core is pure Python behind ports. Adapters are picked by configuration. | Section 19 |
| [ADR-002](ADR-002-remediation-through-git.md) | Remediation goes through Git as a field-level revert PR, so it never fights the GitOps controller. | R4, R5, R11, scenario G, **required ADR** |
| [ADR-003](ADR-003-guardrails-outside-the-model.md) | Guardrails are code outside the model. The model only proposes. | R15, R16, scenarios Q and R, **required ADR** |
| [ADR-004](ADR-004-event-sourcing-outbox-sqlite-wal.md) | Event sourcing and a transactional outbox on one shared SQLite file in WAL mode | R5, R17, Section 9, 14A |
| [ADR-005](ADR-005-part1-vs-corrected-reading.md) | A configurable `reading` (Part I or corrected) and an explicit assumption for the missing long window | R1, Section 17 errata #1 to #6 |
| [ADR-006](ADR-006-agent-crew-skills-autonomy.md) | One agent loop for every reasoner, a role crew on one model, SKILL.md runbooks as least privilege, autonomy as a per-action ceiling | R15, R16, R11, Section 20 |
| [ADR-007](ADR-007-guardrails-for-repo-agents.md) | The agents that build and operate the platform get skills, a code guardrail, one set of gates and CI | Section 20 principle, R17, Section 14 (CI) |

Format: context, decision, consequences, alternatives considered, and how we check it. "Planned" marks a check whose test or demo is not built yet; the task ID says who builds it.
