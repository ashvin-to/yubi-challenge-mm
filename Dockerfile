FROM python:3.12-slim@sha256:REPLACE_WITH_PINNED_DIGEST
WORKDIR /app
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY src ./src
ENV PYTHONPATH=/app/src
CMD ["python", "-m", "mm.demo"]
