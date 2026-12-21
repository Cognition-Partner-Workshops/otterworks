FROM docker.io/library/python:3.12.16-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14 AS test
WORKDIR /app
COPY app/ .
RUN python -m unittest -v

FROM docker.io/library/python:3.12.16-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14
RUN apt-get update \
    && apt-get install -y --only-upgrade libc-bin libc6 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=test /app/server.py .
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8080
CMD ["python", "server.py"]
