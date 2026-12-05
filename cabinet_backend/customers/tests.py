from api.models import PartnerClinic
from django.contrib.auth.hashers import check_password
from django_tenants.test.cases import TenantTestCase
from django_tenants.utils import schema_context
from rest_framework.test import APIClient
from .models import Domain, PlatformAccount, AccessLog
import uuid


class PlatformTests(TenantTestCase):
    @classmethod
    def setup_tenant(cls, tenant):
        tenant.name = 'Laboratoire test'

    def setUp(self):
        from django.contrib.auth.hashers import make_password
        self.client = APIClient(HTTP_HOST=self.get_test_tenant_domain())
        self.password = 'secure-test-pass'
        h = make_password(self.password)
        self.admin = PlatformAccount.objects.create(name='Admin', login_key='admin', role='ADMIN', password_hash=h)
        self.dentist = PlatformAccount.objects.create(name='Dentiste 1', login_key='dentiste1', role='DENTIST', password_hash=h)
        self.other = PlatformAccount.objects.create(name='Dentiste 2', login_key='dentiste2', role='DENTIST', password_hash=h)
        self.worker = PlatformAccount.objects.create(name='Labo 1 - Mohamed', login_key='labo1mohamed', role='LAB', laboratory=self.tenant, password_hash=h)

    def login(self, name, password=None):
        response = self.client.post('/platform/login/', {'name': name, 'password': password or self.password}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {response.data["token"]}')
        return response.data

    def test_name_routing_and_login_logs(self):
        login = self.login('  LABO 1 – Mohamed ')
        self.assertEqual(login['account']['laboratory_id'], self.tenant.schema_name)
        self.assertEqual(login['account']['role'], 'LAB')
        self.assertEqual(self.client.get('/api/prescriptions/').status_code, 200)
        self.assertEqual(self.client.post('/platform/logout/').status_code, 204)
        self.assertEqual(self.client.post('/platform/login/', {'name': 'unknown'}, format='json').status_code, 401)
        self.assertTrue(AccessLog.objects.filter(event='LOGIN', success=False).exists())
        self.assertTrue(AccessLog.objects.filter(event='LOGOUT', account=self.worker).exists())

    def post_login(self, name, password=None, **extra):
        return self.client.post('/platform/login/', {'name': name, 'password': password or self.password, **extra}, format='json')

    def test_login_by_email_or_name_only_the_account_gives_space_and_laboratory(self):
        self.worker.email = 'Mohamed.Lab@example.com'; self.worker.save()
        for identifier in ['mohamed.lab@EXAMPLE.com', '  Mohamed  ', 'Labo 1 - Mohamed']:
            with self.subTest(identifier=identifier):
                response = self.post_login(identifier)
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual((response.data['account']['id'], response.data['account']['role'], response.data['account']['laboratory_id']),
                                 (self.worker.pk, 'LAB', self.tenant.schema_name))
        # A role or laboratory sent by an old page is ignored: it cannot redirect the sign-in.
        self.assertEqual(self.post_login('Dentiste 1', role='LAB', laboratory='unknown').data['account']['id'], self.dentist.pk)
        self.worker.is_active = False; self.worker.save()
        self.assertEqual(self.post_login('mohamed.lab@example.com').status_code, 401)

    def test_login_failures_all_look_the_same(self):
        self.worker.email = 'mohamed@example.com'; self.worker.save()
        answers = [self.post_login('mohamed@example.com', password='wrong-password'), self.post_login('nobody@example.com'),
                   self.post_login(''), self.post_login('Mohamed', password='wrong-password')]
        for response in answers:
            self.assertEqual((response.status_code, response.data['detail']), (401, 'Identification ou mot de passe incorrect.'))

    def test_login_rejects_ambiguous_names_and_inactive_laboratories(self):
        from .models import Client
        with schema_context('public'):
            other = Client(schema_name='otherlogin', name='Labo 2', is_active=True)
            other.auto_create_schema = False  # only the account's laboratory link is needed
            other.save()
        from django.contrib.auth.hashers import make_password
        PlatformAccount.objects.create(name='Labo 2 - Mohamed', login_key='labo2mohamed', role='LAB', laboratory=other,
                                       password_hash=make_password(self.password))
        self.assertEqual(self.post_login('Mohamed').status_code, 401)  # two labs have a « Mohamed »: the full name is needed
        self.assertEqual(self.post_login('Labo 1 - Mohamed').status_code, 200)
        with schema_context('public'):
            Client.objects.filter(pk=self.tenant.pk).update(is_active=False)
        self.assertEqual(self.post_login('Labo 1 - Mohamed').status_code, 401)
        with schema_context('public'):
            Client.objects.filter(pk=self.tenant.pk).update(is_active=True)

    def test_laboratory_list_is_not_public_and_emails_are_unique(self):
        self.assertEqual(self.client.get('/platform/laboratories/').status_code, 401)
        self.login('Dentiste 1')
        self.assertEqual(self.client.get('/platform/laboratories/').status_code, 200)
        self.dentist.email = 'dentiste1@example.com'; self.dentist.save()
        self.client.credentials()
        self.login('Admin')
        duplicate = self.client.post('/platform/accounts/', {'name': 'Labo test - Nadia', 'email': 'DENTISTE1@example.com',
                                                             'role': 'LAB', 'laboratory': self.tenant.pk}, format='json')
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn('email', duplicate.data)

    def test_admin_permissions_account_assignment_and_deactivation(self):
        self.assertIn(self.client.get('/platform/accounts/').status_code, [401, 403])
        self.login('Dentiste 1')
        self.assertEqual(self.client.get('/platform/accounts/').status_code, 403)
        self.assertEqual(self.client.post('/platform/laboratories/', {'name': 'Forbidden', 'identifier': 'forbidden'}, format='json').status_code, 403)
        self.login('Admin')
        response = self.client.post('/platform/accounts/', {'name': 'Labo test - Sara', 'role': 'LAB', 'laboratory': self.tenant.pk}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        account_id = response.data['id']
        self.assertNotIn('password_hash', response.data)
        self.assertEqual(self.client.post('/platform/accounts/', {'name': 'Labo test Sara', 'role': 'LAB', 'laboratory': self.tenant.pk}, format='json').status_code, 400)
        self.assertEqual(self.client.post('/platform/accounts/', {'name': 'No lab', 'role': 'LAB'}, format='json').status_code, 400)
        self.assertEqual(self.client.patch(f'/platform/accounts/{account_id}/', {'is_active': False}, format='json').status_code, 200)
        self.assertIn(self.client.post('/platform/login/', {'name': 'Labo test - Sara', 'password': 'any'}, format='json').status_code, [400, 401])
        self.assertEqual(self.client.patch(f'/platform/accounts/{self.admin.pk}/', {'is_active': False}, format='json').status_code, 400)

    def test_password_reset_hash_and_session_expiry(self):
        old_token = self.login('Dentiste 1')['token']
        self.login('Admin')
        response = self.client.post(f'/platform/accounts/{self.dentist.pk}/reset-password/')
        self.assertEqual(response.status_code, 200, response.data)
        self.dentist.refresh_from_db()
        self.assertTrue(check_password(response.data['temporary_password'], self.dentist.password_hash))
        self.assertNotIn(response.data['temporary_password'], str(list(AccessLog.objects.values())))
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {old_token}')
        self.assertIn(self.client.get('/platform/dentist/orders/').status_code, [401, 403])
        self.assertEqual(self.client.post('/platform/login/',
            {'name': 'Dentiste 1', 'password': self.password}, format='json').status_code, 401)
        self.login('Dentiste 1', password=response.data['temporary_password'])
        # A temporary password only opens the "choose your password" step (owner decision, 29 Nov).
        self.assertEqual(self.client.get('/platform/dentist/orders/').status_code, 403)
        changed = self.client.post('/platform/me/password/', {'current_password': response.data['temporary_password'],
                                                              'new_password': 'Sebou-7734-Medina'}, format='json')
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertEqual(self.client.get('/platform/dentist/orders/').status_code, 200)

    def test_lab_creation_and_order_isolation(self):
        self.login('Admin')
        created = self.client.post('/platform/laboratories/', {'name': 'Autre labo', 'identifier': 'otherlab'}, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        self.assertTrue(Domain.objects.filter(domain='otherlab.localhost').exists())
        self.assertEqual(self.client.post('/platform/laboratories/', {'name': 'Duplicate', 'identifier': 'otherlab'}, format='json').status_code, 400)
        self.login('Labo 1 - Mohamed')
        self.assertEqual(self.client.get('/api/prescriptions/', HTTP_HOST='otherlab.localhost').status_code, 403)
        self.login('Dentiste 1')
        with schema_context('otherlab'):
            clinic = PartnerClinic.objects.create(name='Other Clinic', pickup_address='123 Road', platform_dentist=self.dentist)
        payload = {'laboratory_id': 'otherlab', 'patient_ref': 'QA-ROUTING', 'dentist_name': 'Spoofed', 'tooth_number': 11, 'shade': 'A2', 'material': 'Zircone', 'disinfected': True, 'clinical_items': [{'tooth_number': 11, 'function': 'Couronne', 'form': 'Anatomique', 'shade': 'A2', 'material': 'Zircone'}], 'partner_clinic': clinic.pk}
        order = self.client.post('/platform/dentist/orders/', payload, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()))
        self.assertEqual(order.status_code, 201, order.data)
        self.assertEqual(order.data['dentist_name'], self.dentist.name)
        self.assertEqual(order.data['laboratory_id'], 'otherlab')
        from api.models import Prescription
        self.assertEqual(Prescription.objects.count(), 0)
        with schema_context('otherlab'):
            self.assertEqual(Prescription.objects.get().dentist_account_id, self.dentist.pk)
        self.assertEqual(len(self.client.get('/platform/dentist/orders/').data), 1)
        self.login('Dentiste 2')
        self.assertEqual(self.client.get('/platform/dentist/orders/').data, [])
        self.assertEqual(self.client.get('/api/prescriptions/').status_code, 403)

    def test_dentist_receives_workflow_descriptors_without_other_cases_or_workstation_notes(self):
        from api.models import Prescription
        with schema_context(self.tenant.schema_name):
            for owner in [self.dentist, self.other]:
                Prescription.objects.create(patient_ref='DESCRIPTOR-' + str(owner.pk),
                    dentist_name=owner.name, dentist_account=owner, tooth_number=11,
                    shade='A1', material='E-Max', disinfected=True,
                    impression_type='PHYSIQUE', production_method='CFAO',
                    workstation_notes={'CAO': 'Internal CAD note', 'RECEPTION': 'Internal intake note'})
        self.login('Dentiste 1')
        response = self.client.get('/platform/dentist/orders/')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data), 1)
        row = response.data[0]
        self.assertEqual(row['patient_ref'], 'DESCRIPTOR-' + str(self.dentist.pk))
        self.assertEqual(row['current_step']['kind'], 'ACCEPT')
        self.assertEqual(row['current_step']['next_key'], row['next_status'])
        self.assertTrue(row['stages'])
        self.assertEqual(row['rework_restart_options'], [])
        self.assertEqual(row['workstation_notes'], {})
        self.assertNotIn('Internal CAD note', str(response.data))
        self.assertNotIn('can_operate', row['current_step'])
        self.assertNotIn('delivery_pin', row)
        self.assertNotIn('delivery_pin_hash', row)
        self.assertNotIn('qr_nonce', row)

    def test_technical_support_and_overview(self):
        self.login('Dentiste 1')
        created = self.client.post('/platform/support/', {'subject': 'Test technique', 'message': 'Description du problème'}, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        self.login('Dentiste 2')
        self.assertEqual(self.client.get('/platform/support/').data, [])
        self.assertEqual(self.client.patch(f'/platform/support/{created.data["id"]}/', {'status': 'RESOLVED'}, format='json').status_code, 403)
        self.login('Admin')
        self.assertEqual(len(self.client.get('/platform/support/').data), 1)
        self.assertEqual(self.client.get('/platform/overview/').data['open_tickets'], 1)
        self.assertEqual(self.client.patch(f'/platform/support/{created.data["id"]}/', {'status': 'RESOLVED'}, format='json').status_code, 200)
        self.assertEqual(self.client.get('/platform/overview/').data['open_tickets'], 0)
        self.assertEqual(self.client.get('/platform/logs/').status_code, 200)

    def test_accounts_patch_does_not_revoke_sessions_when_sensitive_fields_unchanged(self):
        dentist_token = self.login('Dentiste 1')['token']
        self.login('Admin')
        # Admin updates name only; sensitive fields untouched
        response = self.client.patch(f'/platform/accounts/{self.dentist.pk}/', {'name': 'Dentiste 1 Modifie'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        # Dentist session is STILL valid
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {dentist_token}')
        self.assertEqual(self.client.get('/platform/dentist/orders/').status_code, 200)

        # Admin changes role to LAB (sensitive change)
        self.login('Admin')
        response = self.client.patch(f'/platform/accounts/{self.dentist.pk}/', {'role': 'LAB', 'laboratory': self.tenant.pk}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        # Dentist session is now REVOKED
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {dentist_token}')
        self.assertIn(self.client.get('/platform/dentist/orders/').status_code, [401, 403])

    def test_dentist_attachment_download_and_isolation(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.login('Dentiste 1')
        clinic = PartnerClinic.objects.create(name='Clinic 1', pickup_address='123 St', platform_dentist=self.dentist)
        payload = {
            'laboratory_id': self.tenant.schema_name, 'patient_ref': 'ATTACH-1', 'dentist_name': self.dentist.name,
            'tooth_number': 11, 'shade': 'A2', 'material': 'Zircone', 'disinfected': True,
            'clinical_items': [{'tooth_number': 11, 'function': 'Couronne', 'form': 'Anatomique', 'shade': 'A2', 'material': 'Zircone'}],
            'partner_clinic': clinic.pk,
        }
        order_res = self.client.post('/platform/dentist/orders/', payload, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()))
        self.assertEqual(order_res.status_code, 201, order_res.data)
        order_id = order_res.data['id']

        # Upload STL attachment
        stl_file = SimpleUploadedFile('scan.stl', b'solid a\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid a\n')
        upload_res = self.client.post(f'/platform/dentist/orders/{self.tenant.schema_name}/{order_id}/attachments/',
                                     {'kind': 'STL', 'file': stl_file}, format='multipart')
        self.assertEqual(upload_res.status_code, 201, upload_res.data)
        attachment_id = upload_res.data['id']

        # Dentist downloads their own attachment
        download_res = self.client.get(f'/platform/dentist/orders/{self.tenant.schema_name}/{order_id}/attachment/{attachment_id}/')
        self.assertEqual(download_res.status_code, 200)

        # Other dentist cannot download
        self.login('Dentiste 2')
        other_res = self.client.get(f'/platform/dentist/orders/{self.tenant.schema_name}/{order_id}/attachment/{attachment_id}/')
        self.assertEqual(other_res.status_code, 404)

    def test_guided_prescription_rules_and_classified_remarks(self):
        self.login('Dentiste 1')
        clinic = PartnerClinic.objects.create(name='Guided clinic', pickup_address='1 Rue Test', platform_dentist=self.dentist)

        def order(items, remarks=None, ref='GUIDED'):
            payload = {'laboratory_id': self.tenant.schema_name, 'patient_ref': ref, 'disinfected': True,
                       'partner_clinic': clinic.pk, 'clinical_items': items}
            if remarks is not None:
                payload['dentist_remarks'] = remarks
            return self.client.post('/platform/dentist/orders/', payload, format='json', HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()))

        def item(tooth, function, form='Anatomique', material='Zircone'):
            return {'tooth_number': tooth, 'function': function, 'form': form, 'shade': 'A2', 'material': material}

        rejected = [
            ([item(11, 'Facette', material='Zircone')], None, 'Choose a material allowed for Facette (tooth 11).'),
            ([item(11, 'Inlay / Onlay', form='Pontique', material='E-Max')], None, 'Choose a form allowed for Inlay / Onlay (tooth 11).'),
            ([item(11, 'Provisoire', material='Zircone')], None, 'Choose a material allowed for Provisoire (tooth 11).'),
            ([item(11, 'Bridge (élément)')], None, 'A bridge needs at least two elements.'),
            ([item(36, 'Couronne sur implant')], [{'category': 'OCCLUSION', 'text': 'Contacts légers'}],
             'Describe the implant (system, diameter, connection) for an implant crown.'),
        ]
        for items, remarks, message in rejected:
            with self.subTest(message=message):
                response = order(items, remarks)
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, str(response.data))
        for remarks in [[{'category': 'COULEUR', 'text': 'x'}], [{'category': 'AUTRE', 'text': '  '}],
                        [{'category': 'AUTRE', 'text': 'x' * 501}], [{'category': 'AUTRE', 'text': 'x'}] * 11]:
            self.assertEqual(order([item(11, 'Couronne')], remarks).status_code, 400)

        response = order([item(36, 'Couronne sur implant'), item(14, 'Bridge (élément)', material='Céramo-Métal'),
                          item(15, 'Bridge (élément)', form='Pontique', material='Céramo-Métal'),
                          item(11, 'Gouttière nocturne', form='Libre', material='Provisoire Résine')],
                         [{'category': 'IMPLANT', 'text': '  Straumann BL 4.1 RC  '}, {'category': 'ESTHETIQUE', 'text': 'Translucide'}], ref='GUIDED-OK')
        self.assertEqual(response.status_code, 201, response.data)
        # Implant crown = material + 600 MAD supplement: 1800 + bridge 2 x 800 + resin 200.
        self.assertEqual(response.data['total_price'], '3600.00')
        self.assertEqual(sorted(i['base_amount'] for i in response.data['clinical_items']), ['1800.00', '200.00', '800.00', '800.00'])
        self.assertEqual(self.client.get('/platform/pricing/').data['implant_supplement'], '600')
        self.assertEqual(response.data['dentist_remarks'], [{'category': 'IMPLANT', 'text': 'Straumann BL 4.1 RC'},
                                                            {'category': 'ESTHETIQUE', 'text': 'Translucide'}])
        from django_tenants.utils import schema_context
        from api.models import Prescription
        with schema_context(self.tenant.schema_name):
            stored = Prescription.objects.get(pk=response.data['id'])
            self.assertEqual(stored.dentist_remarks[0], {'category': 'IMPLANT', 'text': 'Straumann BL 4.1 RC'})
            self.assertEqual(stored.clinical_items.count(), 4)
        # Without remarks the payload is accepted as before.
        self.assertEqual(order([item(11, 'Couronne')], ref='GUIDED-PLAIN').status_code, 201)
