# One image for the api and the worker. Compose gives the worker its own command and health check.
#
# Behind a proxy that inspects TLS, add its certificate for the build only:
#   docker build --secret id=extra_ca,src=corporate-ca.pem .

FROM python:3.14-slim AS build
RUN --mount=type=cache,target=/root/.cache/pip \
    --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export PIP_CERT=/run/secrets/extra_ca; fi; \
    pip install --root-user-action=ignore --disable-pip-version-check uv==0.14.0
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app
WORKDIR /src

# Dependencies change less often than our code, so they get a layer of their own.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca; fi; \
    uv sync --locked --no-dev --no-install-project

COPY README.md ./
COPY dobby ./dobby
# No cache here: uv would reuse an earlier build of this package although its source has changed.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca; fi; \
    uv sync --locked --no-dev --no-editable

FROM python:3.14-slim AS base
# Named volumes take their owner from the directory they cover.
RUN useradd --uid 10001 --no-create-home --home-dir /tmp dobby \
    && install --directory --owner=dobby --group=dobby --mode=0700 /data /data/blobs /data/keys
# This image has Python's own library as source only, and nobody may write beside it later. Each
# file that Dobby reads starts a process, which would translate the library all over again.
RUN python -m compileall -q -x site-packages "$(python -c 'import os; print(os.path.dirname(os.__file__))')"
ENV PATH=/app/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DOBBY_HOST=0.0.0.0 \
    DOBBY_BLOB_DIR=/data/blobs \
    DOBBY_KEY_FILE=/data/keys/master.json

# Measures and improves prompts. Built only for `docker compose run evals`.
FROM build AS build-evals
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca; fi; \
    uv sync --locked --no-dev --no-editable --extra optimise

FROM base AS evals
COPY --from=build-evals /app /app
COPY evals /opt/evals
RUN install --directory --owner=dobby --group=dobby /work
ENV PYTHONPATH=/opt \
    DSPY_CACHEDIR=/tmp/dspy
USER dobby
WORKDIR /work
ENTRYPOINT ["python", "-m", "evals"]
CMD ["--help"]

FROM base
COPY --from=build /app /app
USER dobby
WORKDIR /data
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=60s --start-interval=1s \
    CMD ["python", "-c", "import http.client, sys; c = http.client.HTTPConnection('127.0.0.1', 8000, timeout=4); c.request('GET', '/api/health'); sys.exit(c.getresponse().status != 200)"]
CMD ["python", "-m", "dobby.main"]
