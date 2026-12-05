---
name: demo-reset
description: Reset the demo laptop to a clean, known state before a judging slot. Clean database, the right model, autonomy L1, kill switch off, then a health check.
---
# Demo reset

## Steps (from the repo root)
1. Stop the backend (Ctrl+C). The demo database is `DATABASE_URL` in `.env` (for example
   `sqlite:///./data/platform.db`, relative to the folder the backend starts in, so `backend/data/platform.db`),
   else `data/ops.db` at the repo root. An agent never reads `.env` (the repo guard hook blocks it): ask the
   operator to check it in their own terminal. Move the database aside rather than delete it (history is
   append-only):
   ```bash
   mv backend/data/platform.db backend/data/platform-$(date +%H%M).db.bak
   ```
2. The model is checked in step 5 from the running backend (`/api/platform/status`), not by reading `.env`.
3. Make sure `config/agent.yaml` has `autonomy.default: L1` and `kill_switch: false`. A demo that ran `POST /autonomy` rewrites this file.
4. Start everything:
   ```bash
   cd backend && .venv/bin/uvicorn app.main:app --port 8001
   cd frontend && npm run dev
   ```
5. Check:
   ```bash
   curl -s localhost:8001/api/readyz
   curl -s localhost:8001/api/platform/status
   ```
   Expect `ready`, the AI shown as `llm (gemini-3.5-flash-lite)`, the breaker closed, and no alerts.

## Guardrails
- Never commit `.env` or a demo database.
- Don't change code, prompts or config files after the 09:30 freeze (confirmed by the judges). Toggling autonomy in the running app is fine.
