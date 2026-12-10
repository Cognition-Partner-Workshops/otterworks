FROM sbtscala/scala-sbt:eclipse-temurin-jammy-17.0.10_7_1.9.9_3.4.1 AS builder

WORKDIR /app
COPY build.sbt ./
COPY project/ ./project/
RUN sbt update || true

COPY src ./src
RUN sbt assembly

FROM eclipse-temurin:17-jre-jammy
ARG OTEL_JAVAAGENT_VERSION=2.10.0
ARG OTEL_JAVAAGENT_SHA256=d05f6e36fac8db629263a6aaec2841cc934d064d7b19bfe38425b604b8b54926
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN curl -fsSL "https://maven-central.storage-download.googleapis.com/maven2/io/opentelemetry/javaagent/opentelemetry-javaagent/${OTEL_JAVAAGENT_VERSION}/opentelemetry-javaagent-${OTEL_JAVAAGENT_VERSION}.jar" \
      -o /app/opentelemetry-javaagent.jar \
    && echo "${OTEL_JAVAAGENT_SHA256}  /app/opentelemetry-javaagent.jar" | sha256sum -c -
COPY --from=builder /app/target/scala-3.4.0/analytics-service-assembly-*.jar app.jar
COPY docker-entrypoint.sh /app/docker-entrypoint.sh
RUN chmod +x /app/docker-entrypoint.sh

RUN useradd -r -u 1001 appuser
USER appuser

EXPOSE 8088
HEALTHCHECK --interval=10s --timeout=3s CMD curl -f http://localhost:8088/health || exit 1
ENTRYPOINT ["/app/docker-entrypoint.sh"]
