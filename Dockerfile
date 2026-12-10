FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements-api.txt .
RUN pip install -r requirements-api.txt
COPY backend ./backend
COPY genbi ./genbi
COPY pipelines ./pipelines
COPY etl ./etl
COPY prepro.py Segmentasi_pembeli1.pkl Segmentasi_pembeli22.pkl ./
RUN useradd -m app && mkdir -p data/artifacts && chown -R app /app
USER app
# Single worker: data and live-link caches live in process memory.
CMD ["sh", "-c", "uvicorn backend.app:app --host 0.0.0.0 --port ${PORT:-8000}"]
