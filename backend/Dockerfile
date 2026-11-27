# --- Stockfish από τον επίσημο κώδικα (τελευταία έκδοση: άλλαξε το STOCKFISH_TAG) ---
FROM debian:bookworm-slim AS stockfish
ARG STOCKFISH_TAG=sf_19
# x86-64-avx2 για τους περισσότερους επεξεργαστές μετά το 2015. Για παλαιότερους: x86-64-sse41-popcnt
ARG STOCKFISH_ARCH=x86-64-avx2
RUN apt-get update && apt-get install -y --no-install-recommends git make g++ curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*
RUN set -e; \
    if git clone --depth 1 --branch "$STOCKFISH_TAG" https://github.com/official-stockfish/Stockfish.git /sf \
       && cd /sf/src && make -j"$(nproc)" build ARCH="$STOCKFISH_ARCH"; then \
        cp /sf/src/stockfish /stockfish; \
    else \
        echo "Source build failed, falling back to the Debian package"; \
        apt-get update && apt-get install -y --no-install-recommends stockfish && cp /usr/games/stockfish /stockfish; \
    fi; \
    /stockfish quit

# --- Εφαρμογή ---
FROM python:3.13-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends libstdc++6 && rm -rf /var/lib/apt/lists/*
COPY --from=stockfish /stockfish /usr/local/bin/stockfish
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
ENV DATA_DIR=/data \
    STOCKFISH_PATH=/usr/local/bin/stockfish \
    PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*"]
