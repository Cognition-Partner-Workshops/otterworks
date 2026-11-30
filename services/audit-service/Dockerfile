FROM mcr.microsoft.com/dotnet/sdk:10.0-noble@sha256:8c6edfb26c85153f236d26efebd9ad349aec403583f343f201ee67838b23658d AS builder

WORKDIR /app
COPY *.csproj ./
RUN dotnet restore

COPY . .
RUN dotnet publish --no-restore -c Release -o /out

# The IBM Db2 provider ships native libraries that require glibc.
FROM mcr.microsoft.com/dotnet/aspnet:10.0-noble@sha256:aac50ceef10391e78a899e3d2ccd00bbafa2dcb56ccf4586cbccf00edb84fc21
RUN apt-get update && apt-get install -y --no-install-recommends curl libxml2 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /out
COPY --from=builder /out .
ENV LD_LIBRARY_PATH=/out/clidriver/lib \
    ASPNETCORE_URLS=http://+:8090

USER 1654

EXPOSE 8090
HEALTHCHECK --interval=10s --timeout=3s CMD curl -f http://localhost:8090/health || exit 1
ENTRYPOINT ["dotnet", "AuditService.dll"]
