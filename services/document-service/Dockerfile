FROM mirror.gcr.io/library/python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS builder

WORKDIR /app
ENV POETRY_VIRTUALENVS_IN_PROJECT=true
RUN pip install --no-cache-dir poetry==1.8.2
COPY pyproject.toml poetry.lock ./
RUN poetry install --only main --no-root --no-interaction \
    && .venv/bin/python -m pip uninstall --yes pip

FROM mirror.gcr.io/library/python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

RUN apt-get update \
    && apt-get install -y --no-install-recommends libzstd1=1.5.7+dfsg-1+deb13u1 \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall --yes pip

WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH"
COPY --from=builder /app/.venv /app/.venv
COPY . .

# The export archive the service reads rendered exports back out of. It has to
# exist in the image: a missing directory turns every export read into a 404,
# including the runtime probe's control read.
ENV EXPORT_ARCHIVE_DIR=/var/lib/otterworks/exports
RUN mkdir -p "$EXPORT_ARCHIVE_DIR" \
    && printf 'export archive reachable\n' > "$EXPORT_ARCHIVE_DIR/dast-control.txt" \
    && install -d -o 10001 -g 10001 /var/log/otterworks/document-service

USER 10001:10001
EXPOSE 8083
HEALTHCHECK --interval=10s --timeout=3s CMD ["python", "-c", "import http.client, sys; conn = http.client.HTTPConnection('localhost', 8083, timeout=2); conn.request('GET', '/health'); sys.exit(int(conn.getresponse().status >= 400))"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8083"]
