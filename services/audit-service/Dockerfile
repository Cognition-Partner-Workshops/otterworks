FROM mcr.microsoft.com/dotnet/sdk:10.0-noble@sha256:8c6edfb26c85153f236d26efebd9ad349aec403583f343f201ee67838b23658d AS build

WORKDIR /src
COPY AuditService.csproj ./
RUN dotnet restore

COPY . .
RUN dotnet publish --no-restore -c Release -o /out

# Db2's native CLI driver requires glibc and libxml2. The base includes ICU.
FROM mcr.microsoft.com/dotnet/aspnet:10.0-noble@sha256:aac50ceef10391e78a899e3d2ccd00bbafa2dcb56ccf4586cbccf00edb84fc21
RUN apt-get update \
    && apt-get install -y --no-install-recommends 'curl=8.5.0-*' 'libxml2=2.9.14+dfsg-*' \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /out
COPY --from=build /out/ ./
ENV LD_LIBRARY_PATH=/out/clidriver/lib \
    ASPNETCORE_URLS=http://+:8090

USER 1654:1654
EXPOSE 8090
HEALTHCHECK --interval=10s --timeout=3s CMD ["curl", "-f", "http://localhost:8090/health"]
ENTRYPOINT ["dotnet", "AuditService.dll"]
