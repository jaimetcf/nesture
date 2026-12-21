#!/bin/bash

python manage.py migrate

gunicorn nesture.wsgi:application --timeout 30 --log-file -