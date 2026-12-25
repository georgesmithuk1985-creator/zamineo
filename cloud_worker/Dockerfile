# Build in the main folder of the project:
#   docker build -f cloud_worker/Dockerfile -t printivo-worker .
#   docker run --gpus all -p 8765:8765 -e PRINTIVO_WORKER_TOKEN=... printivo-worker
FROM python:3.13-slim-trixie

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY cloud_worker/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src
COPY cloud_worker ./cloud_worker
COPY models/rvm/rvm_resnet50_fp32.onnx ./models/rvm/

RUN useradd --create-home worker && mkdir /data && chown worker /data
USER worker
ENV PYTHONPATH=/app/src PYTHONUNBUFFERED=1 PRINTIVO_MODELS=/app/models PRINTIVO_WORKER_DIR=/data

EXPOSE 8765
HEALTHCHECK CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8765/healthz', timeout=5)"
# HTTPS is added by the rental company's address or by a tunnel, see README.md
CMD ["python", "-m", "cloud_worker.server", "--host", "0.0.0.0", "--port", "8765"]
