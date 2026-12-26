FROM mcr.microsoft.com/dotnet/sdk:10.0 AS build
WORKDIR /src

COPY N2Sql.Api/N2Sql.Api.csproj N2Sql.Api/
RUN dotnet restore N2Sql.Api/N2Sql.Api.csproj

COPY N2Sql.Api/ N2Sql.Api/
RUN dotnet publish N2Sql.Api/N2Sql.Api.csproj -c Release -o /app/publish --no-restore

FROM mcr.microsoft.com/dotnet/aspnet:10.0 AS runtime
WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /data \
    && chown -R app:app /data /app

COPY --from=build --chown=app:app /app/publish ./

USER app

ENV ASPNETCORE_URLS=http://+:5050
EXPOSE 5050

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
  CMD curl -fsS http://127.0.0.1:5050/healthz || exit 1

ENTRYPOINT ["dotnet", "N2Sql.Api.dll"]
