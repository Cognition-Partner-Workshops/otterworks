FROM mirror.gcr.io/library/ruby:3.4-slim-trixie@sha256:d1495ff8630c2f86d61f9bda1b8951851f90274aa840c7e62e97876f7c4b3130 AS builder

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential=12.* libpq-dev=17.* libyaml-dev=0.2.* \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY Gemfile Gemfile.lock ./
RUN bundle config set --local without 'test development' \
    && bundle config set --local frozen true \
    && bundle install

FROM mirror.gcr.io/library/ruby:3.4-slim-trixie@sha256:d1495ff8630c2f86d61f9bda1b8951851f90274aa840c7e62e97876f7c4b3130

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl=8.* libpq5=17.* libzstd1=1.5.7+dfsg-1+deb13u* \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=builder /usr/local/bundle /usr/local/bundle
COPY . .

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --create-home app \
    && mkdir -p tmp/pids tmp/cache log \
    && chown -R 10001:10001 tmp log \
    && chown 10001:10001 db/schema.rb
USER 10001:10001

EXPOSE 8089
HEALTHCHECK --interval=15s --timeout=5s CMD curl -f http://localhost:8089/health || exit 1
CMD ["sh", "-c", "bundle exec rails db:migrate; bundle exec rails server -b 0.0.0.0 -p 8089"]
