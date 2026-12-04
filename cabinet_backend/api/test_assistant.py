from datetime import datetime
from unittest.mock import patch

from django.db import connection
from django.test import override_settings
from django_tenants.test.cases import TenantTestCase
from django_tenants.utils import schema_context
from rest_framework.test import APIClient

from customers.models import AccessLog, PlatformAccount
from .assistant import AssistantError, tools_for
from .models import ClinicalItem, PartnerClinic, Prescription
from .planning import TZ

NOW = datetime(2026, 11, 9, 8, tzinfo=TZ)
SETTINGS = dict(OUTBOX_PUBLISH_ON_COMMIT=False, EXTERNAL_DELIVERY_ENABLED=False, GEMINI_API_KEY='test-key',
                CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                                    'KEY_FUNCTION': 'django_tenants.cache.make_key'}})


def call(name, **args):
    return {'candidates': [{'content': {'role': 'model', 'parts': [
        {'functionCall': {'name': name, 'args': args}, 'thoughtSignature': 'sig-1'}]}}]}


def text(value):
    return {'candidates': [{'content': {'role': 'model', 'parts': [{'text': value}]}}]}


class AssistantTests(TenantTestCase):
    def setUp(self):
        # TenantTestCase skips class-level override_settings, so enable it per test.
        overrides = override_settings(**SETTINGS)
        overrides.enable(); self.addCleanup(overrides.disable)
        connection.set_tenant(self.tenant)
        clock = patch('django.utils.timezone.now', return_value=NOW)
        clock.start(); self.addCleanup(clock.stop)
        from django.core.cache import cache
        cache.clear()
        with schema_context('public'):
            self.manager = PlatformAccount.objects.create(name='Assistant manager', login_key='assistant-manager', role='LAB', laboratory=self.tenant)
            self.cao = PlatformAccount.objects.create(name='Assistant CAO', login_key='assistant-cao', role='LAB',
                                                      workstation_role='CAO', laboratory=self.tenant)
        clinic = PartnerClinic.objects.create(name='Cabinet Atlas', pickup_address='Rabat', contact_phone='000')
        self.order = Prescription.objects.create(patient_ref='PAT-4829', dentist_name='Dr Amrani', partner_clinic=clinic, disinfected=True,
                                                 material='Zircone', shade='A2', tooth_number=11, total_price='1200')
        ClinicalItem.objects.create(prescription=self.order, tooth_number=11, function='Bridge', form='Anatomique',
                                    shade='A2', material='Zircone', base_amount='1200')
        self.client = APIClient(HTTP_HOST=self.get_test_tenant_domain())
        self.client.force_authenticate(user=self.manager)

    def ask(self, question, history=()):
        return self.client.post('/api/assistant/', {'messages': [*history, {'role': 'user', 'text': question}]}, format='json')

    def test_answers_with_a_read_only_tool_and_echoes_the_model_turn(self):
        with patch('api.assistant.call_gemini', side_effect=[call('find_case', reference='pat-4829'), text('Le dossier est en commande.')]) as gemini:
            response = self.ask('Où en est le dossier PAT-4829 ?')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual((response.data['reply'], response.data['tools_used'], response.data['proposals']),
                         ('Le dossier est en commande.', ['find_case'], []))
        second = gemini.call_args_list[1].args[0]
        self.assertEqual(second['contents'][1]['parts'][0]['thoughtSignature'], 'sig-1')  # model turn sent back unchanged
        result = second['contents'][2]['parts'][0]['functionResponse']['response']['result']
        self.assertEqual((result['found'], result['cases'][0]['reference'], result['cases'][0]['clinic']), (1, 'PAT-4829', 'Cabinet Atlas'))
        self.assertTrue(AccessLog.objects.filter(event='ASSISTANT', account=self.manager, details__contains='find_case').exists())

    def test_search_reaches_history_by_work_type(self):
        with patch('api.assistant.call_gemini', side_effect=[call('search_cases', text='bridge', scope='all'), text('1 bridge.')]) as gemini:
            self.assertEqual(self.ask('Les bridges ?').status_code, 200)
        result = gemini.call_args_list[1].args[0]['contents'][2]['parts'][0]['functionResponse']['response']['result']
        self.assertEqual((result['total'], result['cases'][0]['reference']), (1, 'PAT-4829'))

    def test_tools_follow_the_role_and_replan_is_only_proposed(self):
        self.assertEqual(set(tools_for('CAO')), {'find_case', 'search_cases'})
        self.assertIn('billing_summary', tools_for('COMPTABILITE'))
        self.assertNotIn('propose_replan', tools_for('COMPTABILITE'))
        from .models import TaskOutbox
        before = TaskOutbox.objects.count()
        with patch('api.assistant.call_gemini', side_effect=[call('propose_replan'), text('Cliquez sur Confirmer.')]):
            response = self.ask('Relance le planning')
        self.assertEqual(response.data['proposals'], ['replan'])
        self.assertEqual(TaskOutbox.objects.count(), before)  # nothing is executed by the helper
        self.client.force_authenticate(user=self.cao)
        with patch('api.assistant.call_gemini', side_effect=[call('billing_summary'), text('Non accessible.')]) as gemini:
            response = self.ask('Combien doit le cabinet ?')
        declared = {d['name'] for d in gemini.call_args_list[0].args[0]['tools'][0]['functionDeclarations']}
        self.assertEqual(declared, {'find_case', 'search_cases'})
        result = gemini.call_args_list[1].args[0]['contents'][2]['parts'][0]['functionResponse']['response']['result']
        self.assertIn('error', result)
        self.assertEqual(response.data['proposals'], [])

    def test_validation_errors_quota_and_missing_key(self):
        self.assertEqual(self.ask('x' * 1001).status_code, 400)
        self.assertEqual(self.client.post('/api/assistant/', {'messages': []}, format='json').status_code, 400)
        with patch('api.assistant.call_gemini', side_effect=AssistantError('quota')):
            response = self.ask('Bonjour')
        self.assertEqual(response.status_code, 503)
        self.assertIn('quota', response.data['detail'])
        with override_settings(GEMINI_API_KEY=''):
            self.assertEqual(self.ask('Bonjour').status_code, 503)

    def test_rate_limit_and_history_trimmed(self):
        history = [{'role': 'assistant', 'text': 'Bonjour'}] + [{'role': r, 'text': 't'} for r in ['user', 'assistant'] * 6]
        with patch('api.assistant.call_gemini', return_value=text('ok')) as gemini:
            self.assertEqual(self.ask('q', history).status_code, 200)
            contents = gemini.call_args.args[0]['contents']
            self.assertLessEqual(len(contents), 8)
            self.assertEqual(contents[0]['role'], 'user')
            for _ in range(19):
                self.ask('q')
            self.assertEqual(self.ask('q').status_code, 429)

    def test_courier_has_no_access(self):
        with schema_context('public'):
            courier = PlatformAccount.objects.create(name='Courier', login_key='assistant-courier', role='COURIER', laboratory=self.tenant)
        self.client.force_authenticate(user=courier)
        self.assertEqual(self.ask('Bonjour').status_code, 403)
