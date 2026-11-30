FROM docker.io/library/ruby:3.3-slim-trixie@sha256:cda9dadf8f3f78c2e0021dc2932170ddf461ff1269ab96e0f931320a315c7b7c AS builder

RUN apt-get update && apt-get install -y --no-install-recommends build-essential libpq-dev libyaml-dev && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY Gemfile Gemfile.lock ./
RUN BUNDLE_FROZEN=true BUNDLE_WITHOUT=development:test bundle install \
    && rm -rf /usr/local/bundle/cache

FROM docker.io/library/ruby:3.3-slim-trixie@sha256:cda9dadf8f3f78c2e0021dc2932170ddf461ff1269ab96e0f931320a315c7b7c

RUN apt-get update && apt-get install -y --no-install-recommends libpq5 curl libzstd1 && rm -rf /var/lib/apt/lists/*
ENV BUNDLE_FROZEN=true BUNDLE_WITHOUT=development:test
WORKDIR /app
COPY --from=builder /usr/local/bundle /usr/local/bundle
COPY . .

RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home app \
    && mkdir -p /app/tmp/pids /app/tmp/cache /app/log \
    && chown -R 10001:10001 /app/tmp /app/log \
    && chown 10001:10001 /app/db/schema.rb
USER 10001:10001

EXPOSE 8089
HEALTHCHECK --interval=15s --timeout=5s CMD curl -f http://localhost:8089/health || exit 1
CMD ["sh", "-c", "bundle exec rails db:migrate; bundle exec rails server -b 0.0.0.0 -p 8089"]
