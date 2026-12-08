FROM docker.io/library/rust:1.100.1-slim-trixie@sha256:391b75c3f92c9be38199a8c5b93a4e05394f1b33e288aac99f327706f918a578 AS builder

WORKDIR /app
COPY Cargo.toml Cargo.lock ./
RUN mkdir src && echo "fn main() {}" > src/main.rs && cargo build --release --locked && rm -rf src

COPY src ./src
RUN touch src/main.rs && cargo build --release --locked

COPY docker/healthcheck.rs ./docker/healthcheck.rs
RUN rustc --edition 2021 -C opt-level=3 -C strip=symbols -o /app/healthcheck docker/healthcheck.rs

FROM gcr.io/distroless/cc-debian13:nonroot@sha256:46bae1955087b0be4992274c775bbc94896c664fad4a45c0ab0cbbb6d4cf47ea
WORKDIR /app
COPY --from=builder /app/target/release/file-service /app/file-service
COPY --from=builder /app/healthcheck /app/healthcheck

USER 65532:65532

EXPOSE 8082
HEALTHCHECK --interval=10s --timeout=3s CMD ["/app/healthcheck"]
ENTRYPOINT ["/app/file-service"]
