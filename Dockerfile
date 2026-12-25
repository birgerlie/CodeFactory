FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.9.18 /uv /usr/local/bin/uv
WORKDIR /app
COPY uv.lock pyproject.toml ./
RUN uv sync --frozen --no-dev
COPY *.py pilot_release.json voice.js service.schema.json ./
COPY services ./services
COPY benchmarks ./benchmarks
COPY skills ./skills
COPY runner/model_runtime.py runner/suite_v1.py runner/suite_p1.py runner/suites.py ./runner/
ENV FACTORY_HOME=/data PORT=8080
CMD ["sh","-c","umask 077; exec .venv/bin/uvicorn web:app --host 0.0.0.0 --port $PORT --no-access-log"]
