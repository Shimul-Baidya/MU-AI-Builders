---
name: load-shedding
description: Shed load to break a metastable retry storm once the original cause is removed but the overload persists. Always held for a human.
applies_to:
  actions: [shed_load]
tools: [query_metrics, get_trace, propose_plan, shed_load]
approvers: [sre-oncall, platform-engineer]
verify: [symptom_resolved]
---
# Load shedding for a metastable retry storm

## When
- Verification says **"cause removed, symptom persists"**: the fix landed, but retries keep the upstream overloaded.

## Steps
1. Show that retries amplify the load (retried requests vs first attempts).
2. Propose `shed_load` on the named route with a bounded rate. A human approves it; it is never automatic.
3. Verify that the symptom is resolved over the hold period, then remove the shedding.

## Never
- Repeat the original fix in a loop. The cause is already removed, so doing it again changes nothing.
