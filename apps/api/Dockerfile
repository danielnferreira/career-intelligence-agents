FROM ghcr.io/astral-sh/uv:0.11.21 AS uv
FROM cgr.dev/chainguard/wolfi-base@sha256:28c39be5a5e1e9b85081c10740e8495f6518a865b23bc6a486637c4b21e74b43 AS python-base
RUN apk add --no-cache python-3.12-base=3.12.16-r3 libseccomp=2.6.2-r0

FROM python-base AS build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --python /usr/bin/python3.12 --frozen --no-dev --no-install-project

FROM python-base AS runtime
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY apps/api/src ./apps/api/src
COPY scripts/execute_privacy.py scripts/dispatch_pending.py ./scripts/
ENV PYTHONPATH=/app/apps/api/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/home/api
RUN mkdir -p /home/api && chown 65532:65532 /home/api
USER 65532:65532
EXPOSE 8080
CMD ["/app/.venv/bin/uvicorn", "career.app:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
