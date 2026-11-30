FROM docker.io/library/gradle:9.9.2-jdk17-noble@sha256:cf4a3069df5e47237eb1873a595e8c8b2df2a59dcef87f5df289ca599136a6c3 AS builder

WORKDIR /app
COPY build.gradle.kts settings.gradle.kts ./
COPY src ./src
RUN --mount=type=secret,id=gradle_init,target=/root/.gradle/init.d/repositories.gradle \
    gradle build shadowJar --no-daemon

FROM docker.io/library/eclipse-temurin:17-jre-noble@sha256:ad806840ae514b83d3d8e3a00a5c1b7302fb0a6ae02bbbaf8a8bf1ffdf5367c6
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=builder /app/build/libs/*-all.jar app.jar

RUN groupadd --gid 10001 appuser && useradd --no-log-init --uid 10001 --gid 10001 appuser
USER 10001:10001

EXPOSE 8086
HEALTHCHECK --interval=10s --timeout=3s CMD curl -f http://localhost:8086/health || exit 1
ENTRYPOINT ["java", "-jar", "app.jar"]
