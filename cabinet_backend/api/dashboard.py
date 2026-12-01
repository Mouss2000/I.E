"""Tenant-local, uncached composition of existing operational and finance reads."""
from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db.models import Count, F, Max, Prefetch, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .analytics import PIPELINE
from .models import (AnalyticsRefreshState, BillingDispute, BillingPeriod, CreditNote, FinanceInvoice,
                     MonthlyBillingSummary, MonthlyFinancialCatalog, Prescription, ReworkCase, StatementLine)
from .payments import receivables
from .permissions import LaboratoryResourcePermission, actor_role
from .planning import case_risk
from .planning_models import PlanningSettings, PlanningTask
from .workflow_spec import STAGES, STEPS

TZ = ZoneInfo('Africa/Casablanca')
ZERO = Decimal('0.00')


class DashboardPermission(LaboratoryResourcePermission):
    def has_permission(self, request, view):
        return super().has_permission(request, view) and actor_role(request) in {'MANAGER', 'COMPTABILITE'}


def finance_summary(now):
    today = timezone.localdate(now, TZ)
    month = today.replace(day=1)
    last_month = BillingPeriod.objects.filter(closed_at__isnull=False).aggregate(month=Max('month'))['month']
    amounts = receivables(today=today)
    state = AnalyticsRefreshState.objects.filter(pipeline=PIPELINE).first()
    refreshed = state.last_success_at if state else None
    return {
        'month': month,
        'billed_this_month': MonthlyBillingSummary.objects.filter(billing_month=month).aggregate(total=Sum('invoiced_total'))['total'] or ZERO,
        'last_closed_month': last_month,
        'invoiced_last_closed_month': (MonthlyFinancialCatalog.objects.filter(closing_month=last_month)
            .aggregate(total=Sum('gross_amount'))['total'] or ZERO) if last_month else ZERO,
        'total_receivables': sum((row['total_due'] for row in amounts), ZERO),
        'over_60_days': sum((row['buckets']['61_90'] + row['buckets']['90_plus'] for row in amounts), ZERO),
        'overpaid_amount': sum((row['overpaid_amount'] for row in amounts), ZERO),
        'open_disputes': BillingDispute.objects.filter(status='OPEN').count(),
        'analytics': {'last_refreshed_at': refreshed,
                      'stale': refreshed is None or now - refreshed > timedelta(minutes=20),
                      'refresh_failed': bool(state and state.last_error)},
    }


def operations_summary(now):
    today = timezone.localdate(now, TZ)
    week_end = today + timedelta(days=6-today.weekday())
    settings = PlanningSettings.objects.filter(pk=1).first() or PlanningSettings()
    task_query = PlanningTask.objects.exclude(status='CANCELLED')
    orders = Prescription.objects.exclude(status='CLOTURE').prefetch_related(
        Prefetch('planning_tasks', queryset=task_query, to_attr='dashboard_tasks'))
    counts = dict.fromkeys((key for key, _ in STAGES), 0)
    late, at_risk = [], []
    paused = blocked = paused_or_blocked = due_today = due_week = active = 0
    for order in orders:
        active += 1
        step = STEPS.get(order.status)
        if step:
            counts[step.stage] += 1
        tasks = [task for task in order.dashboard_tasks if task.production_attempt == order.production_attempt
                 and task.intake_revision == order.intake_revision]
        is_blocked = any(task.workflow_step == order.status and task.status == 'BLOCKED' for task in tasks)
        paused += bool(order.is_paused)
        blocked += is_blocked
        paused_or_blocked += bool(order.is_paused or is_blocked)
        # Delivery risks end at the actual delivery; fitting remains an active case.
        if order.delivered_at:
            continue
        risk = case_risk(order, tasks, now=now, settings=settings)
        due = timezone.localdate(risk['deadline'], TZ)
        due_today += due == today
        due_week += today <= due <= week_end
        row = {'id': str(order.pk), 'patient_ref': order.patient_ref, 'deadline_at': risk['deadline'],
               'projected_end': risk['projected_end'], 'stage_label': dict(STAGES).get(step.stage) if step else '',
               'risk': risk['risk']}
        if risk['risk'] == 'LATE':
            late.append(row)
        elif risk['risk'] == 'AT_RISK':
            at_risk.append(row)
    start = now - timedelta(days=30)
    reworks = ReworkCase.objects.filter(created_at__gte=start, created_at__lte=now).count()
    delivered = Prescription.objects.filter(delivered_at__gte=start, delivered_at__lte=now).count()
    return {
        'active_cases': active, 'stages': [{'key': key, 'label': label, 'count': counts[key]} for key, label in STAGES],
        'late': sorted(late, key=lambda row: (row['deadline_at'], row['id'])),
        'at_risk': sorted(at_risk, key=lambda row: (row['deadline_at'], row['id'])),
        'deliveries_due_today': due_today, 'deliveries_due_this_week': due_week,
        'paused_cases': paused, 'blocked_cases': blocked, 'paused_or_blocked_cases': paused_or_blocked,
        'rework_30_days': {'reworks': reworks, 'delivered': delivered,
                           'rate_percent': round(reworks * 100 / delivered, 1) if delivered else None},
    }


def _wire(value):
    # DRF's default Decimal encoder emits floats; money stays exact on the wire.
    if isinstance(value, Decimal):
        return format(value, '.2f')
    if isinstance(value, dict):
        return {key: _wire(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_wire(item) for item in value]
    return value


@api_view(['GET'])
@permission_classes([DashboardPermission])
def dashboard_summary(request):
    now = timezone.now()
    data = {'as_of': now, 'timezone': 'Africa/Casablanca', 'currency': 'MAD', 'finance': finance_summary(now)}
    if actor_role(request) == 'MANAGER':
        data['operations'] = operations_summary(now)
    response = Response(_wire(data))
    response['Cache-Control'] = 'no-store'
    return response


SERIES_DAYS = {7, 30, 90}
LOAD_DAYS = 7


def _months_back(month, count):
    months = [month]
    for _ in range(count - 1):
        previous = months[-1] - timedelta(days=1)
        months.append(previous.replace(day=1))
    return list(reversed(months))


def daily_series(now, days):
    """Per Casablanca day: orders created, delivered, delivered on time, reworks."""
    today = timezone.localdate(now, TZ)
    first = today - timedelta(days=days - 1)
    start = datetime_at(first)
    created = dict(Prescription.objects.filter(created_at__gte=start, created_at__lte=now)
                   .annotate(day=TruncDate('created_at', tzinfo=TZ)).values('day').annotate(n=Count('pk')).values_list('day', 'n'))
    reworks = dict(ReworkCase.objects.filter(created_at__gte=start, created_at__lte=now)
                   .annotate(day=TruncDate('created_at', tzinfo=TZ)).values('day').annotate(n=Count('pk')).values_list('day', 'n'))
    delivered, on_time = {}, {}
    for delivered_at, delivery_date, deadline_at in (Prescription.objects
            .filter(delivered_at__gte=start, delivered_at__lte=now)
            .values_list('delivered_at', 'delivery_date', 'deadline_at')):
        day = timezone.localdate(delivered_at, TZ)
        delivered[day] = delivered.get(day, 0) + 1
        if delivery_date:
            punctual = day <= delivery_date
        else:
            punctual = deadline_at is not None and delivered_at <= deadline_at
        on_time[day] = on_time.get(day, 0) + punctual
    rows = []
    for offset in range(days):
        day = first + timedelta(days=offset)
        rows.append({'date': day.isoformat(), 'orders_created': created.get(day, 0),
                     'orders_delivered': delivered.get(day, 0), 'delivered_on_time': on_time.get(day, 0),
                     'reworks': reworks.get(day, 0)})
    return rows


def datetime_at(day):
    from datetime import datetime, time
    return datetime.combine(day, time.min, tzinfo=TZ)


def monthly_revenue(now, months=6):
    """Delivery-month revenue from statement lines (excluded lines left out), with invoices and credits."""
    month = timezone.localdate(now, TZ).replace(day=1)
    keys = _months_back(month, months)
    billed = {row['period__month']: row['total'] or ZERO for row in (StatementLine.objects
        .filter(period__month__in=keys, excluded=False).values('period__month')
        .annotate(total=Sum(F('base_amount') + F('express_surcharge'))))}
    invoiced = {row['period__month']: row['total'] or ZERO for row in (FinanceInvoice.objects
        .filter(period__month__in=keys).values('period__month').annotate(total=Sum('total_amount')))}
    credited = {row['invoice__period__month']: row['total'] or ZERO for row in (CreditNote.objects
        .filter(invoice__period__month__in=keys).values('invoice__period__month').annotate(total=Sum('amount')))}
    return [{'month': key.isoformat()[:7], 'billed': billed.get(key, ZERO), 'invoiced': invoiced.get(key, ZERO),
             'net_invoiced': invoiced.get(key, ZERO) - credited.get(key, ZERO)} for key in keys]


def aging_totals(now):
    rows = receivables(today=timezone.localdate(now, TZ))
    keys = ['0_30', '31_60', '61_90', '90_plus']
    return {'not_due': sum((row['not_due'] for row in rows), ZERO),
            **{key: sum((row['buckets'][key] for row in rows), ZERO) for key in keys}}


def team_load(now):
    from .planning_views import employee_workload
    start = datetime_at(timezone.localdate(now, TZ))
    end = start + timedelta(days=LOAD_DAYS)
    tasks = list(PlanningTask.objects.exclude(status__in=['COMPLETED', 'CANCELLED']).select_related('prescription'))
    # Read-only: never create missing settings from a dashboard read.
    rows = employee_workload(start, end, PlanningSettings.objects.filter(pk=1).first() or PlanningSettings(), tasks)
    return [{'employee': row['employee'], 'name': row['name'], 'role': row['role'],
             'planned_minutes': row['planned_minutes'], 'available_minutes': row['available_minutes']}
            for row in rows if row['available']]


@api_view(['GET'])
@permission_classes([DashboardPermission])
def dashboard_series(request):
    try:
        days = int(request.query_params.get('days', 30))
    except (TypeError, ValueError):
        days = 0
    if days not in SERIES_DAYS:
        return Response({'detail': 'Choose a period of 7, 30 or 90 days.'}, status=400)
    now = timezone.now()
    data = {'as_of': now, 'timezone': 'Africa/Casablanca', 'currency': 'MAD', 'days': days,
            'monthly_revenue': monthly_revenue(now), 'aging': aging_totals(now)}
    if actor_role(request) == 'MANAGER':
        data.update(daily=daily_series(now, days), team_load=team_load(now), load_days=LOAD_DAYS,
                    stages=operations_summary(now)['stages'])
    response = Response(_wire(data))
    response['Cache-Control'] = 'no-store'
    return response
