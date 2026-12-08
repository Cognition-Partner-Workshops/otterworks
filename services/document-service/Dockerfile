FROM docker.io/library/python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS builder

WORKDIR /app
RUN pip install --no-cache-dir poetry==1.8.2
COPY pyproject.toml poetry.lock ./
RUN poetry config virtualenvs.in-project true && poetry install --no-root --no-dev

FROM docker.io/library/python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
# Take Debian security fixes newer than the base image (openssl, libzstd, ...).
# curl stays because this image's healthcheck and docker-compose.yml call it.
# Debian revisions are not pinned: security updates drop them from the archive.
# hadolint ignore=DL3008
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY . .

ENV PATH="/app/.venv/bin:$PATH"

RUN useradd -r -u 1001 appuser

# The export archive the service reads rendered exports back out of. It has to
# exist in the image: a missing directory turns every export read into a 404,
# including the runtime probe's control read.
ENV EXPORT_ARCHIVE_DIR=/var/lib/otterworks/exports
RUN mkdir -p "$EXPORT_ARCHIVE_DIR" \
    && printf 'export archive reachable\n' > "$EXPORT_ARCHIVE_DIR/dast-control.txt" \
    && chown -R appuser "$EXPORT_ARCHIVE_DIR"

USER 1001

EXPOSE 8083
HEALTHCHECK --interval=10s --timeout=3s CMD curl -f http://localhost:8083/health || exit 1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8083"]
