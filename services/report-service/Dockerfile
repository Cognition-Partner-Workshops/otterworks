# Java 8 kept: moving to JDK 17 builds and passes tests, but removes no CRITICAL/HIGH findings
# (both Temurin noble bases scan clean) and grows the image; CI also still tests on Java 8.
# Maven build instead of Gradle (matches legacy Java enterprise pattern)
FROM docker.io/library/maven:3.9.16-eclipse-temurin-8-noble@sha256:0f402712b7a469189cfea5ec69cdcadcb32b22aaf1ea62777ab925c3d8470175 AS builder

# Resolve Maven Central through a mirror: anonymous repo.maven.apache.org pulls get
# rate-limited (HTTP 429) on shared build hosts. Build with --build-arg MAVEN_MIRROR= to disable.
ARG MAVEN_MIRROR=https://maven-central.storage-download.googleapis.com/maven2/
RUN if [ -n "$MAVEN_MIRROR" ]; then mkdir -p /root/.m2 && printf '%s\n' \
      '<settings><mirrors><mirror>' \
      '<id>central-mirror</id><mirrorOf>central</mirrorOf>' \
      "<url>$MAVEN_MIRROR</url>" \
      '</mirror></mirrors></settings>' > /root/.m2/settings.xml; fi

WORKDIR /app
COPY pom.xml .
# Download dependencies first for Docker layer caching
RUN mvn dependency:go-offline -B

COPY src/ src/
RUN mvn package -DskipTests -B

# JRE 8 runtime on Ubuntu 24.04 LTS (curl for the healthcheck ships with the base image)
FROM docker.io/library/eclipse-temurin:8-jre-noble@sha256:9fc0cef2c1bdd270a38acac353352829e908c4b23d6296da9989b07235646dd4

WORKDIR /app

RUN groupadd --system --gid 10001 appuser \
    && useradd --system --uid 10001 --gid 10001 --no-create-home appuser \
    && mkdir -p /tmp/reports \
    && chown 10001:10001 /tmp/reports

COPY --from=builder /app/target/report-service.jar app.jar

USER 10001

EXPOSE 8091

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl -f http://localhost:8091/health || exit 1

ENTRYPOINT ["java", "-jar", "app.jar"]
