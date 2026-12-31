# syntax=docker/dockerfile:1
# Build:  docker build -t dobby-sandbox sandbox
# Behind a TLS-inspecting proxy add:  --secret id=extra_ca,src=<bundle.pem> --build-arg HTTPS_PROXY

FROM node:24-slim AS axe
WORKDIR /axe
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/extra_ca; fi; \
    npm pack --silent axe-core@4.14.1 && \
    tar -xzf axe-core-*.tgz --strip-components=1 package/axe.min.js package/LICENSE && \
    rm axe-core-*.tgz

# Libraries that the agent may put into a page, and Dobby's own, made from shelf/page. libraries.json pins each by its hash.
FROM node:24-slim AS shelf
COPY shelf /src
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/extra_ca; fi; \
    cd /src && npm ci --silent --omit=dev --ignore-scripts && node build.mjs libraries.json /shelf

# The Playwright image supplies Chromium for both architectures. Its Firefox, WebKit and desktop
# Chromium (1 GB) stay behind.
FROM mcr.microsoft.com/playwright/python:v1.66.1-noble AS browser
RUN mkdir /browsers && cp -a /ms-playwright/chromium_headless_shell-* /browsers/

# Fonts for posters and lettering. display.toml pins each by its hash.
FROM mcr.microsoft.com/playwright/python:v1.66.1-noble AS fonts
COPY fonts/fetch.py fonts/display.toml /src/
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca; fi; \
    python3 /src/fetch.py /src/display.toml /fonts

# Ubuntu 26.04 rather than the Playwright image: LibreOffice 26.2 knows XLOOKUP, LET and FILTER,
# which the 24.2 in Ubuntu 24.04 reports as errors.
FROM ubuntu:26.04 AS system
RUN --mount=type=secret,id=extra_ca,required=false \
    set -eu; export DEBIAN_FRONTEND=noninteractive; \
    sources=/etc/apt/sources.list.d/ubuntu.sources; ca=/run/secrets/extra_ca; \
    # The mirrors speak plain HTTP; only an inspecting proxy needs them switched to HTTPS.
    if [ -f "$ca" ]; then \
      cp "$sources" /tmp/ubuntu.sources; sed -i 's|http://|https://|g' "$sources"; \
      printf 'Acquire::https::CaInfo "%s";\nAPT::Sandbox::User "root";\n' "$ca" \
        > /etc/apt/apt.conf.d/99extra-ca; \
    fi; \
    apt-get update -q; \
    apt-get install -y -q --no-install-recommends \
      libreoffice-core-nogui libreoffice-calc-nogui libreoffice-writer-nogui \
      libreoffice-impress-nogui libreoffice-math-nogui python3-uno poppler-utils \
      python3 git zip unzip fontconfig \
      fonts-crosextra-carlito fonts-crosextra-caladea fonts-liberation \
      fonts-liberation-sans-narrow fonts-dejavu-core fonts-noto-core fonts-noto-cjk \
      fonts-noto-color-emoji fonts-inter fonts-lato fonts-open-sans fonts-roboto-unhinted \
      libatomic1 libasound2t64 libatk-bridge2.0-0t64 libatk1.0-0t64 libatspi2.0-0t64 libcairo2 \
      libcups2t64 libdbus-1-3 libdrm2 libgbm1 libglib2.0-0t64 libnspr4 libnss3 libpango-1.0-0 \
      libx11-6 libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxkbcommon0 libxrandr2; \
    rm -rf /var/lib/apt/lists/* /var/cache/apt/* /usr/share/doc/* /usr/share/man/* \
      /etc/apt/apt.conf.d/99extra-ca; \
    if [ -f /tmp/ubuntu.sources ]; then mv /tmp/ubuntu.sources "$sources"; fi
COPY fonts/60-office-substitutes.conf /etc/fonts/conf.d/
COPY --from=fonts /fonts /usr/share/fonts/truetype/display
RUN fc-cache -f

FROM system AS python
COPY --from=astral/uv:0.14.0 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON=/usr/bin/python3 UV_PYTHON_DOWNLOADS=never
WORKDIR /src
COPY pyproject.toml uv.lock ./
RUN --mount=type=secret,id=extra_ca,required=false --mount=type=cache,target=/root/.cache/uv \
    if [ -f /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca; fi; \
    UV_PROJECT_ENVIRONMENT=/opt/agent uv sync --frozen --only-group agent && \
    find /opt/agent -type d -name tests -prune -exec rm -rf {} + && \
    UV_PROJECT_ENVIRONMENT=/opt/service uv sync --frozen --no-dev --no-install-project
# Playwright brings its own Node.js; sharing it gives the agent `node` without a second copy.
RUN ln -s ../lib/python3.14/site-packages/playwright/driver/node /opt/agent/bin/node
# /opt/home seeds every private home directory, so that fonts are indexed once, here.
RUN mkdir /opt/home && \
    HOME=/opt/home MPLBACKEND=Agg /opt/agent/bin/python -c 'import matplotlib.font_manager'
COPY dobby_sandbox ./dobby_sandbox
RUN --mount=type=secret,id=extra_ca,required=false --mount=type=cache,target=/root/.cache/uv \
    if [ -f /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca; fi; \
    UV_PROJECT_ENVIRONMENT=/opt/service uv sync --frozen --no-dev --no-editable

FROM system
COPY --from=browser /browsers /opt/browsers
COPY --from=axe /axe /opt/axe
COPY --from=python /opt/agent /opt/agent
COPY --from=shelf /shelf /opt/agent/shelf
COPY shelf/inline-libs /opt/agent/bin/inline-libs
COPY modules /opt/agent/lib/python3.14/site-packages/
COPY --from=python /opt/home /opt/home
COPY --from=python /opt/service /opt/service
COPY workers /opt/workers
# Programs that look up their user expect it to have a name.
RUN useradd --uid 10001 --no-create-home --home-dir /nonexistent sandbox && \
    install -d -o 10001 -g 10001 -m 0700 /workspaces && \
    install -d -o 10001 -g 10001 -m 0755 /run/dobby
ENV LANG=C.UTF-8 PATH=/opt/service/bin:/usr/bin:/bin PYTHONUNBUFFERED=1
USER 10001:10001
WORKDIR /workspaces
VOLUME /workspaces
EXPOSE 8070
HEALTHCHECK --interval=10s --timeout=5s --start-period=30s \
  CMD ["python", "-m", "dobby_sandbox.healthcheck"]
CMD ["python", "-m", "dobby_sandbox"]
