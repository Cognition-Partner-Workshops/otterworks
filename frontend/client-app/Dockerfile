FROM node:20-alpine AS builder

ARG VITE_COLLAB_WS_URL=ws://localhost:8084
ENV VITE_COLLAB_WS_URL=$VITE_COLLAB_WS_URL

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY nginx/otlp-proxy.conf /etc/nginx/snippets/otlp-proxy.conf
COPY docker-entrypoint.d/16-otel.envsh /docker-entrypoint.d/16-otel.envsh

EXPOSE 3000
HEALTHCHECK --interval=10s --timeout=3s CMD wget -q -O /dev/null http://127.0.0.1:3000/ || exit 1

# API_GATEWAY_URL and OTEL_* defaults for runtime (can be overridden by Helm/docker-compose env);
# substituted into the nginx config template at container start.
ENV NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1
ENV NGINX_ENVSUBST_FILTER="^(API_GATEWAY_URL|NGINX_LOCAL_RESOLVERS$|OTEL_)"
ENV API_GATEWAY_URL=http://api-gateway:8080
ENV OTEL_BROWSER_ENABLED=false
ENV OTEL_EXPORTER_OTLP_ENDPOINT=http://baseline-log-collector:4320
ENV OTEL_REAL_IP_FROM=10.42.0.0/16
ENV OTEL_SERVICE_NAME=web-app
ENV OTEL_RESOURCE_ATTRIBUTES=service.namespace=otterworks,deployment.environment=clickhouse
