FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

# Microsoft ODBC Driver 17 for SQL Server, required by aioodbc/pyodbc.
# This pulls in unixODBC as a dependency. Match the driver version to the one
# referenced in your connection string.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates gnupg \
    && curl -sSL -O https://packages.microsoft.com/config/debian/12/packages-microsoft-prod.deb \
    && dpkg -i packages-microsoft-prod.deb \
    && rm packages-microsoft-prod.deb \
    && apt-get update \
    && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql17 \
    && apt-get purge -y --auto-remove curl gnupg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml ./
COPY src ./src

RUN pip install --no-cache-dir .

RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8080

CMD ["template-mcp", "--transport", "http"]

# Serve under a path prefix by setting MCP_BASE_PATH (e.g. /crm-mcp) when a
# reverse proxy or API gateway forwards the prefix instead of stripping it.

