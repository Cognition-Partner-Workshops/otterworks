FROM mcr.microsoft.com/dotnet/sdk:10.0-noble@sha256:cf3f65c82e25016f002204a1940137934f5a368b4fa7084b6b744b08a4832eff AS builder

WORKDIR /app
COPY *.csproj ./
RUN dotnet restore

COPY . .
RUN dotnet publish -c Release -o /out

# glibc-based runtime: the IBM Db2 .NET provider (Net.IBM.Data.Db2-lnx) ships native
# libraries that do not load on musl/Alpine.
FROM mcr.microsoft.com/dotnet/aspnet:10.0-noble@sha256:446dbac5f41166b69462c29c109999b5bfc893993c4fe112cfe4a25e953272c5
# hadolint ignore=DL3008
RUN apt-get update && apt-get install -y --no-install-recommends curl libxml2 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=builder /out .
ENV LD_LIBRARY_PATH=/app/clidriver/lib

RUN useradd -u 1001 -m appuser \
    && mkdir -p /app/clidriver/cfg /app/clidriver/db2dump \
    && chown -R 1001:1001 /app/clidriver/cfg /app/clidriver/db2dump
USER 1001

EXPOSE 8090
HEALTHCHECK --interval=10s --timeout=3s CMD curl -f http://localhost:8090/health || exit 1
ENTRYPOINT ["dotnet", "AuditService.dll"]
