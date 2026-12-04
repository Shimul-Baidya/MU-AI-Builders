"""Tests never call a real model, and no agent runs by itself in the background.

A blank key makes the LLM adapter 'not configured' (rules, labelled).

app/ai.py's .env reader never overrides a variable that is already set, so this wins over a
developer's local .env. Tests of the LLM path inject a fake client instead.
"""

import os

os.environ["LLM_API_KEY"] = ""
os.environ.setdefault("AGENT_AUTORUN", "0")  # tests start agent runs explicitly, so event lists stay exact
