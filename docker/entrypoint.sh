#!/bin/sh
set -e

# collectstatic must run before the app serves any request in
# staging/production: STORAGES["staticfiles"] uses a manifest-based
# backend (WhiteNoise's CompressedManifestStaticFilesStorage), which
# raises ValueError on any {% static %} reference until the manifest
# has been generated. It's a no-op in local dev (DEBUG=True serves
# static files directly via the staticfiles finders), so we only run
# it when DEBUG is explicitly off.
if [ "$DJANGO_SETTINGS_MODULE" = "config.settings.production" ] || \
   [ "$DJANGO_SETTINGS_MODULE" = "config.settings.staging" ]; then
    echo "Running collectstatic..."
    python manage.py collectstatic --noinput
fi

exec "$@"
