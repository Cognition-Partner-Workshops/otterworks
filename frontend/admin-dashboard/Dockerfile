FROM mirror.gcr.io/library/node:18 AS builder

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM mirror.gcr.io/library/nginx:1.21-alpine
COPY --from=builder /app/dist/admin-dashboard/browser /usr/share/nginx/html
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY docker-entrypoint.d/15-peer.envsh /docker-entrypoint.d/15-peer.envsh
ENV PEER_APP_URL=""
ENTRYPOINT ["/bin/sh", "-c", ". /docker-entrypoint.d/15-peer.envsh; exec /docker-entrypoint.sh \"$@\"", "--"]
CMD ["nginx", "-g", "daemon off;"]

EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s CMD wget -q -O /dev/null http://127.0.0.1:80/ || exit 1
