FROM docker.io/sbtscala/scala-sbt:eclipse-temurin-17.0.21_9_1.13.1_3.3.9@sha256:243e987771da784def61e7e465cd57a9a9f71833173fea5f36aa26444aea6d96 AS builder

WORKDIR /app
COPY build.sbt ./
COPY project/ ./project/
COPY src ./src
RUN --mount=type=secret,id=sbt-repositories \
    if [ -f /run/secrets/sbt-repositories ]; then \
        set -- -Dsbt.override.build.repos=true -Dsbt.repository.config=/run/secrets/sbt-repositories; \
    fi; \
    sbt "$@" assembly

FROM docker.io/library/eclipse-temurin:17-jre-noble@sha256:ad806840ae514b83d3d8e3a00a5c1b7302fb0a6ae02bbbaf8a8bf1ffdf5367c6
WORKDIR /app
COPY --from=builder /app/target/scala-*/analytics-service-assembly-*.jar app.jar

USER 1001:1001

EXPOSE 8088
HEALTHCHECK --interval=10s --timeout=3s CMD curl -f http://localhost:8088/health || exit 1
ENTRYPOINT ["java", "-jar", "app.jar"]
