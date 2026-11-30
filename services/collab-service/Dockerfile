FROM mirror.gcr.io/library/node:24-alpine3.24@sha256:116b800c3754b440ee0aa3ed2f20f5bf3d99a554bfd9adeea09ea8017f6e85f5 AS build

WORKDIR /app
COPY package.json package-lock.json tsconfig.json ./
RUN npm ci
COPY src ./src
RUN npm run build && npm prune --omit=dev

FROM mirror.gcr.io/library/node:24-alpine3.24@sha256:116b800c3754b440ee0aa3ed2f20f5bf3d99a554bfd9adeea09ea8017f6e85f5

RUN apk add --no-cache curl=8.23.0-r0 libcrypto3=3.5.9-r1 libssl3=3.5.9-r1 zlib=1.4-r0 \
    && rm -rf /usr/local/lib/node_modules /opt/yarn-* \
       /usr/local/bin/corepack /usr/local/bin/npm /usr/local/bin/npx \
       /usr/local/bin/yarn /usr/local/bin/yarnpkg \
    && addgroup -g 10001 collab \
    && adduser -D -u 10001 -G collab collab \
    && install -d -o 10001 -g 10001 /app

WORKDIR /app
COPY --from=build --chown=10001:10001 /app/dist ./dist
COPY --from=build --chown=10001:10001 /app/node_modules ./node_modules
COPY --chown=10001:10001 package.json ./

USER 10001:10001

EXPOSE 8084
HEALTHCHECK --interval=10s --timeout=3s CMD curl -f http://localhost:8084/health || exit 1
CMD ["node", "dist/index.js"]
