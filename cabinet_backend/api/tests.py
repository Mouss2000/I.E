from django_tenants.test.cases import TenantTestCase
from rest_framework.test import APIClient
from datetime import date, timedelta
from .alerts import _qty
import uuid
from django_tenants.utils import schema_context
from customers.models import PlatformAccount
from .models import PartnerClinic, Prescription
from .test_support import WorkflowFixtures
from django.db import connection


class ConfigurationTests(WorkflowFixtures, TenantTestCase):
    @classmethod
    def setup_tenant(cls, tenant):
        tenant.name = 'Test laboratory'

    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        self.client = APIClient(HTTP_HOST=self.get_test_tenant_domain())
        with schema_context('public'):
            self.manager = PlatformAccount.objects.create(name='Config manager', login_key='config-manager',
                role='LAB', laboratory=self.tenant, workstation_role='MANAGER')
            self.dentist = PlatformAccount.objects.create(name='Config dentist', login_key='config-dentist', role='DENTIST')
        self.clinic = PartnerClinic.objects.create(name='Config clinic', pickup_address='Test street', platform_dentist=self.dentist)
        self.client.force_authenticate(user=self.manager)
        self.pins = {}

    def test_anonymous_configuration_access_is_denied(self):
        self.client.force_authenticate(user=None)
        for endpoint in ('machines', 'inventory', 'alerts', 'prescriptions'):
            with self.subTest(endpoint=endpoint):
                self.assertEqual(self.client.get(f'/api/{endpoint}/').status_code, 401)

    def test_unknown_tenant_cannot_access_configuration(self):
        response = self.client.get('/api/machines/', HTTP_HOST='unknown.localhost')
        self.assertEqual(response.status_code, 404)

    def create_order(self, impression='NUMERIQUE'):
        self.client.force_authenticate(user=self.dentist)
        response = self.client.post('/platform/dentist/orders/', {
            'patient_ref': 'QA-PROCESS', 'dentist_name': 'Cabinet test', 'tooth_number': 11,
            'shade': 'A2', 'material': 'Zircone', 'disinfected': True, 'impression_type': impression,
            'laboratory_id': self.tenant.schema_name, 'partner_clinic': self.clinic.pk,
            'clinical_items': [{'tooth_number': 11, 'function': 'Couronne', 'form': 'Anatomique', 'shade': 'A2', 'material': 'Zircone'}],
        }, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()))
        self.client.force_authenticate(user=self.manager)
        self.assertEqual(response.status_code, 201, response.data)
        order = response.data
        self.assertNotIn('delivery_pin', order)
        self.pins[order['id']] = order['delivery_pin_once']
        self.assertEqual(order['status'], 'DEMANDE_RECUE')
        accepted = self.client.patch(f'/api/prescriptions/{order["id"]}/', {'accepted': True}, format='json')
        self.assertEqual(accepted.status_code, 200, accepted.data)
        return accepted.data

    def test_complete_method_specific_workflows(self):
        for method, impression, required, absent in [
            ('CFAO', 'PHYSIQUE', 'USINAGE_CNC', 'IMPRESSION_3D'),
            ('IMPRESSION_3D', 'NUMERIQUE', 'POST_POLYMERISATION', 'USINAGE_CNC'),
            ('CONVENTIONNEL', 'NUMERIQUE', 'MODELAGE', 'SALLE_CAO'),
        ]:
            with self.subTest(method=method):
                order = self.create_order(impression)
                self.assertEqual(order['status'], 'DEMANDE_RECUE')
                self.assertEqual(len(self.pins[order['id']]), 4)
                source = Prescription.objects.get(pk=order['id'])
                visited = self.deliver_case(source, route=method, pin=self.pins[order['id']],
                    thermal_treatment='FRITTAGE' if method == 'CFAO' else 'AUCUN')
                self.assertEqual(source.status, 'LIVRE')
                self.assertIn(required, visited)
                self.assertNotIn(absent, visited)
                self.assertEqual(len(source.workflow_history), len(visited))
                self.assertEqual('ATTENTE_RAMASSAGE' in visited, impression == 'PHYSIQUE')

    def test_workflow_guards(self):
        order = self.create_order()
        url = f'/api/prescriptions/{order["id"]}/'
        self.assertEqual(self.client.patch(url, {'status': 'ANALYSE_DEMANDE'}, format='json').status_code, 200)
        self.assertEqual(self.client.patch(url, {'status': 'USINAGE_CNC'}, format='json').status_code, 400)
        self.assertEqual(self.client.patch(url, {'status': 'A_CONFIRMER'}, format='json').status_code, 400)
        self.assertEqual(self.client.patch(url, {'status': 'A_CONFIRMER', 'analysis_validated': True}, format='json').status_code, 200)
        self.assertEqual(self.client.patch(url, {'status': 'CONTROLE_DOSSIER'}, format='json').status_code, 400)
        self.assertEqual(self.client.patch(url, {'status': 'CONTROLE_DOSSIER', 'reception_validated': True}, format='json').status_code, 200)
        self.passing_intake(Prescription.objects.get(pk=order['id']))
        self.assertEqual(self.client.patch(url, {'status': 'PLANIFICATION'}, format='json').status_code, 200)
        self.assertEqual(self.client.patch(url, {'status': 'SALLE_CAO', 'production_method': 'CFAO'}, format='json').status_code, 400)
        self.assertEqual(self.client.patch(url, {'status': 'SALLE_CAO', 'production_method': 'CFAO', 'delivery_date': '2026-11-10'}, format='json').status_code, 200)
        self.assertEqual(self.client.patch(url, {'production_method': 'IMPRESSION_3D'}, format='json').status_code, 400)
        self.assertEqual(self.client.patch(url, {'status': 'IMPRESSION_3D'}, format='json').status_code, 400)
        self.assertEqual(self.client.patch(url, {'impression_type': 'PHYSIQUE'}, format='json').status_code, 400)

    def test_no_thermal_treatment_when_not_planned(self):
        from .models import Prescription
        from .workflow import workflow_steps
        order = Prescription(production_method='CFAO', thermal_treatment='AUCUN')
        self.assertNotIn('TRAITEMENT_THERMIQUE', [step['key'] for step in workflow_steps(order)])

    def test_acceptance_and_pause_controls(self):
        order = self.create_order()
        url = f'/api/prescriptions/{order["id"]}/'
        self.assertIsNotNone(order['accepted_at'])
        self.assertEqual(self.client.patch(url, {'accepted': False}, format='json').status_code, 400)
        self.assertEqual(self.client.patch(url, {'is_paused': True}, format='json').status_code, 400)
        source = Prescription.objects.get(pk=order['id'])
        self.workflow_command(source, 'pause', {'paused': True, 'notes': 'Attente du cabinet'})
        response = self.client.patch(url, {'current_issues': 'Fichier incomplet'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.client.patch(url, {'status': 'ANALYSE_DEMANDE'}, format='json').status_code, 400)
        self.workflow_command(source, 'pause', {'paused': False})
        resumed = self.client.patch(url, {'status': 'ANALYSE_DEMANDE'}, format='json')
        self.assertEqual(resumed.status_code, 200, resumed.data)
        persisted = self.client.get(url).data
        self.assertEqual(persisted['current_issues'], 'Fichier incomplet')
        self.assertFalse(persisted['is_paused'])

    def test_unaccepted_order_cannot_start(self):
        from .models import Prescription
        order = Prescription.objects.create(patient_ref='QA-RECEIVED', dentist_name='Cabinet', tooth_number=11, shade='A2', material='Zircone', disinfected=True)
        response = self.client.patch(f'/api/prescriptions/{order.pk}/', {'status': 'ANALYSE_DEMANDE'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('Accept the case before advancing.', str(response.data))
        order.refresh_from_db()
        self.assertEqual(order.status, 'DEMANDE_RECUE')
        self.assertEqual(order.audit_history.count(), 1)



from django.test import SimpleTestCase  # noqa: E402


class AlertQuantityFormatTests(SimpleTestCase):
    def test_alert_quantities_drop_trailing_zeros_without_scientific_notation(self):
        from decimal import Decimal
        self.assertEqual(_qty(Decimal('4.000000')), '4')
        self.assertEqual(_qty(Decimal('350.000000')), '350')
        self.assertEqual(_qty(Decimal('350.500000')), '350.5')
        self.assertEqual(_qty(Decimal('0.000000')), '0')
        self.assertEqual(_qty(2.5), '2.5')
