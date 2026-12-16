# الأنظمة السعودية: the site + the public MCP endpoint in one container.
# Production mode (default EMBED_DATA=0): fast tiny image that bootstraps saudi-laws.db from Cloudflare R2 (SAUDI_LAWS_DB_URL) at startup.
# Self-contained mode (EMBED_DATA=1): builds saudi-laws.db from data/ at image build time.
FROM python:3.13-slim
WORKDIR /app
ARG EMBED_DATA=0
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SAUDI_LAWS_DB=/app/build/saudi-laws.db \
    SAUDI_LAWS_INBOX=/var/inbox
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY deploy/entrypoint.sh ./deploy/entrypoint.sh
RUN pip install --no-cache-dir . && \
    sed -i 's/\r$//' /app/deploy/entrypoint.sh && \
    chmod +x /app/deploy/entrypoint.sh
# Optional embedded build when EMBED_DATA=1 (for standalone local Docker without R2)
COPY data ./data
RUN if [ "$EMBED_DATA" = "1" ]; then \
      saudi-laws build && python -m saudi_laws.quality /app/build/saudi-laws.db; \
    fi && rm -rf data
EXPOSE 8000
CMD ["/app/deploy/entrypoint.sh"]
