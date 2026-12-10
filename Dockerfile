# Backend image for the public deployment (see docs/adr/0007-public-beta-hosting.md).
# The front end is built and hosted by Vercel; this image serves only the API.
# Speech models are not baked in: deploy/entrypoint.sh downloads them once into the /app/models
# volume, so image pulls stay small.

FROM ghcr.io/astral-sh/uv:0.13.13 AS uv

FROM python:3.12-slim-bookworm

# espeak-ng: phonemizes drill candidates; libportaudio2: sounddevice imports it at load time.
RUN apt-get update \
    && apt-get install -y --no-install-recommends espeak-ng libportaudio2 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=uv /uv /usr/local/bin/uv

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/app/models/.hf-cache

WORKDIR /app

# Dependencies first, so code changes reuse this layer.
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project

COPY backend ./backend
COPY content ./content
COPY deploy/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN uv sync --frozen --no-dev \
    && useradd --system --uid 10001 --home-dir /app tutor \
    && mkdir -p /app/data /app/models \
    && chown -R tutor:tutor /app/data /app/models \
    && chmod 0755 /usr/local/bin/entrypoint.sh

USER tutor
EXPOSE 8000
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
