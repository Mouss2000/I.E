import io
import uuid
import zipfile
from datetime import date, datetime, timedelta, timezone as utc
from unittest.mock import patch
from xml.etree import ElementTree

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import override_settings
from django_tenants.test.cases import TenantTestCase
from django_tenants.utils import schema_context
from rest_framework.test import APIClient

from customers.models import PlatformAccount
from .billing import close_period
from .models import PartnerClinic, Prescription
from .test_support import WorkflowFixtures

NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}


def read_workbook(content):
    """Return {sheet name: [[cell text, ...], ...]} using only the standard library."""
    book = zipfile.ZipFile(io.BytesIO(content))
    names = [sheet.get('name') for sheet in ElementTree.fromstring(book.read('xl/workbook.xml')).find('m:sheets', NS)]
    result = {}
    for index, name in enumerate(names, start=1):
        root = ElementTree.fromstring(book.read(f'xl/worksheets/sheet{index}.xml'))
        rows = []
        for row in root.iter('{%s}row' % NS['m']):
            cells = {}
            for cell in row:
                column = ''.join(ch for ch in cell.get('r') if ch.isalpha())
                text = cell.find('m:is/m:t', NS)
                value = cell.find('m:v', NS)
                cells[column] = text.text if text is not None else value.text if value is not None else ''
            width = max((ord(c) - 64 for c in cells), default=0)
            rows.append([cells.get(chr(65 + i), '') for i in range(width)])
        result[name] = rows
    return result


@override_settings(OUTBOX_PUBLISH_ON_COMMIT=False, EXTERNAL_DELIVERY_ENABLED=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ExcelExportTests(WorkflowFixtures, TenantTestCase):
    @classmethod
    def setup_tenant(cls, tenant):
        tenant.name = 'Excel export lab'

    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        with schema_context('public'):
            self.manager = get_user_model().objects.create_user(username='excel-manager', is_superuser=True)
            self.dentist = PlatformAccount.objects.create(name='Excel dentist', login_key='excel-dentist', role='DENTIST')
        self.client = APIClient(HTTP_HOST=self.get_test_tenant_domain())
        self.client.force_authenticate(self.manager)
        self.clinic = PartnerClinic.objects.create(name='Cabinet <Rif> & Fils', pickup_address='Test address',
                                                   contact_phone='000', platform_dentist=self.dentist)
        with patch('django.utils.timezone.now', return_value=datetime(2026, 1, 5, 12, tzinfo=utc.utc)):
            self.order = Prescription.objects.create(patient_ref='=HYPERLINK("x")', dentist_name='Dr Excel',
                tooth_number=11, shade='A2', material='Zircone', disinfected=True, total_price='1200.00',
                base_amount='1200.00', partner_clinic=self.clinic, dentist_account=self.dentist, accepted=True,
                impression_type='NUMERIQUE', intake_version=1)
        with patch('django.utils.timezone.now', return_value=datetime(2026, 10, 10, 12, tzinfo=utc.utc)):
            self.deliver_case(self.order, pin=self.order._new_delivery_pin)
        self.invoice = close_period(self.order.statement_line.period_id, 'test:accountant')
        response = self.client.post('/api/billing/payments/', {
            'clinic': self.clinic.pk, 'method': 'CHEQUE', 'amount': '500.00', 'received_on': '2026-11-20',
            'reference': 'CH-77', 'bank': 'Banque test',
            'allocations': [{'invoice': str(self.invoice.pk), 'amount': '500.00'}]},
            format='json', HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()))
        self.assertEqual(response.status_code, 201, response.data)

    def test_workbook_has_cases_invoices_and_payments_sheets(self):
        response = self.client.get('/api/exports/excel/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        self.assertIn(f'gestion-labo-{self.tenant.schema_name}-', response['Content-Disposition'])
        self.assertEqual(response['Cache-Control'], 'no-store')
        book = read_workbook(response.content)
        self.assertEqual(list(book), ['Cas', 'Factures', 'Paiements'])
        cases, invoices, payments = book['Cas'], book['Factures'], book['Paiements']
        self.assertEqual(cases[0][:3], ['N° dossier', 'Réf. patient', 'Cabinet'])
        self.assertEqual(len(cases), 2)
        # Text that looks like a formula stays an inline string, never an executable formula.
        self.assertEqual(cases[1][1], '=HYPERLINK("x")')
        self.assertNotIn(b'<f>', zipfile.ZipFile(io.BytesIO(response.content)).read('xl/worksheets/sheet1.xml'))
        self.assertEqual(cases[1][2], 'Cabinet <Rif> & Fils')
        self.assertEqual(cases[1][14], '1200.00')
        self.assertEqual(invoices[1][0], self.invoice.number)
        self.assertEqual(invoices[1][2], '10/2026')
        self.assertEqual([invoices[1][7], invoices[1][8], invoices[1][10], invoices[1][12]],
                         ['1200.00', '500.00', '700.00', 'Partielle'])
        self.assertEqual(payments[1][1:4], ['Cabinet <Rif> & Fils', 'Chèque', 'CH-77'])
        self.assertEqual(payments[1][6], '500.00')
        self.assertEqual(payments[1][7], self.invoice.number)
        self.assertEqual(payments[1][8], 'Encaissé')
        # Dates are real spreadsheet dates (serial numbers), so Excel can sort and filter them.
        self.assertEqual(payments[1][0], str((date(2026, 11, 20) - date(1899, 12, 30)).days))

    def test_month_filter_and_validation(self):
        book = read_workbook(self.client.get('/api/exports/excel/?month=2026-11').content)
        self.assertEqual([len(book[name]) for name in book], [1, 1, 2])
        book = read_workbook(self.client.get('/api/exports/excel/?month=2026-10').content)
        self.assertEqual([len(book[name]) for name in book], [1, 2, 1])
        book = read_workbook(self.client.get('/api/exports/excel/?month=2026-01').content)
        self.assertEqual([len(book[name]) for name in book], [2, 1, 1])
        for bad in ['2026-13', '2026-1', 'nov', '2026-11-01']:
            response = self.client.get('/api/exports/excel/', {'month': bad})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.data, {'month': ['Use the YYYY-MM month format.']})

    def test_only_manager_and_accounting_can_export(self):
        for role in ['COMPTABILITE', 'RECEPTION', 'CAO', 'QUALITE', 'COURIER', 'DENTIST']:
            with self.subTest(role=role):
                with schema_context('public'):
                    account = PlatformAccount.objects.create(name='Excel ' + role, login_key='excel-role-' + role.lower(),
                        role=role if role in {'DENTIST', 'COURIER'} else 'LAB',
                        workstation_role=role if role not in {'DENTIST', 'COURIER'} else 'MANAGER',
                        laboratory=self.tenant if role != 'DENTIST' else None)
                self.client.force_authenticate(account)
                self.assertEqual(self.client.get('/api/exports/excel/').status_code, 200 if role == 'COMPTABILITE' else 403)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get('/api/exports/excel/').status_code, 401)


class ImplantPricingTests(TenantTestCase):
    def test_implant_supplement_applies_per_implant_crown_including_manual_quotes(self):
        from decimal import Decimal
        from .pricing import price_items
        items = [{'material': 'Zircone', 'function': 'Couronne sur implant'}, {'material': 'E-Max', 'function': 'Couronne'},
                 {'material': 'Zircone'}]
        self.assertEqual(price_items(items, 'STANDARD'), (Decimal('4500.00'), Decimal('0')))
        self.assertEqual([item['base_amount'] for item in items], [Decimal('1800'), Decimal('1500'), Decimal('1200')])
        self.assertEqual(price_items([{'material': 'Zircone', 'function': 'Couronne sur implant'}], 'EXPRESS'),
                         (Decimal('1800.00'), Decimal('540.00')))
        self.assertEqual(price_items([{'material': 'Zircone', 'function': 'Couronne sur implant'}], 'NEXT_DAY', '100'),
                         (Decimal('1800.00'), Decimal('100.00')))
