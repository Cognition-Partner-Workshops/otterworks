FROM mirror.gcr.io/library/ruby:3.1

RUN apt-get update && apt-get install -y build-essential libpq-dev libyaml-dev curl && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY . .
RUN bundle config set --local without 'test development' && bundle install

RUN mkdir -p /app/tmp/pids /app/tmp/cache /app/log

EXPOSE 8089
HEALTHCHECK --interval=15s --timeout=5s CMD curl -f http://localhost:8089/health || exit 1
CMD ["sh", "-c", "bundle exec rails db:migrate; bundle exec rails server -b 0.0.0.0 -p 8089"]
