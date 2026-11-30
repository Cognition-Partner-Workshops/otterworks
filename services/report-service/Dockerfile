FROM mirror.gcr.io/library/maven:3.9-eclipse-temurin-8@sha256:0f402712b7a469189cfea5ec69cdcadcb32b22aaf1ea62777ab925c3d8470175 AS builder

WORKDIR /app
COPY pom.xml .
COPY src/ src/
RUN mvn package -DskipTests -B

FROM mirror.gcr.io/library/eclipse-temurin:8-jre-noble@sha256:1cb6e62b74eae0a883db43a50fa73f4e1a4df9c9bc7217ca7d0346c2205c6994

WORKDIR /app

RUN install -d -o 10001 -g 10001 /tmp/reports

COPY --from=builder /app/target/report-service.jar app.jar

USER 10001:10001

EXPOSE 8091

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["curl", "-fsS", "http://localhost:8091/health"]

ENTRYPOINT ["java", "-jar", "app.jar"]
