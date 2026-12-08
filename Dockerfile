# The README's install on a clean machine (O3): Python 3.12, uv, pdftotext, the locked dependencies.
# .dockerignore keeps .env, data/ and materials/ (Restricted Distribution) out of the image.
FROM ghcr.io/astral-sh/uv:python3.12-trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 PATH=/app/.venv/bin:$PATH
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project
COPY . .
RUN uv sync --locked
EXPOSE 8000
CMD ["onrecord", "serve", "--host", "0.0.0.0"]
