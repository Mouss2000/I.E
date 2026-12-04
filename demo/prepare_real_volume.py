"""Volume for the defense (owner-approved option A, 4 Dec 2026): ~1 000 cases per real laboratory.

Every case goes through the real authenticated API and workflow commands (dentist order, accept,
checks, production, QR checkout, PIN delivery, fitting), exactly like prepare_v1_history.py. Only
the clock is patched inside this process, so the history is spread over September-December.
No SQL/ORM writes on case, planning or billing rows; no billing period is closed; external
delivery stays disabled. References start with "PR" so the volume stays identifiable.
Resumable: a rerun only adds what is missing for each kind.

Stop the background planner during the run (it would plan history tasks on the real clock), then
restart it (no -v, no data loss):
  docker compose -f compose.prod.yml --env-file .env.prod stop celery_beat celery_worker
  docker exec -e GESTION_LABO_VOLUME_OK=1 -e LAB=oasis -i gestion-labo-backend-1 python - < demo/prepare_real_volume.py
  docker compose -f compose.prod.yml --env-file .env.prod start celery_worker celery_beat
Env: LAB (oasis|ainsebaa|anoual), CLOSED (default 800), OPEN (150), NEW (50), LIMIT (stop after n new cases).
"""
import io
import json
import os
import random
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone as utc
from unittest.mock import patch

PREFIX = 'PR'
LABS = {'oasis', 'ainsebaa', 'anoual'}
SHADES = ['A1', 'A2', 'A2', 'A3', 'A3', 'B1', 'B2', 'C1']
# (work type, form, materials, teeth) - all valid for the guided prescription rules.
WORK = [('Couronne', 'Anatomique', ['Zircone', 'Zircone', 'E-Max', 'Céramo-Métal', '100% Métal'], 1)] * 6 + [
    ('Bridge (élément)', 'Anatomique', ['Zircone', 'Céramo-Métal'], 3),
    ('Inlay / Onlay', 'Anatomique', ['E-Max', 'Zircone'], 1),
    ('Facette', 'Anatomique', ['E-Max'], 2),
    ('Couronne sur implant', 'Anatomique', ['Zircone', 'E-Max'], 1),
    ('Provisoire', 'Anatomique', ['Provisoire Résine'], 1),
]
TEETH = [11, 12, 13, 14, 15, 16, 21, 22, 23, 24, 25, 26, 36, 37, 46, 47]
REMARKS = ['Respecter la teinte des dents adjacentes.', 'Occlusion légère en latéralité.', 'Limite cervicale juxta-gingivale.']


def ensure_allowed(settings):
    if os.environ.get('GESTION_LABO_VOLUME_OK') != '1' or os.environ.get('LAB') not in LABS:
        raise RuntimeError('Refusé : GESTION_LABO_VOLUME_OK=1 et LAB=oasis|ainsebaa|anoual requis.')
    if settings.DATABASES['default']['NAME'] != 'gestion_labo' or settings.EXTERNAL_DELIVERY_ENABLED:
        raise RuntimeError('Refusé : base gestion_labo et envoi externe désactivé requis.')


def working_days(first, last):
    days, day = [], first
    while day <= last:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def at(day, hour, minute=0):
    # Africa/Casablanca is UTC+1 all year since 2018.
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=utc.utc) - timedelta(hours=1)


def main():
    import django
    django.setup()
    from django.conf import settings
    from django.test import override_settings
    from django.utils import timezone
    from django_tenants.utils import schema_context, tenant_context
    from django.core.files.uploadedfile import SimpleUploadedFile
    from rest_framework.test import APIClient
    from customers.models import Client, PlatformAccount
    from api.models import PartnerClinic, Prescription
    from api.case_commands import CHECKS, qr_token
    ensure_allowed(settings)
    schema = os.environ['LAB']
    targets = {'CLOSED': int(os.environ.get('CLOSED', 800)), 'OPEN': int(os.environ.get('OPEN', 150)), 'NEW': int(os.environ.get('NEW', 50))}
    limit = int(os.environ.get('LIMIT', 10 ** 9))
    settings.ALLOWED_HOSTS = ['*']
    with schema_context('public'):
        lab = Client.objects.get(schema_name=schema, is_active=True)
        manager = PlatformAccount.objects.filter(laboratory=lab, role='LAB', workstation_role='MANAGER', is_active=True).order_by('pk').first()
    client = APIClient(HTTP_HOST=f'{schema}.{settings.TENANT_DOMAIN_SUFFIX}')
    rng = random.Random(f'{schema}-20261209')
    mesh = b'solid pr\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid pr\n'
    from PIL import Image
    photo = io.BytesIO(); Image.new('RGB', (8, 8), (210, 220, 220)).save(photo, format='PNG')
    report = {'lab': schema, 'created': {'CLOSED': 0, 'OPEN': 0, 'NEW': 0}, 'late': 0, 'reworks': 0, 'stopped_at': {}}

    with tenant_context(lab), override_settings(OUTBOX_PUBLISH_ON_COMMIT=False):
        clinics = [(c.pk, PlatformAccount.objects.get(pk=c.platform_dentist_id)) for c in PartnerClinic.objects.filter(platform_dentist__isnull=False).order_by('pk')]
        existing = {kind: Prescription.objects.filter(patient_ref__startswith=f'{PREFIX}{kind[0]}').count() for kind in targets}

        def post(path, data, account=manager, expected=(200, 201, 202), multipart=False):
            client.force_authenticate(account)
            if multipart:
                response = client.post(path, data, format='multipart')
            else:
                response = client.post(path, data, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()))
            if response.status_code not in expected:
                raise RuntimeError(f'{response.status_code} {path} {str(getattr(response, "data", ""))[:300]}')
            drain()
            return response.data

        def drain():
            """Run this lab's outbox events in-process under the patched clock (as prepare_v1_history.py).

            PLANNING events only sync task statuses; the single lab replan is left to the real
            planner (Replanifier) after the run.
            """
            from celery import current_app
            from django.db import transaction
            from django.db.models import F
            from api.models import TaskOutbox
            from api.outbox import TASKS
            from api.planning import lock_planning, sync_order
            from api.planning_models import PlanningSettings
            from api.tasks import complete_event, locked_event
            pending = TaskOutbox.objects.filter(prescription__patient_ref__startswith=PREFIX, processed_at__isnull=True,
                                                failed_at__isnull=True).order_by('created_at', 'pk')
            for event_id, kind, order_id, payload in pending.values_list('pk', 'event_type', 'prescription_id', 'payload'):
                if kind == 'PLANNING' and not (payload or {}).get('scope'):
                    with transaction.atomic():
                        order = Prescription.objects.select_for_update(no_key=True).get(pk=order_id)
                        lock_planning()
                        event = locked_event(str(event_id), order_id, 'PLANNING')
                        if event.processed_at:
                            continue
                        before = list(order.planning_tasks.values_list('pk', 'status'))
                        sync_order(order)
                        if before != list(order.planning_tasks.values_list('pk', 'status')):
                            PlanningSettings.objects.filter(pk=1).update(revision=F('revision') + 1)
                        complete_event(event)
                elif kind != 'PLANNING':
                    result = current_app.tasks[TASKS[kind]].apply(args=[schema, str(order_id)], kwargs={'outbox_id': str(event_id)})
                    if result.failed():
                        raise RuntimeError(f'Événement {kind} non traité : {result.result}')

        def new_case(kind, number, created_at):
            clinic_id, dentist = rng.choice(clinics)
            work, form, materials, teeth = rng.choice(WORK)
            material, shade = rng.choice(materials), rng.choice(SHADES)
            first = rng.choice(TEETH)
            items = [{'tooth_number': tooth, 'function': work, 'form': form, 'shade': shade, 'material': material}
                     for tooth in ([first, first + 1, first + 2][:teeth] if teeth > 1 and first % 10 <= 5 else [first] * 1)]
            if work == 'Bridge (élément)' and len(items) < 2:
                items.append({**items[0], 'tooth_number': items[0]['tooth_number'] + 1})
            remarks = [{'category': 'IMPLANT', 'text': 'Straumann BLT, diamètre 4,1 mm, connexion RC.'}] if work == 'Couronne sur implant' else (
                [{'category': rng.choice(['ESTHETIQUE', 'OCCLUSION', 'PREPARATION']), 'text': rng.choice(REMARKS)}] if rng.random() < 0.3 else [])
            reference = f'{PREFIX}{kind[0]}-{created_at:%y%m%d}-{number:04d}-{uuid.uuid4().hex[:4]}'
            service = 'EXPRESS' if rng.random() < 0.15 else 'STANDARD'
            with patch('django.utils.timezone.now', return_value=created_at):
                created = post('/platform/dentist/orders/', {
                    'laboratory_id': schema, 'partner_clinic': clinic_id, 'patient_ref': reference, 'disinfected': True,
                    'impression_type': 'NUMERIQUE', 'delivery_service': service, 'clinical_items': items,
                    'dentist_remarks': remarks}, account=dentist)
            return str(created['id']), created['delivery_pin_once'], dentist, service

        def command(case, action, data=None):
            return post(f'/api/prescriptions/{case}/command/', {'action': action, 'data': {'notes': 'Volume de présentation', **(data or {})}})

        def status(case):
            return Prescription.objects.filter(pk=case).values_list('status', flat=True).get()

        def intake(case, clock, due, route):
            """Accept -> analysis -> reception -> digital check -> planning (route chosen)."""
            with patch('django.utils.timezone.now', return_value=clock):
                client.force_authenticate(manager)
                response = client.post(f'/api/prescriptions/{case}/attachments/', {'kind': 'STL', 'file': SimpleUploadedFile('PR-scan.stl', mesh)}, format='multipart')
                assert response.status_code == 201, 'STL refusé'
                command(case, 'accept')
                for _ in range(20):
                    step = status(case)
                    if step == 'ANALYSE_DEMANDE':
                        command(case, 'advance', {'analysis_validated': True})
                    elif step == 'A_CONFIRMER':
                        command(case, 'advance', {'reception_validated': True})
                    elif step == 'CONTROLE_DOSSIER':
                        command(case, 'inspection', {'stage': 'DIGITAL', 'checks': dict.fromkeys(CHECKS['DIGITAL'], True), 'advance': True})
                    elif step == 'PLANIFICATION':
                        post('/api/production-lots/', {'code': f'LOT-{case[:8]}', 'prescriptions': [case]})
                        command(case, 'advance', {'production_method': route, 'thermal_treatment': 'AUCUN', 'delivery_date': due.isoformat()})
                        return
                    else:
                        command(case, 'advance')

        def produce(case, clock, *, stop_after=None, rework=False):
            """Advance production; stop after `stop_after` steps (open cases) or until ready to ship."""
            done, reworked = 0, False
            with patch('django.utils.timezone.now', return_value=clock):
                for _ in range(40):
                    step = status(case)
                    if step == 'PRET_EXPEDITION' or (stop_after is not None and done >= stop_after):
                        return step
                    if step == 'CONTROLE_QUALITE':
                        if rework and not reworked:
                            client.force_authenticate(manager)
                            uploaded = client.post(f'/api/prescriptions/{case}/attachments/', {'kind': 'PHOTO', 'file': SimpleUploadedFile('PR-preuve.png', photo.getvalue())}, format='multipart')
                            assert uploaded.status_code == 201, 'Photo refusée'
                            command(case, 'inspection', {'stage': 'QUALITY', 'checks': {key: key != 'margins' for key in CHECKS['QUALITY']}, 'photo': uploaded.data['id']})
                            command(case, 'rework', {'origin': 'LAB', 'cause': 'Ajustage marginal insuffisant', 'corrective_action': 'Reprise de la finition et nouveau contrôle', 'restart_status': 'FINITION', 'losses': []})
                            reworked = True; report['reworks'] += 1
                        else:
                            command(case, 'inspection', {'stage': 'QUALITY', 'checks': dict.fromkeys(CHECKS['QUALITY'], True), 'advance': True})
                    else:
                        command(case, 'advance')
                    done += 1
            raise RuntimeError('Production incomplète : ' + case)

        made, started = 0, time.monotonic()

        def progress(kind):
            nonlocal made
            made += 1; report['created'][kind] += 1
            if made % 25 == 0:
                rate = (time.monotonic() - started) / made
                print(f'{schema}: {made} cas créés ({report["created"]}), {rate:.1f} s/cas', flush=True)
            return made >= limit

        today = timezone.localdate()
        # 1) History: delivered and fitted (CLOTURE), Sep 1 -> 3 days ago, ~10 % late, ~3 % rework.
        days = working_days(date(today.year, 9, 1), today - timedelta(days=3))
        for number in range(existing['CLOSED'], targets['CLOSED']):
            day = days[min(len(days) - 1, int(number * len(days) / max(1, targets['CLOSED'])))]
            created_at = at(day, rng.randint(8, 11), rng.choice([0, 15, 30, 45]))
            case, pin, dentist, service = new_case('CLOSED', number, created_at)
            due = day + timedelta(days=2 if service == 'EXPRESS' else 4)
            late = rng.random() < 0.10
            delivered = due + timedelta(days=rng.randint(1, 2)) if late else due - timedelta(days=rng.choice([0, 0, 1]))
            delivered = max(delivered, day + timedelta(days=1))
            intake(case, created_at + timedelta(minutes=40), due, 'CONVENTIONNEL')
            produce(case, at(max(day, delivered - timedelta(days=1)), 10), rework=rng.random() < 0.03)
            with patch('django.utils.timezone.now', return_value=at(max(day, delivered - timedelta(days=1)), 16)):
                command(case, 'checkout', {'qr_token': qr_token(Prescription.objects.get(pk=case))})
            with patch('django.utils.timezone.now', return_value=at(delivered, 11)):
                command(case, 'confirm-delivery', {'pin': pin})
            with patch('django.utils.timezone.now', return_value=at(delivered, 15)):
                post(f'/platform/dentist/orders/{schema}/{case}/command/', {'action': 'fitting', 'data': {'passed': True, 'notes': 'Essayage conforme'}}, account=dentist)
            report['late'] += late
            if progress('CLOSED'):
                break
        # 2) In production: created over the last 3 working days, stopped at every production stage.
        recent = working_days(today - timedelta(days=5), today)
        for number in range(existing['OPEN'], targets['OPEN'] if made < limit else 0):
            day = rng.choice(recent)
            created_at = at(day, rng.randint(8, 10), rng.choice([0, 15, 30, 45]))
            case, _, _, service = new_case('OPEN', number, created_at)
            due = day + timedelta(days=2 if service == 'EXPRESS' else 4 + rng.randint(0, 3))
            intake(case, created_at + timedelta(minutes=30), due, rng.choice(['CONVENTIONNEL', 'CONVENTIONNEL', 'CFAO']))
            try:
                step = produce(case, created_at + timedelta(hours=1), stop_after=rng.randint(0, 9))
            except RuntimeError:
                step = status(case)  # a gate that needs another actor (e.g. dentist design approval): the case waits there
            report['stopped_at'][step] = report['stopped_at'].get(step, 0) + 1
            if progress('OPEN'):
                break
        # 3) New requests today: half not yet accepted, half at the first reception steps.
        for number in range(existing['NEW'], targets['NEW'] if made < limit else 0):
            created_at = at(today, rng.randint(8, 11), rng.choice([0, 10, 20, 30, 40, 50]))
            case, _, _, _ = new_case('NEW', number, created_at)
            if number % 2:
                with patch('django.utils.timezone.now', return_value=created_at + timedelta(minutes=20)):
                    command(case, 'accept')
            if progress('NEW'):
                break
        report['seconds'] = round(time.monotonic() - started, 1)
        report['total_cases_in_lab'] = Prescription.objects.count()
    print(json.dumps({'VOLUME': report}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('Volume interrompu : ' + str(error), file=sys.stderr)
        raise SystemExit(1)
