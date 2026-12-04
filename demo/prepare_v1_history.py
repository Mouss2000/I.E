"""Synthetic history (Step 8.9f): ~40 delivered V1-HISTO cases over the two previous months.

Everything goes through the real authenticated API and workflow commands; only the clock
is patched inside this process (same technique as prepare_v1_aging.py). Two new clinics
are created; only their own past periods are closed, and payments include one bounced
cheque, so the charts show real history. Never touches SIMULATION Clinic, the current
month, MY-TEST-001, TEST-2611-01, V1 or archived cases. Prints references and counts only.

Run (owner-approved, explicit flag on the command line only). Stop the background planner first,
otherwise it re-plans history tasks on the real clock; restart it afterwards (no -v, no data loss):
  docker compose -p cabinet-virtual-lab -f compose.demo.yml stop celery_beat celery_worker
  cmd /c "docker compose -p cabinet-virtual-lab -f compose.demo.yml exec -T -e GESTION_LABO_HISTORY_OK=1 backend python - < demo\\prepare_v1_history.py"
  docker compose -p cabinet-virtual-lab -f compose.demo.yml start celery_worker celery_beat
"""
import json
import os
from pathlib import Path
import random
import sys
import uuid
from datetime import date, datetime, timedelta, timezone as utc
from unittest.mock import patch

PREFIX = 'V1-HISTO-'
CLINICS = [('V1-HISTO Cabinet Atlas', 30), ('V1-HISTO Cabinet Rif', 15)]  # (name, payment terms in days)
MATERIALS = [('Zircone', 5), ('E-Max', 4), ('Céramo-Métal', 2), ('100% Métal', 2), ('Provisoire Résine', 1)]
FUNCTIONS = ['Couronne', 'Couronne', 'Bridge (élément)', 'Inlay / Onlay', 'Facette']
SHADES = ['A1', 'A2', 'A2', 'A3', 'B1', 'B2', 'C1']
SERVICE_DAYS = {'STANDARD': 4, 'EXPRESS': 2}
TARGET = 40


def ensure_history_allowed(env=None, container=None):
    env = os.environ if env is None else env
    container = Path('/.dockerenv').is_file() if container is None else container
    if (not container or env.get('GESTION_LABO_HISTORY_OK') != '1' or env.get('CABINET_SIMULATION') != '1'
            or env.get('POSTGRES_HOST') != 'postgres' or env.get('POSTGRES_DB') != 'cabinet_demo'):
        raise RuntimeError('Historique synthétique refusé : conteneur de démonstration et GESTION_LABO_HISTORY_OK=1 requis.')


def history_window(today):
    """Working days of the two months before the current one (cases created up to the 24th of the last month)."""
    first_current = today.replace(day=1)
    last_previous = first_current - timedelta(days=1)
    first = (last_previous.replace(day=1) - timedelta(days=1)).replace(day=1)
    cutoff = last_previous.replace(day=24)
    days, day = [], first
    while day <= cutoff:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def plan_cases(today, seed=20261209):
    """Deterministic plan: created day, clinic, material, service, late/rework flags."""
    rng = random.Random(seed)
    days = history_window(today)
    chosen = sorted(rng.sample(days, min(TARGET, len(days))))
    materials = [name for name, weight in MATERIALS for _ in range(weight)]
    late = set(rng.sample(range(len(chosen)), max(1, round(len(chosen) * 0.15))))
    rework = set(rng.sample(sorted(set(range(len(chosen))) - late), 3))
    plan = []
    for index, created in enumerate(chosen):
        service = 'EXPRESS' if rng.random() < 0.2 else 'STANDARD'
        teeth = [11] if rng.random() < 0.7 else [11, 21]
        plan.append({'index': index, 'created': created, 'clinic': 0 if rng.random() < 0.6 else 1,
                     'material': rng.choice(materials), 'function': rng.choice(FUNCTIONS), 'shade': rng.choice(SHADES),
                     'service': service, 'teeth': teeth, 'late': index in late, 'rework': index in rework})
    return plan


def at(day, hour, minute=0):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=utc.utc)


def main():
    ensure_history_allowed()
    import django
    django.setup()
    from django.conf import settings
    from django.test import override_settings
    from django.utils import timezone
    from django_tenants.utils import schema_context, tenant_context
    from django.core.files.uploadedfile import SimpleUploadedFile
    from rest_framework.test import APIClient
    from customers.models import Client, PlatformAccount
    from api.models import Prescription
    from api.case_commands import CHECKS, qr_token
    assert settings.CABINET_SIMULATION and not settings.EXTERNAL_DELIVERY_ENABLED
    assert settings.DATABASES['default']['NAME'] == 'cabinet_demo' and settings.DATABASES['default']['HOST'] == 'postgres'
    with schema_context('public'):
        lab = Client.objects.get(schema_name='simlab', is_active=True)
        manager = PlatformAccount.objects.get(laboratory=lab, name='Demo Manager', is_active=True)
        dentist = PlatformAccount.objects.get(name='Demo Dentist', role='DENTIST', is_active=True)
    client = APIClient(HTTP_HOST='simlab.localhost')
    report = {'cases': 0, 'late': 0, 'reworks': 0, 'invoices': [], 'payments': 0, 'reversals': 0, 'clinics': []}
    with tenant_context(lab), override_settings(OUTBOX_PUBLISH_ON_COMMIT=False):
        if Prescription.objects.filter(patient_ref__startswith=PREFIX).exists():
            print(json.dumps({'V1_HISTORY': 'déjà présent, aucune modification'}, ensure_ascii=False))
            return
        today = timezone.localdate()
        plan = plan_cases(today)
        tag = uuid.uuid4().hex[:6]

        def post(path, data, account=manager, expected=(200, 201, 202)):
            client.force_authenticate(account)
            response = client.post(path, data, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()))
            if response.status_code not in expected:
                raise RuntimeError(f'Action refusée {response.status_code} : {path} {str(getattr(response, "data", ""))[:200]}')
            drain()
            return response.data

        def drain():
            """Process this script's outbox events in-process, under the patched clock.

            celery_beat would otherwise republish them and celery_worker would run them on the
            real clock, giving historical tasks slots "today" (seen on 27 Nov). PLANNING only
            syncs task statuses: a full recalculation re-plans the whole lab, including live
            cases, so it is left to the real planner. Other events run their normal task.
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
            for event_id, kind, order_id in pending.values_list('pk', 'event_type', 'prescription_id'):
                if kind == 'PLANNING':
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
                else:
                    result = current_app.tasks[TASKS[kind]].apply(args=['simlab', str(order_id)], kwargs={'outbox_id': str(event_id)})
                    if result.failed():
                        raise RuntimeError(f'Événement {kind} non traité : {result.result}')

        clinic_ids = []
        with patch('django.utils.timezone.now', return_value=at(plan[0]['created'] - timedelta(days=3), 9)):
            for name, terms in CLINICS:
                data = post('/api/partner-clinics/', {'name': name, 'pickup_address': 'V1-HISTO - adresse fictive de démonstration',
                    'contact_phone': '0000000000', 'platform_dentist': dentist.pk, 'payment_terms_days': terms})
                clinic_ids.append(data['id']); report['clinics'].append(name)
        mesh = b'solid v1\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid v1\n'
        from PIL import Image
        import io
        photo = io.BytesIO(); Image.new('RGB', (8, 8), (210, 220, 220)).save(photo, format='PNG')
        for item in plan:
            reference = f"{PREFIX}{item['created']:%m%d}-{item['index']:02d}-{tag}"
            due = item['created'] + timedelta(days=SERVICE_DAYS[item['service']])
            delivered_day = due + timedelta(days=2) if item['late'] else due - timedelta(days=1 if item['service'] == 'STANDARD' and item['index'] % 3 == 0 else 0)
            produce_clock = at(max(item['created'], delivered_day - timedelta(days=1)), 10)
            with patch('django.utils.timezone.now', return_value=at(item['created'], 8, 30)):
                created = post('/platform/dentist/orders/', {
                    'laboratory_id': 'simlab', 'partner_clinic': clinic_ids[item['clinic']], 'patient_ref': reference,
                    'disinfected': True, 'impression_type': 'NUMERIQUE', 'delivery_service': item['service'],
                    'clinical_items': [{'tooth_number': tooth, 'function': item['function'], 'form': 'Anatomique',
                                        'shade': item['shade'], 'material': item['material']} for tooth in item['teeth']]}, account=dentist)
            case = str(created['id']); pin = created['delivery_pin_once']

            def owned():
                order = Prescription.objects.get(pk=case)
                assert order.patient_ref == reference and reference.startswith(PREFIX)
                return order

            def command(action, data=None):
                owned()
                return post(f'/api/prescriptions/{case}/command/', {'action': action, 'data': {'notes': 'V1-HISTO - décision fictive explicite', **(data or {})}})

            reworked = False
            with patch('django.utils.timezone.now', return_value=at(item['created'], 9)):
                client.force_authenticate(manager)
                response = client.post(f'/api/prescriptions/{case}/attachments/', {'kind': 'STL', 'file': SimpleUploadedFile('V1-NON-MANUFACTURING.stl', mesh)}, format='multipart')
                assert response.status_code == 201, 'STL refusé'
                command('accept')
                for _ in range(20):
                    step = owned().status
                    if step == 'ANALYSE_DEMANDE':
                        command('advance', {'analysis_validated': True})
                    elif step == 'A_CONFIRMER':
                        command('advance', {'reception_validated': True})
                    elif step == 'CONTROLE_DOSSIER':
                        command('inspection', {'stage': 'DIGITAL', 'checks': dict.fromkeys(CHECKS['DIGITAL'], True), 'advance': True})
                    elif step == 'PLANIFICATION':
                        post('/api/production-lots/', {'code': reference, 'prescriptions': [case]})
                        command('advance', {'production_method': 'CONVENTIONNEL', 'thermal_treatment': 'AUCUN', 'delivery_date': due.isoformat()})
                        break
                    else:
                        command('advance')
            with patch('django.utils.timezone.now', return_value=produce_clock):
                for _ in range(40):
                    order = owned(); step = order.status
                    if step == 'PRET_EXPEDITION':
                        break
                    if step == 'CONTROLE_QUALITE':
                        if item['rework'] and not reworked:
                            client.force_authenticate(manager)
                            uploaded = client.post(f'/api/prescriptions/{case}/attachments/', {'kind': 'PHOTO', 'file': SimpleUploadedFile('V1-HISTO-PREUVE.png', photo.getvalue())}, format='multipart')
                            assert uploaded.status_code == 201, 'Photo refusée'
                            command('inspection', {'stage': 'QUALITY', 'checks': {key: key != 'margins' for key in CHECKS['QUALITY']}, 'photo': uploaded.data['id']})
                            command('rework', {'origin': 'LAB', 'cause': 'Ajustage marginal insuffisant', 'corrective_action': 'Reprise de la finition et nouveau contrôle', 'restart_status': 'FINITION', 'losses': []})
                            reworked = True; report['reworks'] += 1
                        else:
                            command('inspection', {'stage': 'QUALITY', 'checks': dict.fromkeys(CHECKS['QUALITY'], True), 'advance': True})
                    else:
                        command('advance')
                else:
                    raise RuntimeError('Production synthétique incomplète : ' + reference)
                command('checkout', {'qr_token': qr_token(owned())})
            with patch('django.utils.timezone.now', return_value=at(delivered_day, 11)):
                command('confirm-delivery', {'pin': pin})
            with patch('django.utils.timezone.now', return_value=at(delivered_day, 15)):
                post(f'/platform/dentist/orders/simlab/{case}/command/', {'action': 'fitting', 'data': {'passed': True, 'notes': 'V1-HISTO - essayage conforme'}}, account=dentist)
            report['cases'] += 1; report['late'] += item['late']

        # Close only these two clinics' past periods (statement month + 1 day), then record payments.
        from api.models import BillingPeriod
        invoices = {}
        for period in BillingPeriod.objects.filter(clinic_id__in=clinic_ids, closed_at__isnull=True).order_by('month'):
            next_month = (period.month.replace(day=28) + timedelta(days=4)).replace(day=1)
            if next_month > today.replace(day=1):
                continue
            with patch('django.utils.timezone.now', return_value=at(next_month, 10)):
                invoice = post(f'/api/billing/periods/{period.pk}/close/', {})
            invoices[(period.clinic_id, period.month)] = invoice
            report['invoices'].append(invoice['number'])
        months = sorted({month for _, month in invoices})
        atlas, rif = clinic_ids

        def pay(clinic, invoice, amount, method, when, reference):
            with patch('django.utils.timezone.now', return_value=at(when, 10)):
                payment = post('/api/billing/payments/', {'clinic': clinic, 'method': method, 'amount': amount, 'received_on': when.isoformat(),
                    'reference': reference, 'bank': 'Banque fictive', 'notes': 'V1-HISTO - paiement fictif',
                    'allocations': [{'invoice': invoice['id'], 'amount': amount}]})
            report['payments'] += 1
            return payment

        def half(invoice, ratio):
            from decimal import Decimal, ROUND_HALF_UP
            return str((Decimal(invoice['total_amount']) * Decimal(ratio)).quantize(Decimal('0.01'), ROUND_HALF_UP))

        if len(months) >= 1:
            first = months[0]
            if (atlas, first) in invoices:  # partial cheque: remainder stays overdue
                pay(atlas, invoices[(atlas, first)], half(invoices[(atlas, first)], '0.5'), 'CHEQUE', first.replace(day=28) + timedelta(days=12), 'CHQ-HISTO-1')
            if (rif, first) in invoices:  # cheque returned unpaid: immutable reversal
                bounced = pay(rif, invoices[(rif, first)], invoices[(rif, first)]['total_amount'], 'CHEQUE', first.replace(day=28) + timedelta(days=10), 'CHQ-HISTO-2')
                with patch('django.utils.timezone.now', return_value=at(first.replace(day=28) + timedelta(days=20), 10)):
                    post(f"/api/billing/payments/{bounced['id']}/reverse/", {'reason': 'IMPAYE', 'notes': 'V1-HISTO - chèque retourné impayé'})
                report['reversals'] += 1
        if len(months) >= 2:
            second = months[1]
            if (rif, second) in invoices:  # partial transfer
                pay(rif, invoices[(rif, second)], half(invoices[(rif, second)], '0.3'), 'VIREMENT', min(today, second.replace(day=28) + timedelta(days=14)), 'VIR-HISTO-1')
        from api.planning_models import PlanningTask
        leaked = PlanningTask.objects.filter(prescription__patient_ref__startswith=PREFIX,
                                             planned_start__gte=at(today.replace(day=1), 0)).count()
        if leaked:
            raise RuntimeError(f'{leaked} tâche(s) historique(s) planifiée(s) sur le mois courant : arrêter celery_beat et celery_worker pendant l’exécution.')
    print(json.dumps({'V1_HISTORY': report}, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('Historique V1 interrompu : ' + str(error), file=sys.stderr)
        raise SystemExit(1)
