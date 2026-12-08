FROM docker.io/library/gradle:8.14-jdk17-noble@sha256:ee7ba1050ccf8701b69cb4b4d9f54ea6000a9e18a5107ba36fcf916e8f84e7b1 AS builder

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
COPY build.gradle.kts settings.gradle.kts ./
RUN gradle dependencies --no-daemon || true

COPY src ./src
RUN gradle shadowJar --no-daemon

FROM docker.io/library/eclipse-temurin:17-jre-noble@sha256:115348f555cbf3025f5e4815e942538d642038a74976b6236cd6130f3b039004
# curl backs the HEALTHCHECK; it tracks the base image's noble-updates/security repo rather than a pinned version.
# hadolint ignore=DL3008
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --user-group --no-create-home --shell /usr/sbin/nologin appuser
WORKDIR /app
COPY --from=builder /app/build/libs/*-all.jar app.jar

# The service writes nothing to disk; app.jar stays root-owned and read-only for uid 10001.
USER 10001

EXPOSE 8086
HEALTHCHECK --interval=10s --timeout=3s CMD curl -f http://localhost:8086/health || exit 1
ENTRYPOINT ["java", "-jar", "app.jar"]
