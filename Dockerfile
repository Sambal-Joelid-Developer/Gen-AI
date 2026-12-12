FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 1000 user
WORKDIR /code
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/home/user
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=user app ./app
COPY --chown=user models ./models
COPY --chown=user knowledge ./knowledge
COPY --chown=user scripts/validate_package.py scripts/smoke_test.py ./scripts/
RUN python scripts/validate_package.py
ENV CERVINO_MODEL_DIR=/code/models
ENV KNOWLEDGE_DIR=/code/knowledge
USER user
EXPOSE 7860
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
