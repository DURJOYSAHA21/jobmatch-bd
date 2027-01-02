# API and worker image. Built for the Oracle Always Free Arm VM
# (linux/arm64), and works on x86 too.
FROM python:3.11-slim

WORKDIR /app

# gcc: fallback for any dependency without a prebuilt wheel on this platform
RUN apt-get update && \
    apt-get install -y --no-install-recommends gcc && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Bake the embedding model into the image, so containers never download it
# at runtime (faster starts, and no dependency on Hugging Face being up).
ENV FASTEMBED_CACHE_PATH=/opt/fastembed \
    PYTHONUNBUFFERED=1
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('sentence-transformers/all-MiniLM-L6-v2')"

COPY . .
RUN chmod +x docker-entrypoint.sh && \
    useradd --system --no-create-home app && \
    chown -R app /opt/fastembed
USER app

EXPOSE 8000
ENTRYPOINT ["./docker-entrypoint.sh"]
# PORT and WEB_CONCURRENCY: Render sets PORT and needs 1 worker in 512 MB
# (render.yaml); docker-compose leaves both unset (port 8000, 2 workers).
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers ${WEB_CONCURRENCY:-2} --proxy-headers --forwarded-allow-ips ${FORWARDED_ALLOW_IPS:-127.0.0.1}"]
