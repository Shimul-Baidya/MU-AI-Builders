# One backend image, started three times by stack/compose.platform.yml:
# api-1 (uvicorn :8001), api-2 (uvicorn :8002) and worker (python -m worker).
# Build context is the repo root. The image mirrors the repo layout (/app/backend,
# /app/config, /app/fixtures, ...) so paths relative to backend/ work as on a laptop.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# git: the Git pull-request remediation adapter drives the git CLI (R11, ADR-002).
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependencies first, so code changes do not reinstall them. Pinned by uv export.
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

COPY backend/ backend/
COPY config/ config/
COPY fixtures/ fixtures/
COPY tools/ tools/
COPY tests/ tests/

# Identity for commits in the simulated infra repo only (sim/infra-mesh). Not a real account.
RUN git config --system user.name "cha-bagan-sardar" \
    && git config --system user.email "sardar@cha-bagan.invalid" \
    && mkdir -p /app/data /app/sim

WORKDIR /app/backend
EXPOSE 8001 8002
# The command comes from the compose service (uvicorn for the API, python -m worker for the worker).
