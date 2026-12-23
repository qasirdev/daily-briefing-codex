# The demo (specs/015-demo.md): invented data only, no secret, no .env (see .dockerignore).
# Every base image is pinned by digest and was at least 14 days old when pinned (standing rule 9).

# uv 0.13.13 (released 2026-12-04)
FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv

# Node 26.14.0 (pushed 2026-12-01)
FROM node:26.14.0-bookworm-slim@sha256:c54438ba7af5c051f986abcbd084d07111a0c442343f3c27941806a4dddcb57c AS page
ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /page
COPY frontend/package.json frontend/package-lock.json frontend/.npmrc ./
RUN npm ci --no-audit --no-fund
COPY frontend ./
RUN npm run build

# Python 3.12.15 on Debian bookworm (pushed 2026-10-21)
FROM python:3.12-slim-bookworm@sha256:6a0e06f5ba0b373d051aabd3fffb9b873f27f9a2a3a14bcbe37dee6f0e3bbc70 AS packages
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim-bookworm@sha256:6a0e06f5ba0b373d051aabd3fffb9b873f27f9a2a3a14bcbe37dee6f0e3bbc70
RUN groupadd --system --gid 10001 briefing \
    && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin briefing
WORKDIR /app
COPY --from=packages /app/.venv ./.venv
COPY backend ./backend
COPY --from=page /page/out ./frontend/out
ENV PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "backend.app.demo", "--host", "0.0.0.0", "--port", "8000"]
