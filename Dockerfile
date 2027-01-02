FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    BIODBCORE_DATA_DIR=/data

RUN apt-get update \
    && apt-get install -y --no-install-recommends ncbi-blast+ \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY setup.py pyproject.toml README.md LICENSE /app/
COPY src /app/src
RUN pip install --no-cache-dir --root-user-action=ignore . && rm -rf /app
WORKDIR /data
ENTRYPOINT ["biodbcore"]
