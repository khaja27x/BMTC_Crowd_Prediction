# Build the local read-only SQLite catalog from the committed BMTC GTFS feed.
FROM python:3.11-slim AS gtfs-build
WORKDIR /build
COPY scripts/process_gtfs.py ./scripts/process_gtfs.py
COPY scratch/route_feed_compare/bmtc.zip /tmp/bmtc.zip
RUN mkdir -p /build/data/raw/bmtc_gtfs \
    && python -c "from zipfile import ZipFile; ZipFile('/tmp/bmtc.zip').extractall('/build/data/raw/bmtc_gtfs')"
ENV BMTC_GTFS_RAW_DIR=/build/data/raw/bmtc_gtfs
ENV BMTC_PROCESSED_DIR=/build/data/processed
RUN python scripts/process_gtfs.py

FROM python:3.11-slim AS api
WORKDIR /app
COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./backend
COPY --from=gtfs-build /build/data/processed/bmtc_gtfs.db ./data/processed/bmtc_gtfs.db
ENV BMTC_DB_PATH=/app/data/processed/bmtc_gtfs.db
EXPOSE 8000
CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
