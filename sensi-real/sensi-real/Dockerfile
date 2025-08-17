FROM python:3.11-slim

ENV APP_PORT=8080 \
    PYTHONUNBUFFERED=1 \
    FLASK_ENV=production \
    SECRET_KEY=change-me

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY . /app

EXPOSE 8080
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "app:app"]
