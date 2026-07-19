"""
WSGI entry point, served by Gunicorn in staging/production
(see docker/Dockerfile and docker-compose.yml).
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

application = get_wsgi_application()
