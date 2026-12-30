FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1

WORKDIR /app
COPY setup.py README.md LICENSE /app/
COPY src /app/src
RUN pip install --no-cache-dir --root-user-action=ignore . && rm -rf /app
WORKDIR /data
