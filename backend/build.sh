#!/usr/bin/env bash
# Render build script for Krikbuzz Live Django ASGI backend.
set -o errexit

pip install --upgrade pip
pip install -r requirements.txt
python manage.py collectstatic --noinput
