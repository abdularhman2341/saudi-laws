# الأنظمة السعودية: the site + the public MCP endpoint in one container.
# The SQLite store is built from data/ at image build time, so every deploy carries the data of its commit.
FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SAUDI_LAWS_DB=/app/build/saudi-laws.db SAUDI_LAWS_INBOX=/var/inbox
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir .
COPY data ./data
# The quality scan is done here once, so the server binds its port within seconds of starting.
RUN saudi-laws build && python -m saudi_laws.quality /app/build/saudi-laws.db && rm -rf data
EXPOSE 8000
# Render tells the service which port to use in $PORT (10000 by default) and scans for it at start; 8000 is the local fallback.
CMD ["sh", "-c", "exec saudi-laws-web --port ${PORT:-8000}"]
