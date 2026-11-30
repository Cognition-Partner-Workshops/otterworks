FROM mcr.microsoft.com/dotnet/sdk:6.0-jammy

WORKDIR /app
COPY *.csproj ./
RUN dotnet restore

COPY . .
RUN dotnet publish -c Release -o /out

RUN apt-get update && apt-get install -y --no-install-recommends curl libxml2 libicu70 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /out
ENV LD_LIBRARY_PATH=/out/clidriver/lib \
    ASPNETCORE_URLS=http://+:8090

RUN useradd -u 1001 -m appuser
USER appuser

EXPOSE 8090
HEALTHCHECK --interval=10s --timeout=3s CMD curl -f http://localhost:8090/health || exit 1
ENTRYPOINT ["dotnet", "AuditService.dll"]
