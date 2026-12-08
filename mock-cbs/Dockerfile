FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY mock_cbs ./mock_cbs
RUN mkdir -p /data
ENV CBS_DATABASE_URL=sqlite:////data/cbs.db
EXPOSE 8001
CMD ["uvicorn", "mock_cbs.main:app", "--host", "0.0.0.0", "--port", "8001"]
