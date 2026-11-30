FROM mirror.gcr.io/library/gradle:9.9.2-jdk17-noble@sha256:cf4a3069df5e47237eb1873a595e8c8b2df2a59dcef87f5df289ca599136a6c3 AS builder

WORKDIR /app
COPY build.gradle.kts settings.gradle.kts ./
COPY src ./src
RUN gradle shadowJar --no-daemon

FROM mirror.gcr.io/library/eclipse-temurin:17-jre-noble@sha256:ad806840ae514b83d3d8e3a00a5c1b7302fb0a6ae02bbbaf8a8bf1ffdf5367c6
RUN groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid 10001 --no-create-home --no-log-init appuser
WORKDIR /app
COPY --from=builder --chown=10001:10001 --chmod=444 /app/build/libs/*-all.jar app.jar
USER 10001:10001

EXPOSE 8086
HEALTHCHECK --interval=10s --timeout=3s CMD curl -f "http://localhost:${PORT:-8086}/health" || exit 1
ENTRYPOINT ["java", "-jar", "app.jar"]
