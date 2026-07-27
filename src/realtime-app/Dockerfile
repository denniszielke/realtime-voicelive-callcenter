# Build from the REPO ROOT so this image can also COPY src/shared, e.g.:
#   docker build -f src/realtime-app/Dockerfile -t realtime-app .
FROM python:3.13-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY src/realtime-app/requirements.txt ./src/realtime-app/requirements.txt
RUN pip install --no-cache-dir -r src/realtime-app/requirements.txt

COPY src/shared ./src/shared
COPY src/realtime-app ./src/realtime-app

EXPOSE 8080
CMD ["python", "src/realtime-app/main.py"]
