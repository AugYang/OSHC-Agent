FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.9.30 /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/app/.venv/bin:$PATH" UV_HTTP_TIMEOUT=90
WORKDIR /app
RUN useradd --create-home --uid 10001 oshc
COPY pyproject.toml uv.lock ./

FROM base AS backend
RUN uv sync --locked --only-group backend --no-cache
COPY backend backend
USER oshc
WORKDIR /app/backend
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "core.wsgi:application"]

FROM base AS streamlit
RUN uv sync --locked --no-dev --no-cache
COPY . .
RUN mkdir -p chroma_db logs && chown oshc:oshc chroma_db logs
USER oshc
ENV ANONYMIZED_TELEMETRY=False STREAMLIT_BROWSER_GATHER_USAGE_STATS=false
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.headless=true"]
