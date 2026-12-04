---
name: new-seed-check
description: Rehearse the judges' check. Regenerate every fixture with another seed, rename IDs, SHAs and scenario letters, then rerun the unchanged acceptance suite. Proves nothing is hard-coded.
---
# New seed + renamed IDs

```bash
cd "$(git rev-parse --show-toplevel)/backend" && tools/judge_check.sh 7      # regenerate, rename, run acceptance
cd "$(git rev-parse --show-toplevel)" && scripts/new_seed_check.sh 42         # regenerate only, any seed
```
**Expected:** only `test_fixture_contract::test_ground_truth_present` fails. It pins the original SHA, which the rename changes on purpose. Every product check passes.

## Guardrails
- Output goes to a temp folder. **Never** write over `fixtures/`, the committed set.
- If a product check fails only under the new seed, something is hard-coded. Find it and remove it. Never special-case the seed.
