FROM docker.io/library/ruby:3.3.14-alpine3.23@sha256:8e77d41c5e924766468c4f61be7d162c1c4ea07d08e4e5cf6f5883bd404aed41 AS builder

# hadolint ignore=DL3018
RUN apk add --no-cache build-base postgresql-dev yaml-dev
WORKDIR /app
COPY Gemfile Gemfile.lock ./
RUN bundle config set --local without 'test development' \
 && bundle install \
 && rm -rf /usr/local/bundle/cache

FROM docker.io/library/ruby:3.3.14-alpine3.23@sha256:8e77d41c5e924766468c4f61be7d162c1c4ea07d08e4e5cf6f5883bd404aed41

# hadolint ignore=DL3018
RUN apk upgrade --no-cache && apk add --no-cache libpq curl tzdata
WORKDIR /app
COPY --from=builder /usr/local/bundle /usr/local/bundle
COPY . .

RUN addgroup -S -g 1001 appuser \
 && adduser -S -D -H -u 1001 -G appuser appuser \
 && mkdir -p /app/tmp/pids /app/tmp/cache /app/log \
 && chown -R 1001:1001 /app/tmp /app/log
USER 1001

EXPOSE 8089
HEALTHCHECK --interval=15s --timeout=5s CMD curl -f http://localhost:8089/health || exit 1
CMD ["sh", "-c", "bundle exec rails db:migrate; bundle exec rails server -b 0.0.0.0 -p 8089"]
