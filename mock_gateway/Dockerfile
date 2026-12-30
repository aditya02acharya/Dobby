# syntax=docker/dockerfile:1
FROM python:3.14-slim AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY . .
# The optional secret adds a certificate authority for networks that inspect TLS.
RUN --mount=type=secret,id=extra_ca,required=false --mount=type=cache,target=/root/.cache/uv \
    if [ -f /run/secrets/extra_ca ]; then \
        export PIP_CERT=/run/secrets/extra_ca SSL_CERT_FILE=/run/secrets/extra_ca; fi; \
    pip install --quiet --no-cache-dir --root-user-action=ignore uv==0.14.0 && \
    uv sync --locked --no-dev --no-editable

FROM python:3.14-slim
RUN useradd --uid 10001 --create-home mock && install -d -o mock /data/relay
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 MOCK_HOST=0.0.0.0 MOCK_MAIL_PORT=2525 RELAY_DIR=/data/relay
USER mock
VOLUME /data/relay
EXPOSE 9000 2525
HEALTHCHECK --interval=10s --timeout=3s --start-period=30s --start-interval=1s CMD ["python", "-c", \
    "import os, urllib.request as r; r.urlopen('http://127.0.0.1:' + os.environ.get('MOCK_PORT', '9000') + '/health')"]
CMD ["mock-gateway"]
