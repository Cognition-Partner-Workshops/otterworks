FROM gradle:8.6-jdk17 AS builder

# Resolve Maven Central through a mirror: anonymous repo.maven.apache.org pulls get
# rate-limited (HTTP 429) on shared build hosts. Build with --build-arg MAVEN_MIRROR= to disable.
ARG MAVEN_MIRROR=https://maven-central.storage-download.googleapis.com/maven2/
COPY <<'EOF' /opt/gradle/init.d/maven-mirror.gradle
def mirror = System.getenv('MAVEN_MIRROR')
if (mirror) {
    def redirect = { repos ->
        repos.withType(MavenArtifactRepository).configureEach { repo ->
            if (repo.url.toString().startsWith('https://repo.maven.apache.org/maven2')) {
                repo.url = mirror
            }
        }
    }
    beforeSettings { settings ->
        settings.pluginManagement.repositories {
            maven { url mirror }
            gradlePluginPortal()
        }
        redirect(settings.dependencyResolutionManagement.repositories)
    }
    allprojects {
        redirect(buildscript.repositories)
        redirect(repositories)
    }
}
EOF

WORKDIR /app
COPY build.gradle settings.gradle ./
COPY gradle ./gradle
RUN gradle dependencies --no-daemon || true

COPY src ./src
RUN gradle bootJar --no-daemon

ARG OTEL_JAVAAGENT_VERSION=2.10.0
ARG OTEL_JAVAAGENT_SHA256=d05f6e36fac8db629263a6aaec2841cc934d064d7b19bfe38425b604b8b54926
RUN curl -fsSL "${MAVEN_MIRROR:-https://repo1.maven.org/maven2/}io/opentelemetry/javaagent/opentelemetry-javaagent/${OTEL_JAVAAGENT_VERSION}/opentelemetry-javaagent-${OTEL_JAVAAGENT_VERSION}.jar" \
      -o /app/opentelemetry-javaagent.jar \
    && echo "${OTEL_JAVAAGENT_SHA256}  /app/opentelemetry-javaagent.jar" | sha256sum -c -

FROM eclipse-temurin:17-jre-jammy
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=builder /app/build/libs/*.jar app.jar
COPY --from=builder /app/opentelemetry-javaagent.jar /app/opentelemetry-javaagent.jar

RUN useradd -r -u 1001 appuser
USER appuser

EXPOSE 8081
HEALTHCHECK --interval=15s --timeout=5s CMD curl -f http://localhost:8081/health || exit 1
ENTRYPOINT ["java", "-jar", "app.jar"]
