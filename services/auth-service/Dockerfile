FROM mirror.gcr.io/library/gradle:9.9.2-jdk17-noble@sha256:cf4a3069df5e47237eb1873a595e8c8b2df2a59dcef87f5df289ca599136a6c3 AS builder

WORKDIR /app
COPY build.gradle settings.gradle ./
COPY src ./src
RUN gradle bootJar --no-daemon

FROM mirror.gcr.io/library/eclipse-temurin:17-jre-noble@sha256:ad806840ae514b83d3d8e3a00a5c1b7302fb0a6ae02bbbaf8a8bf1ffdf5367c6
RUN groupadd --gid 999 appuser \
    && useradd --system --uid 1001 --gid 999 --no-log-init appuser
WORKDIR /app
COPY --from=builder --chown=1001:999 /app/build/libs/auth-service.jar app.jar

USER 1001:999

EXPOSE 8081
HEALTHCHECK --interval=15s --timeout=5s CMD curl -f http://localhost:8081/health || exit 1
ENTRYPOINT ["java", "-jar", "app.jar"]
