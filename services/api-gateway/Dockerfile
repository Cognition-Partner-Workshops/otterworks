FROM docker.io/library/golang:1.27.4-alpine3.24@sha256:70bd7ddea8b6cbe5d6943cde279d6b67feb10cc924fb9100d1d8757c1575b280 AS builder

WORKDIR /app
COPY go.mod go.sum ./
RUN go mod download

COPY . .
RUN CGO_ENABLED=0 GOOS=linux go build -o /bin/server ./cmd/server

# BusyBox wget (base image) serves the HEALTHCHECK; ca-certificates-bundle is in the base image.
# apk upgrade picks up Alpine 3.24 security fixes published after the base image was built.
FROM docker.io/library/alpine:3.24.4@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf
RUN apk upgrade --no-cache
WORKDIR /app
COPY --from=builder --chown=10001:10001 /bin/server /app/server

USER 10001:10001

EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s CMD wget --spider -q http://localhost:8080/health || exit 1
ENTRYPOINT ["/app/server"]
