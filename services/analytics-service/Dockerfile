FROM docker.io/sbtscala/scala-sbt:eclipse-temurin-17.0.21.1_2_1.13.1_3.3.9@sha256:0a4e61aced6810371e79a398dfb7be63323cfacb5723bad9125d422e3072ebb1 AS builder

WORKDIR /app
COPY build.sbt ./
COPY project/ ./project/
RUN sbt update || true

COPY src ./src
RUN sbt assembly

FROM docker.io/library/eclipse-temurin:17-jre-noble@sha256:115348f555cbf3025f5e4815e942538d642038a74976b6236cd6130f3b039004
# curl is required by the HEALTHCHECK below.
# hadolint ignore=DL3008
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=builder --chown=10001:10001 /app/target/scala-3.4.0/analytics-service-assembly-*.jar app.jar

USER 10001:10001

EXPOSE 8088
HEALTHCHECK --interval=10s --timeout=3s CMD curl -f http://localhost:8088/health || exit 1
ENTRYPOINT ["java", "-jar", "app.jar"]
