FROM ghcr.io/astral-sh/uv:0.11.21 AS uv
FROM debian:bookworm-slim AS fonts
RUN apt-get update && apt-get install -y --no-install-recommends fonts-crosextra-carlito && rm -rf /var/lib/apt/lists/*

FROM cgr.dev/chainguard/wolfi-base@sha256:28c39be5a5e1e9b85081c10740e8495f6518a865b23bc6a486637c4b21e74b43 AS build
RUN apk add --no-cache python-3.12-base=3.12.16-r3 libstdc++
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY services/agents/pyproject.toml services/agents/uv.lock services/agents/
COPY services/agents/src services/agents/src
COPY services/agents/discovery/pyproject.toml services/agents/discovery/uv.lock services/agents/discovery/
COPY services/agents/discovery/discovery services/agents/discovery/discovery
COPY services/documents/pyproject.toml services/documents/uv.lock services/documents/
COPY services/documents/src services/documents/src
COPY services/worker/pyproject.toml services/worker/uv.lock services/worker/
COPY services/worker/src services/worker/src
WORKDIR /app/services/worker
RUN uv sync --python /usr/bin/python3.12 --frozen --no-dev

FROM cgr.dev/chainguard/wolfi-base@sha256:28c39be5a5e1e9b85081c10740e8495f6518a865b23bc6a486637c4b21e74b43
RUN apk add --no-cache python-3.12-base=3.12.16-r3 libstdc++
COPY --from=fonts /usr/share/fonts/truetype/crosextra /usr/share/fonts/truetype/crosextra
COPY --from=fonts /usr/share/doc/fonts-crosextra-carlito/copyright /licenses/carlito
COPY --from=build /app /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp AI_KILL_SWITCH=true
WORKDIR /app/services/worker
USER 65532:65532
EXPOSE 8080
CMD ["/app/services/worker/.venv/bin/uvicorn", "career_worker.app:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
