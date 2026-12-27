# Build from the root of the repository: docker build -f infra/api.Dockerfile .
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.23 /uv /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=never

WORKDIR /app
# The packages change rarely, so they get a layer of their own.
COPY pyproject.toml uv.lock ./
COPY apps/api/pyproject.toml apps/api/
COPY packages/schemas/python/pyproject.toml packages/schemas/python/
RUN uv sync --locked --no-dev --no-install-workspace

COPY apps/api apps/api
COPY packages/schemas/python packages/schemas/python
COPY packages/dataset packages/dataset
RUN uv sync --locked --no-dev --no-editable

RUN useradd --system app
USER app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
WORKDIR /app/apps/api
EXPOSE 8000
# Live updates keep connections open for hours, and stopping would wait for them.
# Anyone can write a caller's address into X-Forwarded-For, so uvicorn must not believe it.
CMD ["uvicorn", "twiggy.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", \
     "--timeout-graceful-shutdown", "10", "--no-proxy-headers"]
