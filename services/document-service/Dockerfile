FROM docker.io/library/python:3.12-slim@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1 AS builder

WORKDIR /app
RUN pip install --no-cache-dir poetry==1.8.2
COPY pyproject.toml poetry.lock ./
RUN poetry config virtualenvs.in-project true && poetry install --no-root --no-dev

FROM docker.io/library/python:3.12-slim@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        apt=3.0.4 \
        libapt-pkg7.0=3.0.4 \
        libzstd1=1.5.7+dfsg-1+deb13u1 \
        zlib1g=1:1.3.dfsg+really1.3.1-1+deb13u1 \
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
HEALTHCHECK --interval=10s --timeout=3s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8083/health', timeout=2).close()"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8083"]
