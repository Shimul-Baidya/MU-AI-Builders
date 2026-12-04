---
name: r7-telemetry-faults
description: Inject the R7 telemetry pipeline faults (split tail sampler, Collector outage) into the organisers' telemetry stack and record what is observed. Use for R7 or collection-failure evidence.
---

# R7 telemetry faults

1. Read `docs/team/STACK_RUNBOOK.md` and `stack/README.md` first.
2. Base stack: `docker compose -f stack/docker-compose.yml up -d`.
3. Split sampler: `docker compose -f stack/docker-compose.yml -f stack/faults/docker-compose.faults.yml up -d`,
   then `python3 tools/replay_otlp.py I --split --shift-to-now`.
4. Collector outage: `bash stack/faults/collector_outage.sh 90`.
5. Record observations (trace counts, missing spans, refused sends) in `docs/EVIDENCE.md` with times.

## Rules
- Keep two claims apart: what the telemetry stack showed, and what the platform did about it. The platform reads
  fixtures unless `config/adapters.yaml` selects a live adapter; if it does, say which one.
