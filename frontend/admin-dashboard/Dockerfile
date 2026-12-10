FROM node:20-alpine AS builder

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.25-alpine
COPY --from=builder /app/dist/admin-dashboard/browser /usr/share/nginx/html
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY nginx-otlp-proxy.conf /etc/nginx/snippets/otlp-proxy.conf
COPY docker-entrypoint.d/15-peer.envsh /docker-entrypoint.d/15-peer.envsh
COPY docker-entrypoint.d/16-otel.envsh /docker-entrypoint.d/16-otel.envsh
# The image's entrypoint sources /docker-entrypoint.d/*.envsh, then renders
# /etc/nginx/templates/*.template with envsubst; restrict substitution to PEER_* and OTEL_*
# so nginx variables ($uri, $http_host, ...) survive.
ENV NGINX_ENVSUBST_FILTER=^(PEER_|OTEL_) \
    PEER_APP_URL="" \
    OTEL_BROWSER_ENABLED=false \
    OTEL_EXPORTER_OTLP_ENDPOINT=http://baseline-log-collector:4320 \
    OTEL_REAL_IP_FROM=10.42.0.0/16

EXPOSE 4200
HEALTHCHECK --interval=10s --timeout=3s CMD wget -q -O /dev/null http://127.0.0.1:4200/ || exit 1
