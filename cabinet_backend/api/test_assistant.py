import json
from datetime import datetime
from unittest.mock import patch

from django.db import connection
from django.test import override_settings
from django_tenants.test.cases import TenantTestCase
from django_tenants.utils import schema_context
from rest_framework.test import APIClient

from customers.models import AccessLog, PlatformAccount
from .assistant import (AssistantError, equipment_and_stock, expiring_certifications, lab_configuration, personnel_overview,
                        plain, system_prompt, tools_for)
from .models import ClinicalItem, PartnerClinic, Prescription
from .planning import TZ

NOW = datetime(2026, 11, 9, 8, tzinfo=TZ)
SETTINGS = dict(OUTBOX_PUBLISH_ON_COMMIT=False, EXTERNAL_DELIVERY_ENABLED=False, LLM_API_KEY='test-key', LLM_MODEL='openai/gpt-oss-120b',
                CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                                    'KEY_FUNCTION': 'django_tenants.cache.make_key'}})


def call(name, **args):
    return {'choices': [{'message': {'role': 'assistant', 'content': None, 'tool_calls': [
        {'id': 'call-1', 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(args)}}]}}]}


def text(value):
    return {'choices': [{'message': {'role': 'assistant', 'content': value}}]}


def tool_result(request):
    """The tool reply the helper sent back to the model in a follow-up request."""
    row = request['messages'][-1]
    assert row['role'] == 'tool' and row['tool_call_id'] == 'call-1', row
    return json.loads(row['content'])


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
        with patch('api.assistant.call_model', side_effect=[call('find_case', reference='pat-4829'), text('Le dossier est en commande.')]) as model:
            response = self.ask('Où en est le dossier PAT-4829 ?')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual((response.data['reply'], response.data['tools_used'], response.data['proposals']),
                         ('Le dossier est en commande.', ['find_case'], []))
        first, second = (c.args[0] for c in model.call_args_list)
        self.assertEqual((first['model'], first['messages'][0]['role'], first['reasoning_effort']), ('openai/gpt-oss-120b', 'system', 'low'))
        self.assertEqual(second['messages'][-2]['tool_calls'][0]['id'], 'call-1')  # the model's call is sent back before its result
        result = tool_result(second)
        self.assertEqual((result['found'], result['cases'][0]['reference'], result['cases'][0]['clinic']), (1, 'PAT-4829', 'Cabinet Atlas'))
        self.assertTrue(AccessLog.objects.filter(event='ASSISTANT', account=self.manager, details__contains='find_case').exists())

    def test_search_reaches_history_by_work_type(self):
        with patch('api.assistant.call_model', side_effect=[call('search_cases', text='bridge', scope='all'), text('1 bridge.')]) as model:
            self.assertEqual(self.ask('Les bridges ?').status_code, 200)
        result = tool_result(model.call_args_list[1].args[0])
        self.assertEqual((result['total'], result['cases'][0]['reference']), (1, 'PAT-4829'))

    def test_tools_follow_the_role_and_replan_is_only_proposed(self):
        self.assertEqual(set(tools_for('CAO')), {'find_case', 'search_cases'})
        self.assertIn('billing_summary', tools_for('COMPTABILITE'))
        self.assertNotIn('propose_replan', tools_for('COMPTABILITE'))
        from .models import TaskOutbox
        before = TaskOutbox.objects.count()
        with patch('api.assistant.call_model', side_effect=[call('propose_replan'), text('Cliquez sur Confirmer.')]):
            response = self.ask('Relance le planning')
        self.assertEqual(response.data['proposals'], ['replan'])
        self.assertEqual(TaskOutbox.objects.count(), before)  # nothing is executed by the helper
        self.client.force_authenticate(user=self.cao)
        with patch('api.assistant.call_model', side_effect=[call('billing_summary'), text('Non accessible.')]) as model:
            response = self.ask('Combien doit le cabinet ?')
        declared = {d['function']['name'] for d in model.call_args_list[0].args[0]['tools']}
        self.assertEqual(declared, {'find_case', 'search_cases'})
        result = tool_result(model.call_args_list[1].args[0])
        self.assertIn('error', result)
        self.assertEqual(response.data['proposals'], [])

    def test_validation_errors_quota_and_missing_key(self):
        self.assertEqual(self.ask('x' * 1001).status_code, 400)
        self.assertEqual(self.client.post('/api/assistant/', {'messages': []}, format='json').status_code, 400)
        with patch('api.assistant.call_model', side_effect=AssistantError('quota')):
            response = self.ask('Bonjour')
        self.assertEqual(response.status_code, 503)
        self.assertIn('quota', response.data['detail'])
        with override_settings(LLM_API_KEY=''):
            self.assertEqual(self.ask('Bonjour').status_code, 503)

    def test_rate_limit_and_history_trimmed(self):
        history = [{'role': 'assistant', 'text': 'Bonjour'}] + [{'role': r, 'text': 't'} for r in ['user', 'assistant'] * 6]
        with patch('api.assistant.call_model', return_value=text('ok')) as model:
            self.assertEqual(self.ask('q', history).status_code, 200)
            sent = model.call_args.args[0]['messages']
            self.assertLessEqual(len(sent), 9)  # system prompt + at most 8 turns
            self.assertEqual([sent[0]['role'], sent[1]['role']], ['system', 'user'])
            for _ in range(19):
                self.ask('q')
            self.assertEqual(self.ask('q').status_code, 429)

    def test_courier_has_no_access(self):
        with schema_context('public'):
            courier = PlatformAccount.objects.create(name='Courier', login_key='assistant-courier', role='COURIER', laboratory=self.tenant)
        self.client.force_authenticate(user=courier)
        self.assertEqual(self.ask('Bonjour').status_code, 403)

    def test_reply_is_plain_text_and_prompt_asks_for_totals(self):
        self.assertEqual(plain('## Retards\n**120** dossiers, __voir__ Planning'), 'Retards\n120 dossiers, voir Planning')
        self.assertEqual(plain('PAT-1 * 2 cas'), 'PAT-1 * 2 cas')
        prompt = system_prompt('MANAGER', 'Lab')
        self.assertIn('late_total', prompt)
        self.assertIn('que si tu as appelé propose_replan', prompt)
        with patch('api.assistant.call_model', return_value=text('**3** dossiers en retard.')):
            self.assertEqual(self.ask('Retards ?').data['reply'], '3 dossiers en retard.')

    def test_long_earlier_answer_does_not_block_a_short_question(self):
        history = [{'role': 'user', 'text': 'Retards ?'}, {'role': 'assistant', 'text': 'x' * 3000}]
        with patch('api.assistant.call_model', return_value=text('ok')) as model:
            response = self.ask('chkon li 3ndo certif li ghadi t\'expira', history)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(model.call_args.args[0]['messages'][2]['content']), 1500)
        self.assertEqual(self.ask('y' * 1001).status_code, 400)  # the limit still applies to what the user types

    def test_manager_tools_for_personnel_certifications_equipment_and_configuration(self):
        from datetime import date
        from django.contrib.auth import get_user_model
        from .models import EmployeeProfile, Inventory, Machine
        from .planning_models import EmployeeCertification, EmployeeQualification
        user = get_user_model().objects.create_user(username='assistant-tech', first_name='Salma', last_name='Idrissi')
        person = EmployeeProfile.objects.create(user=user, role='CAO', contract_type='CDI', hire_date=date(2025, 1, 1))
        EmployeeCertification.objects.create(employee=person, title='Exocad avancé', obtained_on=date(2024, 1, 1), expires_on=date(2026, 11, 1))
        EmployeeCertification.objects.create(employee=person, title='Zircone', obtained_on=date(2024, 1, 1), expires_on=date(2026, 11, 25))
        EmployeeCertification.objects.create(employee=person, title='Hygiène', obtained_on=date(2024, 1, 1), expires_on=date(2027, 6, 1))
        EmployeeQualification.objects.create(employee=person, qualification='cad-design', valid_until=date(2026, 11, 1))
        Machine.objects.create(name='Four A', machine_type='FOUR_FRITTAGE', capacity=10, status='PANNE')
        Inventory.objects.create(material_name='Disque zircone', quantity='1', unit='DISQUE', alert_threshold='3', unit_cost='50')
        Inventory.objects.create(material_name='Plâtre', quantity='900', unit='GRAMMES', alert_threshold='100', unit_cost='1')
        self.assertTrue({'personnel_overview', 'expiring_certifications', 'equipment_and_stock', 'lab_configuration'} <= set(tools_for('MANAGER')))
        for role in ('CAO', 'RECEPTION', 'COMPTABILITE', 'QUALITE', 'FAO'):
            self.assertNotIn('personnel_overview', tools_for(role))
            self.assertNotIn('lab_configuration', tools_for(role))

        certs = expiring_certifications(60)
        self.assertEqual(certs['certifications_total'], 2)  # the 2027 one is outside the window
        self.assertEqual([(c['title'], c['state']) for c in certs['certifications']], [('Exocad avancé', 'expirée'), ('Zircone', 'à renouveler')])
        self.assertEqual((certs['skills'][0]['skill'], certs['skills'][0]['expired']), ('cad-design', True))
        self.assertEqual(expiring_certifications('abc')['window_days'], 60)

        team = personnel_overview()
        self.assertEqual(team['headcount'], 1)
        self.assertEqual(team['team'][0]['name'], 'Salma Idrissi')
        self.assertTrue(any('Exocad' in w for w in team['team'][0]['warnings']))

        stock = equipment_and_stock()
        self.assertEqual((stock['machines_not_active'], stock['machines'][0]['status']), (1, 'en panne'))
        self.assertEqual((stock['low_stock_total'], stock['low_stock'][0]['material']), (1, 'Disque zircone'))

        config = lab_configuration()
        self.assertIn('ice', config['missing_for_invoices'])
        self.assertEqual(config['tariffs_mad']['Zircone'], '1200.00')
        self.assertEqual(config['working_hours']['days'][0], 'lundi')

        with patch('api.assistant.call_model', side_effect=[call('expiring_certifications', days=30), text('2 certifications.')]) as model:
            self.assertEqual(self.ask('Quelles certifications expirent ?').status_code, 200)
        self.assertEqual(tool_result(model.call_args_list[1].args[0])['window_days'], 30)
        self.client.force_authenticate(user=self.cao)
        with patch('api.assistant.call_model', side_effect=[call('personnel_overview'), text('Réservé au responsable.')]) as model:
            self.ask('Qui est absent ?')
        self.assertIn('error', tool_result(model.call_args_list[1].args[0]))

    def test_helper_never_crosses_laboratories(self):
        from customers.models import Client
        from .assistant import converse
        with schema_context('public'):
            other = Client.objects.create(schema_name='assistant_other', name='Other laboratory')
            other_manager = PlatformAccount.objects.create(name='Other lab manager', login_key='assistant-other-manager',
                                                           role='LAB', laboratory=other)
        try:
            # A manager of another lab is refused on this lab's address before the model is ever called.
            self.client.force_authenticate(user=other_manager)
            with patch('api.assistant.call_model') as model:
                response = self.ask('Où en est le dossier PAT-4829 ?')
            self.assertEqual(response.status_code, 403)
            model.assert_not_called()
            # Inside the other lab, the same tools read only that lab's schema: this lab's case does not exist there.
            with schema_context('assistant_other'):
                with patch('api.assistant.call_model', side_effect=[call('find_case', reference='PAT-4829'), text('Introuvable.')]) as model:
                    converse([{'role': 'user', 'text': 'PAT-4829 ?'}], 'MANAGER', 'Other laboratory')
                self.assertEqual(tool_result(model.call_args_list[1].args[0])['found'], 0)
                with patch('api.assistant.call_model', side_effect=[call('search_cases', text='Atlas'), text('Rien.')]) as model:
                    converse([{'role': 'user', 'text': 'Cabinet Atlas ?'}], 'MANAGER', 'Other laboratory')
                self.assertEqual(tool_result(model.call_args_list[1].args[0])['total'], 0)
            with patch('api.assistant.call_model', side_effect=[call('find_case', reference='PAT-4829'), text('Trouvé.')]) as model:
                converse([{'role': 'user', 'text': 'PAT-4829 ?'}], 'MANAGER', 'Lab')
            self.assertEqual(tool_result(model.call_args_list[1].args[0])['found'], 1)  # still visible in its own lab
        finally:
            with schema_context('public'):
                PlatformAccount.objects.filter(pk=other_manager.pk).update(laboratory=None, is_active=False)  # lets the lab be dropped
                with connection.cursor() as cursor:
                    cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
                other.delete(force_drop=True)
