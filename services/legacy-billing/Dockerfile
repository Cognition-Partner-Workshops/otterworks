FROM python:3.12.16-slim
RUN apt-get update \
    && apt-get install -y --only-upgrade libc-bin libc6 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ .
RUN useradd --system --uid 1001 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8096
CMD ["gunicorn", "--bind", "0.0.0.0:8096", "app:app"]
