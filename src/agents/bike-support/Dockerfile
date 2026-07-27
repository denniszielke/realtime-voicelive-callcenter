# Built with `az acr build` (not an Azure Container App -- see README.md and
# scripts/deploy_hosted_agent.py). Build from the REPO ROOT so this image can
# also COPY src/shared, e.g.:
#   az acr build --registry <acr-name> --image bike-support-agent:latest \
#     --file src/agents/bike-support/Dockerfile .
FROM python:3.13-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8088

COPY src/agents/bike-support/requirements.txt ./src/agents/bike-support/requirements.txt
RUN pip install --no-cache-dir -r src/agents/bike-support/requirements.txt

COPY src/shared ./src/shared
COPY src/agents/bike-support ./src/agents/bike-support

EXPOSE 8088
CMD ["python", "src/agents/bike-support/agent.py"]
