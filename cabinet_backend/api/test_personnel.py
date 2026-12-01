"""Personnel tab (Step 8.10): manager-only overview, one-step onboarding, warning-only certifications."""
from datetime import date, datetime, timedelta, timezone as utc
from unittest.mock import patch
import uuid

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import override_settings
from django_tenants.test.cases import TenantTestCase
from django_tenants.utils import schema_context
from rest_framework.test import APIClient
from customers.models import PlatformAccount

from .alerts import laboratory_alerts
from .models import EmployeeProfile, Prescription
from .planning import qualified
from .planning_models import EmployeeAvailability, EmployeeCertification, EmployeeQualification, PlanningEvent, PlanningSettings, PlanningTask

NOW = datetime(2026, 11, 25, 10, tzinfo=utc.utc)  # Wednesday, 10:00 in Casablanca (UTC+0 in November)
TODAY = date(2026, 11, 25)


@override_settings(OUTBOX_PUBLISH_ON_COMMIT=False, EXTERNAL_DELIVERY_ENABLED=False)
class PersonnelTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        clock = patch('django.utils.timezone.now', return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        PlanningSettings.objects.get_or_create(pk=1)
        self.manager = self.account('MANAGER')
        self.client = APIClient(HTTP_HOST=self.get_test_tenant_domain())
        self.client.force_authenticate(self.manager)

    def account(self, role):
        with schema_context('public'):
            return PlatformAccount.objects.create(name='Personnel ' + role, login_key='personnel-' + uuid.uuid4().hex,
                role='LAB', workstation_role=role, laboratory=self.tenant)

    def employee(self, role='CAO', **values):
        with schema_context('public'):
            user = get_user_model().objects.create(username='personnel-' + uuid.uuid4().hex[:10], first_name='Test', last_name=role)
        return EmployeeProfile.objects.create(user=user, role=role, contract_type=values.pop('contract_type', 'CDI'),
                                              hire_date=values.pop('hire_date', date(2024, 3, 1)), **values)

    def onboard(self, **overrides):
        payload = {'first_name': 'Salma', 'last_name': 'Bennani', 'role': 'CAO', 'contract_type': 'CDD', 'hire_date': '2026-11-25',
                   'qualifications': [{'qualification': 'cad-zircone', 'proficiency_level': 4}],
                   'shifts': [{'weekday': day, 'start_time': '08:00', 'end_time': '17:00'} for day in range(5)],
                   'certifications': [{'kind': 'DIPLOME', 'title': 'BTS Prothèse dentaire', 'issuer': 'ISPITS', 'obtained_on': '2024-07-01'}]}
        payload.update(overrides)
        return self.client.post('/api/personnel/onboard/', payload, format='json')

    def test_manager_only_for_overview_onboarding_and_certifications(self):
        self.assertEqual(self.client.get('/api/personnel/').status_code, 200)
        for role in ['CAO', 'FAO', 'RECEPTION', 'QUALITE', 'COMPTABILITE']:
            self.client.force_authenticate(self.account(role))
            self.assertEqual(self.client.get('/api/personnel/').status_code, 403, role)
            self.assertEqual(self.onboard().status_code, 403, role)
            self.assertEqual(self.client.get('/api/personnel/certifications/').status_code, 403, role)
        self.assertFalse(EmployeeProfile.objects.exists())

    def test_onboarding_creates_profile_skills_hours_and_record_in_one_step(self):
        response = self.onboard()
        self.assertEqual(response.status_code, 201, response.data)
        employee = EmployeeProfile.objects.get(pk=response.data['id'])
        self.assertEqual((employee.role, employee.contract_type, employee.hire_date), ('CAO', 'CDD', TODAY))
        self.assertEqual(response.data['name'], 'Salma Bennani')
        self.assertFalse(employee.user.has_usable_password())  # planner identity only; login stays with the administrator
        self.assertEqual(list(employee.planning_qualifications.values_list('qualification', 'proficiency_level')), [('cad-zircone', 4)])
        self.assertEqual(employee.planning_availability.filter(availability_type='SHIFT').count(), 5)
        self.assertEqual(response.data['certifications'][0]['state'], 'PERMANENTE')
        self.assertEqual(response.data['presence']['status'], 'EN_POSTE')
        self.assertTrue(PlanningEvent.objects.filter(kind='RESOURCE_CREATED', payload__id=str(employee.pk)).exists())  # planner is told

    def test_onboarding_is_atomic_and_validates_input(self):
        users = get_user_model().objects.count()
        for bad in [{'shifts': [{'weekday': 0, 'start_time': '08:00', 'end_time': '12:00'}, {'weekday': 0, 'start_time': '11:00', 'end_time': '15:00'}]},
                    {'qualifications': [{'qualification': 'cad'}, {'qualification': 'cad'}]},
                    {'certifications': [{'title': 'Futur', 'obtained_on': '2027-01-01'}]},
                    {'certifications': [{'title': 'Inversée', 'obtained_on': '2025-01-01', 'expires_on': '2024-01-01'}]},
                    {'first_name': '  '}]:
            self.assertEqual(self.onboard(**bad).status_code, 400, bad)
        # A platform account of another role is refused by the existing profile rules, and nothing is left behind.
        self.assertEqual(self.onboard(platform_account=self.account('FAO').pk).status_code, 400)
        self.assertEqual(get_user_model().objects.count(), users)
        self.assertFalse(EmployeeProfile.objects.exists())

    def test_overview_presence_seniority_load_and_warnings(self):
        absent = self.employee('FAO')
        EmployeeAvailability.objects.create(employee=absent, availability_type='ABSENCE', starts_at=NOW - timedelta(hours=1),
                                            ends_at=NOW + timedelta(days=2), notes='Congé')
        worker = self.employee('CAO', hire_date=date(2024, 11, 26))
        EmployeeQualification.objects.create(employee=worker, qualification='cad-zircone', proficiency_level=4)
        EmployeeQualification.objects.create(employee=worker, qualification='old-skill', valid_until=date(2026, 1, 1))
        EmployeeCertification.objects.create(employee=worker, title='Certif zircone', obtained_on=date(2024, 1, 1),
                                             expires_on=date(2026, 11, 1), qualification='cad-zircone')
        EmployeeCertification.objects.create(employee=worker, title='Hygiène', obtained_on=date(2025, 1, 1), expires_on=date(2026, 12, 10))
        EmployeeCertification.objects.create(employee=worker, title='Diplôme', kind='DIPLOME', obtained_on=date(2020, 7, 1))
        unavailable = self.employee('QUALITE', is_available=False)
        data = self.client.get('/api/personnel/').data
        rows = {row['id']: row for row in data['employees']}
        self.assertEqual(rows[absent.pk]['presence']['status'], 'ABSENT')
        self.assertEqual(rows[worker.pk]['presence']['status'], 'EN_POSTE')
        self.assertEqual(rows[unavailable.pk]['presence']['status'], 'INDISPONIBLE')
        self.assertEqual(rows[worker.pk]['seniority_months'], 23)
        self.assertEqual(len(rows[absent.pk]['absences']), 1)
        self.assertEqual([c['state'] for c in rows[worker.pk]['certifications']], ['EXPIREE', 'A_RENOUVELER', 'PERMANENTE'])
        texts = ' '.join(w['text'] for w in rows[worker.pk]['warnings'])
        self.assertIn('reste utilisée par le planning', texts)
        self.assertIn('à renouveler', texts)
        self.assertIn('old-skill', texts)
        self.assertEqual(data['summary'], {'headcount': 3, 'on_duty': 1, 'absent': 2, 'renewals': 2, 'to_reassign': 0})
        self.assertIn('cad-zircone', data['skills'])
        self.assertEqual(self.client.get('/api/personnel/').status_code, 200)

    def test_expired_certification_warns_but_never_blocks_the_planner(self):
        worker = self.employee('CAO')
        EmployeeQualification.objects.create(employee=worker, qualification='cad-zircone')
        EmployeeCertification.objects.create(employee=worker, title='Certif zircone', obtained_on=date(2024, 1, 1),
                                             expires_on=date(2026, 11, 1), qualification='cad-zircone')
        task = PlanningTask(required_role='CAO', required_qualifications=['cad-zircone'])
        worker = EmployeeProfile.objects.prefetch_related('planning_qualifications').get(pk=worker.pk)
        self.assertTrue(qualified(worker, task, NOW))
        manager_alerts = [a for a in laboratory_alerts(TODAY, roles=('MANAGER',)) if a['type'] == 'certification']
        self.assertEqual(len(manager_alerts), 1)
        self.assertTrue(manager_alerts[0]['overdue'])
        self.assertEqual(manager_alerts[0]['section'], 'personnel')
        self.assertFalse([a for a in laboratory_alerts(TODAY, roles=('CAO',)) if a['type'] == 'certification'])
        self.client.force_authenticate(self.account('CAO'))
        self.assertFalse([a for a in self.client.get('/api/alerts/').data if a['type'] == 'certification'])

    def test_certification_crud_validates_dates(self):
        worker = self.employee('CAO')
        created = self.client.post('/api/personnel/certifications/', {'employee': worker.pk, 'title': 'Formation CFAO',
            'kind': 'FORMATION', 'obtained_on': '2026-06-01', 'expires_on': '2027-06-01'}, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data['state'], 'VALIDE')
        bad = self.client.patch(f"/api/personnel/certifications/{created.data['id']}/", {'expires_on': '2026-01-01'}, format='json')
        self.assertEqual(bad.status_code, 400)
        listed = self.client.get(f'/api/personnel/certifications/?employee={worker.pk}').data
        self.assertEqual(len(listed), 1)
        self.assertEqual(self.client.delete(f"/api/personnel/certifications/{created.data['id']}/").status_code, 204)

    def test_alerts_reach_only_the_posts_that_can_act_secondary_posts_included(self):
        from .models import Equipment, Inventory, StaffMember
        Inventory.objects.create(material_name='Zircone', unit='DISQUE', quantity=1, alert_threshold=3)
        Equipment.objects.create(reference='E-9', name='Four', capacity=1, tasks='Frittage', maintenance_date=TODAY)
        StaffMember.objects.create(reference='P-9', name='Technicien', role='CFAO', contract_end_date=TODAY)
        def types(account):
            self.client.force_authenticate(account)
            return {a['type'] for a in self.client.get('/api/alerts/').data}
        self.assertEqual(types(self.manager), {'stock', 'maintenance', 'contract'})
        self.assertEqual(types(self.account('FAO')), {'stock', 'maintenance'})
        self.assertEqual(types(self.account('RECEPTION')), {'stock'})
        for role in ['CAO', 'QUALITE', 'COMPTABILITE']:
            self.assertEqual(types(self.account(role)), set(), role)
        helper = self.account('CAO')
        worker = self.employee('CAO', secondary_roles=['FAO'])
        worker.platform_account = helper
        worker.save()
        self.assertEqual(types(helper), {'stock', 'maintenance'})

    def test_overview_exposes_linked_account_and_pending_replan(self):
        account = self.account('FAO')
        worker = self.employee('FAO')
        response = self.client.patch(f'/api/employee-profiles/{worker.pk}/', {'platform_account': account.pk}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        PlanningSettings.objects.filter(pk=1).update(revision=5, applied_revision=4)
        data = self.client.get('/api/personnel/').data
        self.assertEqual(data['employees'][0]['platform_account'], account.pk)
        self.assertFalse(data['planning_pending'])  # nothing open to replan, so the screen does not wait
        order = Prescription.objects.create(patient_ref='PENDING-1', dentist_name='Synthetic', tooth_number=11,
                                            shade='A2', material='Zircone', disinfected=True)
        PlanningTask.objects.create(prescription=order, workflow_step='SALLE_CAO', title='Conception', sequence=10,
                                    required_role='CAO', workstation='CAO')
        self.assertTrue(self.client.get('/api/personnel/').data['planning_pending'])
        PlanningSettings.objects.filter(pk=1).update(applied_revision=5)
        self.assertFalse(self.client.get('/api/personnel/').data['planning_pending'])
