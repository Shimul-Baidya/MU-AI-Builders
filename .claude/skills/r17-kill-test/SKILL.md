---
name: r17-kill-test
description: Prove R17 by killing one API instance behind nginx and checking that requests keep succeeding and a replayed action is applied once. Use for the R17 demo or evidence.
---

# R17 kill test

1. The stack must be running (see the stack-smoke skill).
2. Run `bash scripts/kill_one_api.sh --instance 1 --restore` (use `--instance 2` for the other side).
3. Expected: the killed port refuses, every probe through `:8080` succeeds, and both instances answer after restore.
4. For the replay check set `INCIDENT_ID`, `PLAN_ID` and `ACTION_ID` to an action that is approved or allowed to run.
   Take these from the running platform; never reuse IDs from a document. Expected: executed=1, replayed=1.
5. Copy the printed summary into `docs/EVIDENCE.md` with its time and commit, labelled as measured.

## Rules
- Record what happened, including failures. A run that was not done is written as "not tested".
- Remediation is simulated; say so wherever the result is quoted.
