# Legally on Track application image: the Python standard-library server, which also serves the static frontend (site/).
# Build from the repository root:  docker build -f deploy/Dockerfile -t legalops-app .
FROM python:3.14-slim
RUN useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin app \
 && mkdir -p /data && chown app:app /data && chmod 0700 /data
WORKDIR /app
COPY server server
COPY src src
COPY site site
COPY db db
COPY data data
ENV LOT_DB=/data/legalops.db LOT_HOST=0.0.0.0 LOT_PORT=4180 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER app
VOLUME ["/data"]
EXPOSE 4180
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:4180/api/health', timeout=4)"]
CMD ["python3", "-m", "server"]
