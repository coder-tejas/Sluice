FROM ghcr.io/ggml-org/llama.cpp:server

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LD_LIBRARY_PATH=/app \
    PATH=/app:$PATH

RUN apt-get update && \
    apt-get install -y --no-install-recommends python3-pip && \
    rm -rf /var/lib/apt/lists/*

COPY pyproject.toml /src/pyproject.toml
COPY src /src/src
RUN python3 -m pip install --break-system-packages --no-cache-dir /src

RUN mkdir -p /var/cache/sluice/models && \
    useradd --system --create-home --uid 10001 worker && \
    chown -R worker:worker /var/cache/sluice
USER worker

EXPOSE 8090
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8090/health')" || exit 1

ENTRYPOINT []
CMD ["python3", "-m", "sluice_worker.main"]
