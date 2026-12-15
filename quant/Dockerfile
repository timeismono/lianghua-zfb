ARG PY
FROM python:${PY}-slim
ARG MODEL
WORKDIR /worker
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HOME=/tmp/hf HOME=/tmp OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MODEL=${MODEL}
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY ${MODEL}.lock /tmp/deps.lock
RUN if [ "$MODEL" = chronos ]; then export PIP_EXTRA_INDEX_URL=https://download.pytorch.org/whl/cpu; fi && pip install --no-cache-dir --require-hashes -r /tmp/deps.lock && pip check
COPY *.py ./
USER 65532:65532
CMD ["python","server.py"]
