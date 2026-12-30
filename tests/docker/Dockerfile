ARG PYTHON_VERSION=3.12
FROM python:${PYTHON_VERSION}-slim
RUN pip install --no-cache-dir "setuptools>=69" wheel "pytest>=8" "requests>=2.32" "filelock>=3.13"
COPY run-tests /usr/local/bin/run-tests
ENTRYPOINT ["run-tests"]
