# Rukh as a container, for hosting services such as Render (see "Put Rukh online" in README.md).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    RUKH_DATA_DIR=/app/var \
    RUKH_OPEN_BROWSER=false \
    PATH="/app/.venv/bin:$PATH"

RUN pip install --no-cache-dir "uv>=0.8,<1"
WORKDIR /app

# Libraries first, so a code change does not reinstall them
COPY pyproject.toml uv.lock .python-version README.md ./
RUN uv sync --locked --no-dev --no-install-project

COPY src ./src
COPY scripts/start-server.sh ./scripts/start-server.sh
# Windows line endings would stop the start script, so they are removed here as well as by .gitattributes
RUN sed -i 's/\r$//' scripts/start-server.sh \
    && uv sync --locked --no-dev \
    && useradd --create-home --uid 10001 rukh \
    && mkdir -p /app/var \
    && chown rukh /app/var

USER rukh
EXPOSE 8080
CMD ["sh", "scripts/start-server.sh"]
