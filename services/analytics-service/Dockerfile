FROM mirror.gcr.io/sbtscala/scala-sbt:eclipse-temurin-17.0.21_9_1.13.1_3.3.9@sha256:243e987771da784def61e7e465cd57a9a9f71833173fea5f36aa26444aea6d96 AS builder

WORKDIR /app
COPY build.sbt ./
COPY project/ ./project/
COPY src ./src
RUN --mount=type=secret,id=sbt_repositories \
    if [ -f /run/secrets/sbt_repositories ]; then \
        sbt -Dsbt.override.build.repos=true -Dsbt.repository.config=/run/secrets/sbt_repositories assembly; \
    else \
        sbt assembly; \
    fi

FROM mirror.gcr.io/library/eclipse-temurin:17-jre-noble@sha256:ad806840ae514b83d3d8e3a00a5c1b7302fb0a6ae02bbbaf8a8bf1ffdf5367c6

WORKDIR /app
COPY --from=builder --chown=10001:10001 --chmod=0444 /app/target/scala-3.4.0/analytics-service-assembly-*.jar app.jar

USER 10001:10001

EXPOSE 8088
HEALTHCHECK --interval=10s --timeout=3s CMD ["curl", "-fsS", "http://localhost:8088/health"]
ENTRYPOINT ["java", "-jar", "app.jar"]
