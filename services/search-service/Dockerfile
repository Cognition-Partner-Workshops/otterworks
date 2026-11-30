FROM mirror.gcr.io/library/python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build

WORKDIR /app
COPY requirements.txt .
RUN python -m venv --without-pip /opt/venv \
    && python -m pip --python /opt/venv install --no-cache-dir -r requirements.txt

FROM mirror.gcr.io/library/python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl=8.14.1-2+deb13u7 libzstd1=1.5.7+dfsg-1+deb13u1 \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall --yes pip \
    && groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /app --shell /usr/sbin/nologin app

ENV PATH="/opt/venv/bin:$PATH"
WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY app ./app

USER 10001:10001
EXPOSE 8087
HEALTHCHECK --interval=10s --timeout=3s CMD ["curl", "-f", "http://localhost:8087/health"]
CMD ["gunicorn", "--bind", "0.0.0.0:8087", "--workers", "2", "--threads", "4", "app.main:create_app()"]
