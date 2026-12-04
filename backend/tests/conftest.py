"""Tests never call a real model: a blank key makes the LLM adapter 'not configured' (rules, labelled).

app/ai.py's .env reader never overrides a variable that is already set, so this wins over a
developer's local .env. Tests of the LLM path inject a fake client instead.
"""

import os

os.environ["LLM_API_KEY"] = ""
