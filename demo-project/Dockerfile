# Multi-stage build for the demo Flask service.
FROM python:3.12-slim AS builder

WORKDIR /build
COPY app/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim

WORKDIR /app
COPY --from=builder /install /usr/local
COPY app/ .

ARG VERSION=dev
ENV VERSION=${VERSION}

EXPOSE 8080

# gunicorn would be the production choice; flask's server keeps the demo minimal.
CMD ["python", "main.py"]
