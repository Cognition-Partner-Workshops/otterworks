FROM mirror.gcr.io/library/node:24-alpine3.24@sha256:116b800c3754b440ee0aa3ed2f20f5bf3d99a554bfd9adeea09ea8017f6e85f5 AS builder

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM mirror.gcr.io/nginxinc/nginx-unprivileged:1.30-alpine3.24@sha256:f5116ed4606f3eb015dd4a8e28cb9b351476dc0ad4bc6e9f93b19cec130cdf03
USER 0
RUN apk add --no-cache --repository https://nginx.org/packages/alpine/v3.24/main \
        'nginx>=1.30.8-r1' \
        'nginx-module-geoip>=1.30.8-r1' \
        'nginx-module-image-filter>=1.30.8-r1' \
        'nginx-module-njs>=1.30.8.1.0.2-r1' \
        'nginx-module-xslt>=1.30.8-r1' \
        'brotli-libs>=1.2.1-r0' \
        'curl>=8.23.0-r0' \
        'libcrypto3>=3.5.9-r1' \
        'libexpat>=2.10.0-r0' \
        'libssl3>=3.5.9-r1' \
        'libxml2>=2.13.9-r5' \
        'libxslt>=1.1.43-r4' \
        'musl>=1.2.6-r3' \
        'musl-utils>=1.2.6-r3' \
        'zlib>=1.3.2-r1' \
        'libcap-setcap>=2.78-r0' \
    && setcap cap_net_bind_service=+ep /usr/sbin/nginx \
    && apk del libcap-setcap
COPY --from=builder --chown=101:101 /app/dist/admin-dashboard/browser /usr/share/nginx/html
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY docker-entrypoint.d/15-peer.envsh /docker-entrypoint.d/15-peer.envsh
ENV PEER_APP_URL=""
ENTRYPOINT ["/bin/sh", "-c", ". /docker-entrypoint.d/15-peer.envsh; exec /docker-entrypoint.sh \"$@\"", "--"]
CMD ["nginx", "-g", "daemon off;"]

EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s CMD wget -q -O /dev/null http://127.0.0.1:80/ || exit 1
USER 101:101
