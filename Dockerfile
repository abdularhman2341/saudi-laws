# الأنظمة السعودية: the site + the public MCP endpoint in one container.
# The SQLite store is built from data/ at image build time, so every deploy carries the data of its commit.
FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SAUDI_LAWS_DB=/app/build/saudi-laws.db SAUDI_LAWS_INBOX=/var/inbox
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir .
COPY data ./data
RUN saudi-laws build && rm -rf data
EXPOSE 8000
CMD ["saudi-laws-web", "--port", "8000"]
