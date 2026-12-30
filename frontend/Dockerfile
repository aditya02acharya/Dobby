# The web app as static files behind Caddy, which also passes /api on to the api service.
#
# Behind a proxy that inspects TLS, add its certificate for the build only:
#   docker build --secret id=extra_ca,src=corporate-ca.pem .

# The files are the same for every processor, so they are built once, on the builder's own.
FROM --platform=$BUILDPLATFORM node:26-slim AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm \
    --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/extra_ca; fi; \
    npm ci --no-audit --no-fund
COPY index.html vite.config.ts tsconfig.json tsconfig.app.json ./
COPY public ./public
COPY src ./src
RUN npx tsc -p tsconfig.app.json && npx vite build

FROM caddy:2-alpine AS server
# Copying drops the file capability for ports below 1024. With it, the program does not start in a
# container that has no capabilities, and port 8080 does not need it.
RUN cp /usr/bin/caddy /usr/bin/caddy.plain && mv /usr/bin/caddy.plain /usr/bin/caddy

# The program is 50 MB. Starting from scratch leaves its first copy behind.
FROM scratch
COPY --from=server / /
ENV PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    XDG_CONFIG_HOME=/config \
    XDG_DATA_HOME=/data
WORKDIR /srv
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /src/dist /srv
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --start-interval=1s \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/healthz"]
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
