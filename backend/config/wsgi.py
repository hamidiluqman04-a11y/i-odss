"""
WSGI config for config project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/
"""

import logging
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = get_wsgi_application()
app = application

if os.environ.get("VERCEL") == "1" or os.environ.get("VERCEL_ENV"):
    if os.environ.get("VERCEL_AUTO_MIGRATE", "true").lower() == "true":
        try:
            from django.core.management import call_command

            call_command("migrate", interactive=False, verbosity=0)
            if os.environ.get("DEMO_USER_EMAIL") and os.environ.get("DEMO_USER_PASSWORD"):
                call_command("create_demo_user", verbosity=0)
        except Exception as exc:  # pragma: no cover - build-time or cold-start DB may not be ready
            logging.getLogger(__name__).warning("Vercel cold-start migrate skipped: %s", exc)
