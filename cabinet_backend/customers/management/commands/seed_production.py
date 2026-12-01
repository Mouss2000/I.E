"""Create the three presentation laboratories in the real (non-simulation) database.

Fictional people, practices and addresses with varied Moroccan names; emails use the reserved
`.example` domain, so nothing can ever be delivered to a real mailbox. Idempotent: anything that
already exists is left untouched, existing passwords are never changed, and the one-time
passwords of newly created accounts are written only to a private CSV file (never printed).
"""
import csv
import os
import secrets
from datetime import date, time
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone
from django_tenants.utils import schema_context, tenant_context

from customers.models import Client, Domain, PlatformAccount

EXPECTED_DATABASE = 'gestion_labo'
WORDS = ['atlas', 'cedre', 'oasis', 'safran', 'argan', 'medina', 'sahara', 'zellige', 'menthe', 'jasmin',
         'olivier', 'grenade', 'amande', 'datte', 'figuier', 'riad', 'kasbah', 'souk', 'tajine', 'henne',
         'sable', 'ocean', 'rif', 'toubkal', 'ifrane', 'dades', 'ziz', 'draa', 'loukkos', 'sebou']

# (name, workspace, post, secondary posts, contract, hire date)
LABS = [
    {'identifier': 'oasis', 'name': 'Labo Oasis', 'district': 'Oasis', 'staff': [
        ('Karim Benjelloun', 'LAB', 'MANAGER', [], 'CDI', date(2019, 3, 1)),
        ('Nadia El Idrissi', 'LAB', 'COMPTABILITE', [], 'CDI', date(2020, 9, 14)),
        ('Salma Bennani', 'LAB', 'RECEPTION', [], 'CDI', date(2022, 1, 10)),
        ('Youssef Amrani', 'LAB', 'CAO', ['FAO'], 'CDI', date(2018, 6, 4)),
        ('Hajar Tazi', 'LAB', 'CAO', [], 'CDI', date(2023, 2, 1)),
        ('Omar Lahlou', 'LAB', 'FAO', [], 'CDI', date(2017, 11, 20)),
        ('Imane Chraibi', 'LAB', 'FAO', [], 'CDD', date(2025, 4, 7)),
        ('Mehdi Berrada', 'LAB', 'FAO', [], 'STAGE', date(2026, 9, 1)),
        ('Sara Alaoui', 'LAB', 'QUALITE', [], 'CDI', date(2021, 5, 17)),
        ('Rachid Ouazzani', 'COURIER', 'COURSIER', [], 'CDI', date(2022, 7, 1)),
    ], 'dentists': ['Dr Amine Sqalli', 'Dr Leila Benmoussa', 'Dr Taha Guessous']},
    {'identifier': 'ainsebaa', 'name': 'Labo Ain Sebaa', 'district': 'Aïn Sebaâ', 'staff': [
        ('Hicham Naciri', 'LAB', 'MANAGER', [], 'CDI', date(2016, 1, 4)),
        ('Fatima Zahra Kettani', 'LAB', 'COMPTABILITE', [], 'CDI', date(2019, 10, 1)),
        ('Khadija Sebti', 'LAB', 'RECEPTION', [], 'CDI', date(2021, 3, 15)),
        ('Anas Benkirane', 'LAB', 'CAO', ['FAO'], 'CDI', date(2017, 9, 11)),
        ('Meryem Filali', 'LAB', 'CAO', [], 'CDD', date(2025, 1, 6)),
        ('Ayoub Ziani', 'LAB', 'FAO', [], 'CDI', date(2018, 2, 19)),
        ('Zineb Lamrani', 'LAB', 'FAO', [], 'CDI', date(2020, 6, 8)),
        ('Hamza Skalli', 'LAB', 'FAO', [], 'STAGE', date(2026, 10, 1)),
        ('Loubna Bouzidi', 'LAB', 'QUALITE', [], 'CDI', date(2019, 4, 23)),
        ('Said El Moussaoui', 'COURIER', 'COURSIER', [], 'CDI', date(2023, 5, 2)),
    ], 'dentists': ['Dr Nawal Chafik', 'Dr Reda Hajji', 'Dr Samira Ouhssain']},
    {'identifier': 'anoual', 'name': 'Labo Anoual', 'district': 'Anoual', 'staff': [
        ('Abdelali Hamdouchi', 'LAB', 'MANAGER', [], 'CDI', date(2015, 5, 11)),
        ('Siham Rahmouni', 'LAB', 'COMPTABILITE', [], 'CDI', date(2022, 2, 1)),
        ('Asmae Tahiri', 'LAB', 'RECEPTION', [], 'CDD', date(2025, 8, 18)),
        ('Ilyas Mernissi', 'LAB', 'CAO', ['FAO'], 'CDI', date(2019, 12, 2)),
        ('Houda Benslimane', 'LAB', 'CAO', [], 'CDI', date(2021, 9, 6)),
        ('Soufiane Azzouzi', 'LAB', 'FAO', [], 'CDI', date(2016, 3, 14)),
        ('Kawtar Belkadi', 'LAB', 'FAO', [], 'CDI', date(2023, 1, 9)),
        ('Badr Ait Lahcen', 'LAB', 'FAO', [], 'STAGE', date(2026, 9, 15)),
        ('Ghita Mansouri', 'LAB', 'QUALITE', [], 'CDI', date(2020, 11, 30)),
        ('Mustapha Oubaha', 'COURIER', 'COURSIER', [], 'CDI', date(2021, 6, 21)),
    ], 'dentists': ['Dr Yassine Bensaid', 'Dr Hind Raji', 'Dr Adil Fassi Fihri']},
]
SKILLS = {'CAO': [('cao-couronne', 4), ('cao-bridge', 3)],
          'FAO': [('fao-usinage', 3), ('fao-impression-3d', 3), ('finition-ceramique', 3)],
          'RECEPTION': [('reception-controle', 3)], 'QUALITE': [('controle-qualite', 4)], 'COURSIER': []}
MACHINES = [('Scanner de laboratoire', 'SCANNER'), ('Usineuse 5 axes', 'USINEUSE_CNC'),
            ('Four de frittage', 'FOUR_FRITTAGE'), ('Imprimante 3D résine', 'IMPRESSION_3D')]
MATERIALS = [('Zircone disque 98 mm', 'DISQUE', '12', '3', '900'), ('E-Max CAD bloc', 'UNITES', '30', '10', '85'),
             ('Résine d’impression modèle', 'GRAMMES', '2000', '500', '0.8'), ('Céramique de stratification', 'GRAMMES', '500', '100', '2.5'),
             ('Alliage cobalt-chrome', 'GRAMMES', '1000', '200', '1.2')]


def slug(text):
    from customers.views import login_key
    return login_key(text).replace(' ', '.')


def email_for(name, domain):
    parts = name.replace('Dr ', '').lower().split()
    local = '.'.join(p for p in parts if p.isalpha())
    return f'{local}@{domain}'


def new_password():
    return '-'.join([secrets.choice(WORDS).capitalize(), f'{secrets.randbelow(10000):04d}', secrets.choice(WORDS).capitalize()])


def certifications(post, index):
    if post == 'COURSIER':
        return []
    rows = [('DIPLOME', 'Diplôme de technicien en prothèse dentaire', 'Institut de formation en prothèse dentaire (fictif)',
             date(2012 + index, 7, 1), None, '')]
    if post == 'CAO':
        rows.append(('CERTIFICATION', 'Conception CFAO zircone et E-max', 'Formation fournisseur CFAO (fictive)',
                     date(2025, 3, 10), date(2027, 3, 10), 'cao-couronne'))
    if post == 'FAO':
        rows.append(('FORMATION', 'Usinage et frittage de la zircone', 'Formation fournisseur machine (fictive)',
                     date(2024, 11, 5), None, 'fao-usinage'))
    if post == 'QUALITE':
        # Expires within 30 days on purpose: shows the renewal warning in Personnel.
        rows.append(('CERTIFICATION', 'Hygiène, désinfection et traçabilité', 'Organisme de formation (fictif)',
                     date(2024, 12, 15), date(2026, 12, 15), 'controle-qualite'))
    return rows


class Command(BaseCommand):
    help = 'Create the three presentation laboratories (fictional data) in the gestion_labo database; idempotent.'

    def handle(self, **options):
        if settings.CABINET_SIMULATION:
            raise CommandError('Refused: this command is for the real application, not the simulation.')
        if settings.DATABASES['default']['NAME'] != EXPECTED_DATABASE:
            raise CommandError(f'Refused: the database must be {EXPECTED_DATABASE}.')
        output = Path(os.environ.get('CREDENTIALS_FILE', '/host-runtime/prod-credentials.csv'))
        created = []
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_lock(hashtextextended('gestion-labo-production-seed', 0))")
        try:
            self.platform(created)
            for index, lab in enumerate(LABS):
                self.laboratory(lab, index, created)
        finally:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(hashtextextended('gestion-labo-production-seed', 0))")
        if created:
            output.parent.mkdir(parents=True, exist_ok=True)
            fresh = not output.exists()
            fd = os.open(output, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
            with os.fdopen(fd, 'a', newline='', encoding='utf-8') as stream:
                writer = csv.writer(stream, delimiter=';')
                if fresh:
                    writer.writerow(['laboratoire', 'espace', 'identifiant', 'email', 'poste', 'mot_de_passe'])
                writer.writerows(created)
        self.stdout.write(self.style.SUCCESS(
            f'Production data ready: {len(LABS)} laboratories; {len(created)} new account(s). '
            f'New passwords were written to the private credentials file only.'))

    def account(self, name, role, workstation, lab, email, created, lab_name):
        from customers.views import login_key
        existing = PlatformAccount.objects.filter(login_key=login_key(name)).first()
        if existing:
            if existing.role != role or (lab is not None and existing.laboratory_id != lab.pk):
                raise CommandError(f'Account name already used with another role or laboratory: {name}')
            return existing
        password = new_password()
        account = PlatformAccount.objects.create(name=name, login_key=login_key(name), role=role, email=email,
            workstation_role=workstation if role == 'LAB' else 'MANAGER', laboratory=lab,
            password_hash=make_password(password), password_reset_at=timezone.now(), must_change_password=True)
        space = {'LAB': 'Laboratoire', 'COURIER': 'Coursier', 'DENTIST': 'Dentiste', 'ADMIN': 'Administration'}[role]
        created.append([lab_name, space, name, email, workstation if role == 'LAB' else role, password])
        return account

    def platform(self, created):
        with schema_context('public'), transaction.atomic():
            public, _ = Client.objects.get_or_create(schema_name='public', defaults={'name': 'Gestion Labo'})
            for host in ['localhost', '127.0.0.1', 'backend', 'bootstrap']:
                Domain.objects.get_or_create(domain=host, defaults={'tenant': public, 'is_primary': host == 'localhost'})
            self.account('Admin Gestion Labo', 'ADMIN', 'MANAGER', None, 'admin@gestion-labo.example', created, '')

    def laboratory(self, spec, index, created):
        from api.laboratory_models import LaboratoryProfile
        from api.models import EmployeeProfile, Inventory, Machine, PartnerClinic
        from api.planning import DEFAULT_RULES, lock_resources, resources_changed
        from api.planning_models import EmployeeCertification, EmployeeQualification, PlanningSettings
        domain = f"{spec['identifier']}.example"
        with schema_context('public'):
            lab, _ = Client.objects.get_or_create(schema_name=spec['identifier'], defaults={'name': spec['name']})
            Domain.objects.get_or_create(domain=f"{spec['identifier']}.{settings.TENANT_DOMAIN_SUFFIX}",
                                         defaults={'tenant': lab, 'is_primary': True})
            with transaction.atomic():
                staff = {name: self.account(name, space, post, lab, email_for(name, domain), created, spec['name'])
                         for name, space, post, *_ in spec['staff']}
                dentists = {name: self.account(name, 'DENTIST', 'MANAGER', None,
                                               email_for(name, f"cabinet-{slug(name.split()[-1])}.example"), created, spec['name'])
                            for name in spec['dentists']}
        with tenant_context(lab), transaction.atomic():
            LaboratoryProfile.objects.get_or_create(pk=1, defaults={
                'legal_name': f"{spec['name']} SARL (fictif)", 'city': 'Casablanca',
                'address': f"Quartier {spec['district']}, Casablanca (adresse fictive)",
                'phone': f'0522-00-0{index + 1}-00', 'email': f'contact@{domain}'})
            PlanningSettings.objects.get_or_create(pk=1, defaults={
                'working_days': [0, 1, 2, 3, 4, 5], 'open_time': time(8, 30), 'close_time': time(18),
                'break_start': time(12, 30), 'break_end': time(13, 30)})
            anchor = lock_resources()
            config = PlanningSettings.objects.get(pk=1)
            changed = False
            for step in ['IMPRESSION_3D', 'USINAGE_CNC', 'TRAITEMENT_THERMIQUE', 'FRITTAGE_9H']:
                rule = config.step_rules.setdefault(step, {})
                if 'unattended' not in rule:
                    rule.setdefault('setup_minutes', 10)
                    rule.setdefault('unload_minutes', 10)
                    rule['unattended'] = rule.get('duration', DEFAULT_RULES[step][1]) > rule['setup_minutes'] + rule['unload_minutes']
                    changed = True
            if changed:
                config.save(update_fields=['step_rules', 'updated_at'])
                resources_changed('production-seed', kind='PHASE_RULES_INITIALIZED', anchor=anchor, resources_locked=True)
            for machine, kind in MACHINES:
                Machine.objects.get_or_create(name=machine, defaults={'machine_type': kind, 'capacity': 1, 'status': 'ACTIF'})
            for material, unit, quantity, threshold, cost in MATERIALS:
                if not Inventory.objects.filter(material_name=material).exists():
                    Inventory.objects.create(material_name=material, unit=unit, quantity=Decimal(quantity),
                                             alert_threshold=Decimal(threshold), unit_cost=Decimal(cost))
            for position, (name, space, post, secondary, contract, hired) in enumerate(spec['staff']):
                if post in {'MANAGER', 'COMPTABILITE'}:
                    continue
                account = staff[name]
                if EmployeeProfile.objects.filter(platform_account=account).exists():
                    continue
                first, last = name.split(' ', 1)
                with schema_context('public'):
                    user, _ = get_user_model().objects.get_or_create(
                        username=f"{spec['identifier']}-{slug(name)}"[:150],
                        defaults={'first_name': first, 'last_name': last, 'is_active': True, 'password': make_password(None)})
                employee = EmployeeProfile.objects.create(user=user, platform_account=account, role=post,
                    secondary_roles=secondary, contract_type=contract, hire_date=hired)
                for skill, level in SKILLS[post] + (SKILLS['FAO'][:1] if 'FAO' in secondary else []):
                    EmployeeQualification.objects.get_or_create(employee=employee, qualification=skill,
                                                                 defaults={'proficiency_level': level})
                for kind, title, issuer, obtained, expires, skill in certifications(post, position):
                    EmployeeCertification.objects.create(employee=employee, kind=kind, title=title, issuer=issuer,
                        obtained_on=obtained, expires_on=expires, qualification=skill)
            for position, (name, account) in enumerate(dentists.items()):
                last = name.split()[-1]
                PartnerClinic.objects.get_or_create(name=f'Cabinet {name}', defaults={
                    'pickup_address': f"{10 + position * 7}, rue {last}, {spec['district']}, Casablanca (adresse fictive)",
                    'contact_phone': f'0522-1{index}-0{position}-00', 'contact_email': email_for(name, f"cabinet-{slug(last)}.example"),
                    'platform_dentist': account, 'payment_terms_days': [30, 45, 60][position]})
