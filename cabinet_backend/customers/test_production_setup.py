"""Real-application setup: own password change, configurable lab domain, production seed rules."""
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings
from django_tenants.test.cases import TenantTestCase
from rest_framework.test import APIClient

from customers.management.commands.seed_production import LABS, email_for, new_password
from customers.models import AccessLog, PlatformAccount
from customers.views import login_key


class OwnPasswordTests(TenantTestCase):
    def setUp(self):
        from django.contrib.auth.hashers import make_password
        self.client = APIClient(HTTP_HOST=self.get_test_tenant_domain())
        self.password = 'Atlas-4821-Cedre'
        self.account = PlatformAccount.objects.create(name='Dentiste test', login_key='dentistetest', role='DENTIST',
                                                      password_hash=make_password(self.password))

    def login(self, password=None):
        response = self.client.post('/platform/login/', {'name': 'Dentiste test', 'password': password or self.password}, format='json')
        return response

    def test_changes_own_password_and_signs_out_other_sessions(self):
        other = APIClient(HTTP_HOST=self.get_test_tenant_domain())
        other_token = self.login().data['token']
        token = self.login().data['token']
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        response = self.client.post('/platform/me/password/', {'current_password': self.password, 'new_password': 'Riad-9035-Toubkal'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.client.get('/platform/dentist/orders/').status_code, 200)  # this session stays valid
        other.credentials(HTTP_AUTHORIZATION=f'Bearer {other_token}')
        self.assertEqual(other.get('/platform/dentist/orders/').status_code, 401)  # the other one is signed out
        self.client.credentials()
        self.assertEqual(self.login().status_code, 401)
        self.assertEqual(self.login('Riad-9035-Toubkal').status_code, 200)
        self.assertTrue(AccessLog.objects.filter(account=self.account, event='PASSWORD_CHANGE', success=True).exists())

    def test_refuses_wrong_current_weak_or_same_password_and_anonymous(self):
        self.assertIn(self.client.post('/platform/me/password/', {'current_password': self.password, 'new_password': 'Riad-9035-Toubkal'}, format='json').status_code, (401, 403))
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.login().data["token"]}')
        for current, new in [('wrong-password', 'Riad-9035-Toubkal'), (self.password, '12345678'), (self.password, 'short'), (self.password, self.password)]:
            response = self.client.post('/platform/me/password/', {'current_password': current, 'new_password': new}, format='json')
            self.assertEqual(response.status_code, 400, (current, new))
        self.client.credentials()
        self.assertEqual(self.login().status_code, 200)  # unchanged


class ProductionSeedRuleTests(SimpleTestCase):
    def test_seed_plan_is_unique_varied_and_complete(self):
        names = [name for lab in LABS for name, *_ in lab['staff']] + [d for lab in LABS for d in lab['dentists']]
        self.assertEqual(len(names), 39)
        self.assertEqual(len({login_key(n) for n in names}), 39)  # every login name is unique
        for lab in LABS:
            posts = [post for _, _, post, *_ in lab['staff']]
            self.assertEqual(len(lab['staff']), 10)
            self.assertEqual(sorted(posts), sorted(['MANAGER', 'COMPTABILITE', 'RECEPTION', 'CAO', 'CAO', 'FAO', 'FAO', 'FAO', 'QUALITE', 'COURSIER']))
            self.assertEqual(sum(bool(secondary) for *_, secondary, _, _ in [(s[0], s[1], s[2], s[3], s[4], s[5]) for s in lab['staff']]), 1)
            self.assertEqual(len(lab['dentists']), 3)

    def test_emails_never_reach_a_real_domain_and_passwords_are_unique(self):
        self.assertEqual(email_for('Fatima Zahra Kettani', 'ainsebaa.example'), 'fatima.zahra.kettani@ainsebaa.example')
        self.assertEqual(email_for('Dr Adil Fassi Fihri', 'cabinet-fihri.example'), 'adil.fassi.fihri@cabinet-fihri.example')
        passwords = {new_password() for _ in range(200)}
        self.assertEqual(len(passwords), 200)
        self.assertTrue(all(len(p) >= 12 for p in passwords))

    @override_settings(CABINET_SIMULATION=True)
    def test_refuses_the_simulation(self):
        with self.assertRaisesMessage(CommandError, 'simulation'):
            call_command('seed_production')

    @override_settings(CABINET_SIMULATION=False)
    def test_refuses_any_other_database(self):
        with self.assertRaisesMessage(CommandError, 'gestion_labo'):
            call_command('seed_production')


class PasswordHelpAndForcedChangeTests(TenantTestCase):
    def setUp(self):
        from django.contrib.auth.hashers import make_password
        self.client = APIClient(HTTP_HOST=self.get_test_tenant_domain())
        h = make_password('Admin-1234-Atlas')
        self.admin = PlatformAccount.objects.create(name='Admin', login_key='admin', role='ADMIN', password_hash=h)
        self.dentist = PlatformAccount.objects.create(name='Dentiste oubli', login_key=login_key('Dentiste oubli'), role='DENTIST', password_hash=h)

    def login(self, name, password, role=None):
        body = {'name': name, 'password': password, **({'role': role} if role else {})}
        return self.client.post('/platform/login/', body, format='json')

    def test_forgotten_password_creates_one_request_and_never_reveals_accounts(self):
        from customers.models import SupportTicket
        known = self.client.post('/platform/password-help/', {'name': 'Dentiste oubli', 'role': 'DENTIST'}, format='json')
        unknown = self.client.post('/platform/password-help/', {'name': 'Personne inconnue', 'role': 'DENTIST'}, format='json')
        self.assertEqual((known.status_code, unknown.status_code), (200, 200))
        self.assertEqual(known.data, unknown.data)  # same answer either way
        self.client.post('/platform/password-help/', {'name': 'Dentiste oubli', 'role': 'DENTIST'}, format='json')
        self.assertEqual(SupportTicket.objects.filter(account=self.dentist, subject='Mot de passe oublié').count(), 1)

    def test_admin_reset_forces_a_change_before_anything_else(self):
        from customers.models import SupportTicket
        self.client.post('/platform/password-help/', {'name': 'Dentiste oubli', 'role': 'DENTIST'}, format='json')
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.login('Admin', 'Admin-1234-Atlas', 'ADMIN').data['token']}")
        temporary = self.client.post(f'/platform/accounts/{self.dentist.pk}/reset-password/', format='json').data['temporary_password']
        self.assertEqual(SupportTicket.objects.get(account=self.dentist).status, 'RESOLVED')
        self.client.credentials()
        session = self.login('Dentiste oubli', temporary, 'DENTIST')
        self.assertTrue(session.data['account']['must_change_password'])
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {session.data['token']}")
        self.assertEqual(self.client.get('/platform/dentist/orders/').status_code, 403)  # blocked until changed
        changed = self.client.post('/platform/me/password/', {'current_password': temporary, 'new_password': 'Ziz-5521-Ifrane'}, format='json')
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertEqual(self.client.get('/platform/dentist/orders/').status_code, 200)
        self.dentist.refresh_from_db()
        self.assertFalse(self.dentist.must_change_password)
