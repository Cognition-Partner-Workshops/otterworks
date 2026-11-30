FROM docker.io/library/rust:1.100-slim-trixie@sha256:24516ae4487ab804e3db145c93f7240e58e225587ab9b7c62ea31a218727bf67 AS builder

RUN apt-get update && apt-get install -y --no-install-recommends build-essential ca-certificates cmake pkg-config && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY Cargo.toml Cargo.lock ./
RUN mkdir src && echo "fn main() {}" > src/main.rs && cargo build --locked --release && rm -rf src

COPY src ./src
RUN touch src/main.rs && cargo build --locked --release

FROM docker.io/library/debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0

RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 1001 appuser
WORKDIR /app
COPY --from=builder /app/target/release/file-service /app/target/release/file-service
COPY --from=builder /app/Cargo.lock /app/Cargo.lock
USER 1001

EXPOSE 8082
HEALTHCHECK --interval=10s --timeout=3s CMD curl -f http://localhost:8082/health || exit 1
ENTRYPOINT ["/app/target/release/file-service"]
