FROM mirror.gcr.io/library/golang:1.27-alpine3.24@sha256:70bd7ddea8b6cbe5d6943cde279d6b67feb10cc924fb9100d1d8757c1575b280 AS builder

WORKDIR /app
COPY go.mod go.sum ./
RUN go mod download

COPY . .
RUN CGO_ENABLED=0 go build -o /app/server ./cmd/server

FROM mirror.gcr.io/library/alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf
RUN apk add --no-cache libcrypto3=3.5.9-r1 libssl3=3.5.9-r1 zlib=1.4-r0
WORKDIR /app
COPY --from=builder --chown=0:0 --chmod=0555 /app/server /app/server
USER 10001:10001

EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s CMD ["busybox", "wget", "-q", "-O", "/dev/null", "http://localhost:8080/health"]
ENTRYPOINT ["/app/server"]
