# ---- 1. build the React front end
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# ---- 2. Python API that also serves the built front end
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080 HF_HOME=/app/.cache/hf
WORKDIR /app
COPY requirements-serve.txt .
RUN pip install --no-cache-dir -r requirements-serve.txt
# Bake the small embedding model into the image so the server never downloads it at runtime
ARG LOCAL_EMBED_MODEL=minishlab/potion-retrieval-32M
RUN python -c "from model2vec import StaticModel; StaticModel.from_pretrained('${LOCAL_EMBED_MODEL}', force_download=False)"
ENV HF_HUB_OFFLINE=1
COPY unibot/ unibot/
COPY api/ api/
COPY scope.yaml .
COPY data/index/ data/index/
COPY --from=web /web/dist web/dist
RUN useradd -m appuser && chown -R appuser /app
USER appuser
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8080\")}/api/health')"
CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
