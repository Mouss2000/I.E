"""Compose one-shot initialization for the real application (database gestion_labo). Safe to rerun."""
import os

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'cabinet_backend.settings')
import django
django.setup()

from django.conf import settings
from django.core.management import call_command

if settings.CABINET_SIMULATION or settings.DATABASES['default']['NAME'] != 'gestion_labo':
    raise SystemExit('Production bootstrap requires CABINET_SIMULATION=0 and the gestion_labo database.')

call_command('migrate_schemas', shared=True, interactive=False)
call_command('migrate_schemas', tenant=True, interactive=False)
call_command('seed_production')
