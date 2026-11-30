#!/bin/bash

source .venv/bin/activate

echo "Waiting for postgres..."

while ! nc -z $SQL_HOST $SQL_PORT; do
  sleep 0.1
done

echo "PostgreSQL started"

python manage.py migrate
mkdir /var/tmp/static/
mkdir /var/tmp/media/
python manage.py collectstatic --no-input
python manage.py loaddata init
supervisord
gunicorn core.wsgi:application --bind '0.0.0.0:8000'
# daphne -b 0.0.0.0 -p 8000 core.asgi:application
exec "$@"