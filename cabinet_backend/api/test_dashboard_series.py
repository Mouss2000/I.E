"""Read-only dashboard time series (Step 8.9) against real synthetic workflow evidence."""
from datetime import date, datetime, timedelta, timezone as utc
from unittest.mock import patch
from zoneinfo import ZoneInfo
import uuid

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django_tenants.test.cases import TenantTestCase
from django_tenants.utils import schema_context
from rest_framework.test import APIClient
from customers.models import PlatformAccount

from .billing import close_period
from .models import PartnerClinic, Prescription, StatementLine
from .planning_models import PlanningSettings
from .test_support import WorkflowFixtures

NOW = datetime(2026, 11, 25, 12, tzinfo=utc.utc)


@override_settings(OUTBOX_PUBLISH_ON_COMMIT=False, EXTERNAL_DELIVERY_ENABLED=False)
class DashboardSeriesTests(WorkflowFixtures, TenantTestCase):
    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        clock = patch('django.utils.timezone.now', return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        self.manager = self.account('MANAGER')
        self.client = APIClient(HTTP_HOST=self.get_test_tenant_domain())
        self.client.force_authenticate(self.manager)
        self.clinic = PartnerClinic.objects.create(name='Series clinic', pickup_address='Synthetic address')

    def account(self, role):
        with schema_context('public'):
            return PlatformAccount.objects.create(name='Series '+role, login_key='series-'+uuid.uuid4().hex,
                role='DENTIST' if role == 'DENTIST' else 'LAB', workstation_role=role if role != 'DENTIST' else '',
                laboratory=self.tenant if role != 'DENTIST' else None)

    def order(self, created=NOW, **values):
        with patch('django.utils.timezone.now', return_value=created):
            return Prescription.objects.create(patient_ref='SERIES-'+uuid.uuid4().hex[:8], dentist_name='Synthetic dentist',
                tooth_number=11, shade='A2', material='Zircone', disinfected=True, total_price='1000.00',
                base_amount='1000.00', accepted=True, impression_type='NUMERIQUE', intake_version=1,
                partner_clinic=self.clinic, **values)

    def deliver_at(self, order, when):
        with patch('django.utils.timezone.now', return_value=when):
            self.deliver_case(order)
        order.refresh_from_db()
        return order

    def series(self, days=30, account=None, status=200):
        if account:
            self.client.force_authenticate(account)
        response = self.client.get(f'/api/dashboard/series/?days={days}')
        self.assertEqual(response.status_code, status, getattr(response, 'data', None))
        if status == 200:
            self.assertEqual(response['Cache-Control'], 'no-store')
        return response.data

    def test_role_matrix_period_validation_and_finance_subset(self):
        data = self.series()
        self.assertEqual(set(data) >= {'daily', 'team_load', 'stages', 'monthly_revenue', 'aging', 'load_days'}, True)
        self.assertEqual(len(data['daily']), 30)
        self.assertEqual(len(self.series(days=7)['daily']), 7)
        self.assertEqual(len(data['monthly_revenue']), 6)
        accounting = self.series(account=self.account('COMPTABILITE'))
        self.assertIn('monthly_revenue', accounting); self.assertIn('aging', accounting)
        for hidden in ['daily', 'team_load', 'stages']:
            self.assertNotIn(hidden, accounting)
        self.client.force_authenticate(self.manager)
        self.series(days=14, status=400)
        self.series(days='x', status=400)
        for role in ['FAO', 'RECEPTION', 'QUALITE', 'CAO']:
            self.series(account=self.account(role), status=403)

    def test_daily_counts_use_casablanca_days_and_on_time_against_the_confirmed_date(self):
        on_time = self.order(created=NOW - timedelta(days=5), delivery_date=date(2026, 11, 25))
        late = self.order(created=NOW - timedelta(days=5), delivery_date=date(2026, 11, 20))
        # Day bucketing follows the Africa/Casablanca rules of the installed tz database
        # (its UTC offset varies by year/season); the expected day is computed the same way.
        boundary = datetime(2026, 11, 24, 23, 30, tzinfo=utc.utc)
        boundary_day = boundary.astimezone(ZoneInfo('Africa/Casablanca')).date().isoformat()
        delivered = [self.deliver_at(on_time, boundary), self.deliver_at(late, datetime(2026, 11, 25, 9, tzinfo=utc.utc))]
        tz = ZoneInfo('Africa/Casablanca')
        # The workflow confirms its own delivery date at planning; punctuality is judged against it.
        expected_on_time = sum(order.delivered_at.astimezone(tz).date() <= order.delivery_date for order in delivered)
        rows = {row['date']: row for row in self.series(days=7)['daily']}
        self.assertEqual(sum(row['orders_delivered'] for row in rows.values()), 2)
        self.assertEqual(sum(row['delivered_on_time'] for row in rows.values()), expected_on_time)
        self.assertEqual(rows[boundary_day]['orders_delivered'], 2 if boundary_day == '2026-11-25' else 1)
        self.assertEqual(rows['2026-11-25']['orders_delivered'], 2 if boundary_day == '2026-11-25' else 1)
        self.assertEqual(rows['2026-11-20']['orders_created'], 2)
        self.assertEqual(sorted(rows)[-1], '2026-11-25')

    def test_monthly_revenue_leaves_out_excluded_lines_and_reports_invoices(self):
        october = datetime(2026, 10, 10, 12, tzinfo=utc.utc)
        kept = self.deliver_at(self.order(created=october - timedelta(days=5)), october)
        dropped = self.deliver_at(self.order(created=october - timedelta(days=5)), october)
        StatementLine.objects.filter(prescription=dropped).update(excluded=True, dispute_reason='Synthetic exclusion')
        close_period(StatementLine.objects.get(prescription=kept).period_id, 'test:series')
        months = {row['month']: row for row in self.series()['monthly_revenue']}
        self.assertEqual(months['2026-10']['billed'], '1000.00')
        self.assertEqual(months['2026-10']['invoiced'], '1000.00')
        self.assertEqual(months['2026-10']['net_invoiced'], '1000.00')
        self.assertEqual(months['2026-11']['billed'], '0.00')
        self.assertEqual(list(months)[0], '2026-06')

    def test_read_writes_nothing_creates_no_settings_and_stays_bounded(self):
        for _ in range(3):
            self.deliver_at(self.order(created=NOW - timedelta(days=3)), NOW - timedelta(days=1))
        settings_before = PlanningSettings.objects.count()
        with CaptureQueriesContext(connection) as small:
            self.series()
        for _ in range(3):
            self.deliver_at(self.order(created=NOW - timedelta(days=3)), NOW - timedelta(days=1))
        with CaptureQueriesContext(connection) as larger:
            self.series()
        writes = [q['sql'] for q in larger if q['sql'].lstrip().upper().startswith(('INSERT', 'UPDATE', 'DELETE'))]
        self.assertEqual(writes, [])
        self.assertEqual(PlanningSettings.objects.count(), settings_before)
        # Daily/revenue blocks aggregate in SQL: more cases must not add per-case queries there.
        self.assertLessEqual(len(larger), len(small) + 12)
