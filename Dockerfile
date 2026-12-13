FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install --no-cache-dir .

EXPOSE 8765

# The container binds 0.0.0.0 internally; publish to loopback on the host:
#   docker run --rm -p 127.0.0.1:8765:8765 hl7-fhir-bridge
CMD ["hl7-fhir-console", "--host", "0.0.0.0", "--no-browser"]
