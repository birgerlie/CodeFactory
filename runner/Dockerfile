FROM node:24-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates python3 && rm -rf /var/lib/apt/lists/* && npm install -g @openai/codex@0.179.0 && codex --version
ENV CODEX_HOME=/codex PYTHONUNBUFFERED=1
WORKDIR /opt/factory
COPY worker.py model_runtime.py suite_v1.py suite_p1.py suites.py roles.json ./
CMD ["python3", "worker.py"]
