ARG PYTHON_VERSION=3.12
FROM python:${PYTHON_VERSION}-slim
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends ncbi-blast+ && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir "setuptools>=77" wheel "pytest>=8" "requests>=2.32" "filelock>=3.13" "mcp>=2.4.1,<3"
ARG TOOLUNIVERSE_VERSION=""
RUN if [ -n "$TOOLUNIVERSE_VERSION" ]; then pip install --no-cache-dir --root-user-action=ignore "tooluniverse==$TOOLUNIVERSE_VERSION"; fi
COPY run-tests /usr/local/bin/run-tests
ENTRYPOINT ["run-tests"]
