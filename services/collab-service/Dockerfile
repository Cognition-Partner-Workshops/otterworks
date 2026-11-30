FROM mirror.gcr.io/library/node:16

WORKDIR /app
COPY package.json package-lock.json tsconfig.json ./
RUN npm ci
COPY src ./src
RUN npm run build

EXPOSE 8084
HEALTHCHECK --interval=10s --timeout=3s CMD curl -f http://localhost:8084/health || exit 1
CMD ["node", "dist/index.js"]
