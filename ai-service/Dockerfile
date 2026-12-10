FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY model/disease_model.tflite model/labels.json model/metrics.json ./model/
COPY samples ./samples

EXPOSE 8002
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8002/health', timeout=4).status==200 else 1)"

# 0.0.0.0 so phones on the same Wi-Fi can reach it.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8002"]
