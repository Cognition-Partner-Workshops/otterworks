FROM docker.io/library/node:22-alpine@sha256:4e5e4d771c83a7427bf92fa7706b43a3bb0e0374ff2583319a4af2e46e05e694 AS builder

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

# nginx 1.31 (mainline): the 1.30 stable images still ship nginx 1.30.6, which has CRITICAL CVEs fixed in 1.30.7.
FROM docker.io/nginxinc/nginx-unprivileged:1.31-alpine-slim@sha256:a8cb0f33d51fa107c96fd2bd3a71aaf564ec131e9d2bdf8700944f0ed8b170d7
# Pull Alpine security fixes (busybox, openssl, musl, zlib) published after the base image was built.
USER root
RUN apk upgrade --no-cache
COPY --from=builder /app/dist/admin-dashboard/browser /usr/share/nginx/html
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY docker-entrypoint.d/15-peer.envsh /docker-entrypoint.d/15-peer.envsh
# The image's entrypoint sources /docker-entrypoint.d/*.envsh, then renders
# /etc/nginx/templates/*.template with envsubst; restrict substitution to PEER_* so nginx
# variables ($uri, $http_host, ...) survive.
ENV NGINX_ENVSUBST_FILTER=^PEER_ \
    PEER_APP_URL=""

# nginx-unprivileged's uid; it owns /etc/nginx/conf.d (rendered template) and the /tmp pid/cache paths.
USER 101
EXPOSE 4200
HEALTHCHECK --interval=10s --timeout=3s CMD wget -q -O /dev/null http://127.0.0.1:4200/ || exit 1
