FROM node:24-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates python3 git && rm -rf /var/lib/apt/lists/* && npm install -g @anthropic-ai/claude-code@2.1.358 && claude --version
ENV CLAUDE_CONFIG_DIR=/claude DISABLE_AUTOUPDATER=1 PYTHONUNBUFFERED=1
WORKDIR /opt/factory
COPY worker.py claude_worker.py model_runtime.py suite_v1.py suite_p1.py suites.py roles.json ./
CMD ["python3", "claude_worker.py"]
