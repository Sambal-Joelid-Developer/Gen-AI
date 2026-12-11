FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 1000 user
WORKDIR /code
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=user app ./app
COPY --chown=user models ./models
COPY --chown=user knowledge ./knowledge
RUN test -f models/meta.json && [ "$(find models -name '*.joblib' -size +100k | wc -l)" -ge 5 ] || { echo "ERROR: model tidak lengkap atau berupa penunjuk Git LFS"; exit 1; }
ENV CERVINO_MODEL_DIR=/code/models
ENV KNOWLEDGE_DIR=/code/knowledge
USER user
EXPOSE 7860
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860}"]