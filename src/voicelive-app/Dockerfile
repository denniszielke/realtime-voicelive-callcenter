# Build from the REPO ROOT so this image can also COPY src/shared, e.g.:
#   docker build -f src/voicelive-app/Dockerfile -t voicelive-app .
FROM python:3.13-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY src/voicelive-app/requirements.txt ./src/voicelive-app/requirements.txt
RUN pip install --no-cache-dir -r src/voicelive-app/requirements.txt

COPY src/shared ./src/shared
COPY src/voicelive-app ./src/voicelive-app

EXPOSE 8080
CMD ["python", "src/voicelive-app/main.py"]
