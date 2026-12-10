FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DJANGO_SETTINGS_MODULE=smartkrishok_web.settings
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY manage.py .
COPY smartkrishok_web ./smartkrishok_web
COPY portal ./portal
RUN python manage.py collectstatic --noinput
EXPOSE 8080
CMD ["gunicorn", "smartkrishok_web.wsgi:application", "--bind", "0.0.0.0:8080", "--workers", "3", "--timeout", "60", "--access-logfile", "-"]
