"""Personnel (Step 8.10): one manager-only view over the planner's own employee data.

Contract, start date, availability, skills (EmployeeQualification, which the planner enforces),
weekly hours and absences (EmployeeAvailability) and diplomas/certifications
(EmployeeCertification, record only, never a document). An expired certification is a
warning for the manager; it never blocks the planner, by owner decision.
"""
import secrets
from collections import Counter
from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify
from django_tenants.utils import schema_context
from rest_framework import serializers, viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from .case_serializers import actor_identity
from .models import EmployeeProfile
from .permissions import LaboratoryResourcePermission, actor_role
from .planning import TZ, employee_name, employee_windows, lock_resources, resources_changed
from .planning_models import EQUIPMENT_PHASES, EmployeeAvailability, EmployeeCertification, EmployeeQualification, PlanningSettings, PlanningTask
from .planning_views import employee_workload
from .serializers import EmployeeProfileSerializer

RENEWAL_DAYS = 30
ROLE_LABELS = {'RECEPTION': 'Réception', 'CAO': 'CAO', 'FAO': 'FAO', 'QUALITE': 'Qualité', 'COURSIER': 'Coursier'}


class PersonnelPermission(LaboratoryResourcePermission):
    """Manager only, for reading and writing (personal data)."""
    def has_permission(self, request, view):
        return super().has_permission(request, view) and actor_role(request) == 'MANAGER'


def certification_state(certification, today):
    if certification.expires_on is None:
        return 'PERMANENTE'
    if certification.expires_on < today:
        return 'EXPIREE'
    if certification.expires_on <= today + timedelta(days=RENEWAL_DAYS):
        return 'A_RENOUVELER'
    return 'VALIDE'


class CertificationSerializer(serializers.ModelSerializer):
    state = serializers.SerializerMethodField()

    class Meta:
        model = EmployeeCertification
        fields = ['id', 'employee', 'kind', 'title', 'issuer', 'obtained_on', 'expires_on', 'qualification', 'notes', 'state']
        read_only_fields = ['id', 'state']

    def get_state(self, obj):
        return certification_state(obj, timezone.localdate(timezone.now(), TZ))

    def validate_title(self, value):
        if not value.strip():
            raise ValidationError('Indiquez l’intitulé du diplôme ou de la certification.')
        return value.strip()

    def validate(self, attrs):
        obtained = attrs.get('obtained_on', getattr(self.instance, 'obtained_on', None))
        expires = attrs.get('expires_on', getattr(self.instance, 'expires_on', None))
        if obtained and obtained > timezone.localdate(timezone.now(), TZ):
            raise ValidationError('La date d’obtention ne peut pas être dans le futur.')
        if obtained and expires and expires < obtained:
            raise ValidationError('La date d’expiration précède la date d’obtention.')
        return attrs


class CertificationViewSet(viewsets.ModelViewSet):
    permission_classes = [PersonnelPermission]
    serializer_class = CertificationSerializer
    queryset = EmployeeCertification.objects.all()
    pagination_class = None

    def get_queryset(self):
        query = super().get_queryset()
        if self.request.query_params.get('employee'):
            try:
                query = query.filter(employee_id=int(self.request.query_params['employee']))
            except ValueError as exc:
                raise ValidationError('Identifiant du collaborateur invalide.') from exc
        return query


def presence(employee, now, today, settings):
    if (not employee.is_available or not employee.user.is_active
            or (employee.platform_account_id and not employee.platform_account.is_active)):
        return {'status': 'INDISPONIBLE', 'label': 'Indisponible', 'detail': 'Marqué indisponible pour le planning'}
    absence = next((rule for rule in employee.planning_availability.all()
                    if rule.availability_type == 'ABSENCE' and rule.starts_at <= now < rule.ends_at), None)
    if absence:
        return {'status': 'ABSENT', 'label': 'Absent', 'detail': f'Jusqu’au {absence.ends_at.astimezone(TZ):%d/%m à %H:%M}'}
    windows = employee_windows(employee, today, settings)
    hours = ', '.join(f'{start:%H:%M}–{end:%H:%M}' for start, end in windows)
    if any(start <= now < end for start, end in windows):
        return {'status': 'EN_POSTE', 'label': 'En poste', 'detail': hours}
    if any(start > now for start, _ in windows):
        return {'status': 'ATTENDU', 'label': 'Attendu', 'detail': hours}
    if windows:
        return {'status': 'HORS_HORAIRE', 'label': 'Journée terminée', 'detail': hours}
    return {'status': 'REPOS', 'label': 'Repos', 'detail': 'Aucun horaire aujourd’hui'}


def seniority_months(hire_date, today):
    months = (today.year - hire_date.year) * 12 + today.month - hire_date.month - (today.day < hire_date.day)
    return max(0, months)


def employee_row(employee, now, today, settings, load, open_tasks, tasks=()):
    qualifications = [{'id': q.pk, 'qualification': q.qualification, 'proficiency_level': q.proficiency_level,
                       'valid_until': q.valid_until, 'expired': bool(q.valid_until and q.valid_until < today)}
                      for q in sorted(employee.planning_qualifications.all(), key=lambda q: q.qualification)]
    records = list(employee.certifications.all())
    certifications = CertificationSerializer(records, many=True).data
    active_skills = {q['qualification'] for q in qualifications if not q['expired']}
    warnings = []
    for cert in records:
        state = certification_state(cert, today)
        if state == 'EXPIREE':
            text = f'« {cert.title} » expirée le {cert.expires_on:%d/%m/%Y}.'
            if cert.qualification in active_skills:
                text += f' La compétence « {cert.qualification} » reste utilisée par le planning : vérifiez avant d’affecter.'
            warnings.append({'level': 'critical', 'text': text})
        elif state == 'A_RENOUVELER':
            warnings.append({'level': 'warning', 'text': f'« {cert.title} » expire le {cert.expires_on:%d/%m/%Y} : à renouveler.'})
    for q in qualifications:
        if q['expired']:
            warnings.append({'level': 'warning', 'text': f'Compétence « {q["qualification"]} » expirée le {q["valid_until"]:%d/%m/%Y} : le planning ne l’affecte plus à ces tâches.'})
    rules = list(employee.planning_availability.all())
    shifts = sorted(({'id': r.pk, 'weekday': r.weekday, 'start_time': r.start_time, 'end_time': r.end_time}
                     for r in rules if r.availability_type == 'SHIFT'
                     and (r.effective_until is None or r.effective_until >= today)), key=lambda s: (s['weekday'], s['start_time']))
    absences = [{'id': r.pk, 'starts_at': r.starts_at, 'ends_at': r.ends_at, 'notes': r.notes}
                for r in sorted(rules, key=lambda r: r.starts_at or now)
                if r.availability_type == 'ABSENCE' and r.ends_at > now and r.starts_at < now + timedelta(days=30)]
    state = presence(employee, now, today, settings)
    # Step 8.11: not-started tasks this person cannot take now (absent, unavailable or in conflict).
    away = state['status'] in {'ABSENT', 'INDISPONIBLE'}
    to_reassign = [{'id': str(t.pk), 'title': t.title, 'patient_ref': t.prescription.patient_ref,
                    'required_role': t.required_role, 'planned_start': t.planned_start, 'locked': t.locked,
                    'reason': t.blocking_reason or ('Collaborateur absent ou indisponible' if away else '')}
                   for t in tasks if t.status not in {'IN_PROGRESS', 'PAUSED'} and not t.resource_phase in EQUIPMENT_PHASES
                   and (away or t.blocking_reason)]
    if to_reassign:
        warnings.append({'level': 'critical', 'text': f'{len(to_reassign)} tâche(s) à réaffecter : ouvrez la fiche pour voir les remplaçants proposés.'})
    secondary = [r for r in (employee.secondary_roles or []) if r != employee.role]
    return {
        'id': employee.pk, 'name': employee_name(employee), 'role': employee.role, 'role_label': ROLE_LABELS.get(employee.role, employee.role),
        'secondary_roles': secondary, 'secondary_labels': [ROLE_LABELS.get(r, r) for r in secondary], 'to_reassign': to_reassign,
        'contract_type': employee.contract_type, 'hire_date': employee.hire_date, 'seniority_months': seniority_months(employee.hire_date, today),
        'is_available': employee.is_available, 'account': employee.platform_account.name if employee.platform_account_id else None,
        'platform_account': employee.platform_account_id,
        'presence': state, 'shifts': shifts, 'absences': absences,
        'qualifications': qualifications, 'certifications': certifications,
        'load': {key: (load or {}).get(key) for key in ('utilization', 'planned_minutes', 'available_minutes')},
        'open_tasks': open_tasks, 'warnings': warnings,
    }


def _employees():
    return (EmployeeProfile.objects.select_related('user', 'platform_account')
            .prefetch_related('planning_qualifications', 'planning_availability', 'certifications'))


def _context(now):
    today = now.astimezone(TZ).date()
    # Read-only: never create the singleton settings from a GET.
    settings = PlanningSettings.objects.filter(pk=1).first() or PlanningSettings()
    week_start = datetime.combine(today - timedelta(days=today.weekday()), time.min, tzinfo=TZ)
    open_tasks = list(PlanningTask.objects.exclude(status__in=['COMPLETED', 'CANCELLED']).select_related('prescription'))
    load = {row['employee']: row for row in employee_workload(week_start, week_start + timedelta(days=7), settings, open_tasks)}
    counts = Counter(task.assigned_employee_id for task in open_tasks if task.assigned_employee_id)
    by_employee = {}
    for task in open_tasks:
        if task.assigned_employee_id:
            by_employee.setdefault(task.assigned_employee_id, []).append(task)
    return today, settings, load, counts, by_employee


@api_view(['GET'])
@permission_classes([PersonnelPermission])
def personnel_view(request):
    now = timezone.now()
    today, settings, load, counts, by_employee = _context(now)
    rows = [employee_row(e, now, today, settings, load.get(e.pk), counts[e.pk], by_employee.get(e.pk, ())) for e in _employees().order_by('role', 'pk')]
    rule_skills = {skill for rule in (settings.step_rules or {}).values() if isinstance(rule, dict) for skill in rule.get('qualifications', [])}
    skills = sorted({q['qualification'] for row in rows for q in row['qualifications']} | rule_skills)
    summary = {
        'headcount': len(rows),
        'on_duty': sum(row['presence']['status'] == 'EN_POSTE' for row in rows),
        'absent': sum(row['presence']['status'] in {'ABSENT', 'INDISPONIBLE'} for row in rows),
        'renewals': sum(cert['state'] in {'EXPIREE', 'A_RENOUVELER'} for row in rows for cert in row['certifications']),
        'to_reassign': sum(len(row['to_reassign']) for row in rows),
    }
    # A resource change asks the worker to replan; the screen refreshes until it has caught up.
    # With no open task there is nothing to replan, even if the revision moved.
    pending = (settings.revision > settings.applied_revision
               and PlanningTask.objects.exclude(status__in=['COMPLETED', 'CANCELLED']).exists())
    response = Response({'date': today, 'employees': rows, 'skills': skills, 'summary': summary, 'planning_pending': pending})
    response['Cache-Control'] = 'no-store'
    return response


class SkillInput(serializers.Serializer):
    qualification = serializers.SlugField(max_length=64)
    proficiency_level = serializers.IntegerField(min_value=1, max_value=5, default=3)
    valid_until = serializers.DateField(required=False, allow_null=True)


class ShiftInput(serializers.Serializer):
    weekday = serializers.IntegerField(min_value=0, max_value=6)
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()

    def validate(self, attrs):
        if attrs['start_time'] >= attrs['end_time']:
            raise ValidationError('L’heure de fin doit suivre l’heure de début.')
        return attrs


class CertificationInput(serializers.Serializer):
    kind = serializers.ChoiceField(EmployeeCertification.KINDS, default='CERTIFICATION')
    title = serializers.CharField(max_length=160)
    issuer = serializers.CharField(max_length=160, required=False, allow_blank=True, default='')
    obtained_on = serializers.DateField()
    expires_on = serializers.DateField(required=False, allow_null=True)
    qualification = serializers.SlugField(max_length=64, required=False, allow_blank=True, default='')


class OnboardSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=80)
    last_name = serializers.CharField(max_length=80)
    role = serializers.ChoiceField(EmployeeProfile.Role.choices)
    secondary_roles = serializers.ListField(child=serializers.ChoiceField(['RECEPTION', 'CAO', 'FAO', 'QUALITE']), required=False, default=list)
    contract_type = serializers.ChoiceField(EmployeeProfile.ContractType.choices)
    hire_date = serializers.DateField()
    platform_account = serializers.IntegerField(required=False, allow_null=True)
    qualifications = SkillInput(many=True, required=False, default=list)
    shifts = ShiftInput(many=True, required=False, default=list)
    certifications = CertificationInput(many=True, required=False, default=list)

    def validate(self, attrs):
        if not attrs['first_name'].strip() or not attrs['last_name'].strip():
            raise ValidationError('Indiquez le prénom et le nom.')
        skills = [item['qualification'] for item in attrs['qualifications']]
        if len(skills) != len(set(skills)):
            raise ValidationError('Chaque compétence ne peut être saisie qu’une fois.')
        by_day = {}
        for shift in attrs['shifts']:
            for other in by_day.get(shift['weekday'], []):
                if shift['start_time'] < other['end_time'] and other['start_time'] < shift['end_time']:
                    raise ValidationError('Deux horaires se chevauchent le même jour.')
            by_day.setdefault(shift['weekday'], []).append(shift)
        for cert in attrs['certifications']:
            CertificationSerializer().validate({'obtained_on': cert['obtained_on'], 'expires_on': cert.get('expires_on')})
        return attrs


@api_view(['POST'])
@permission_classes([PersonnelPermission])
def onboard_view(request):
    """Create a collaborator in one step: identity, contract, skills, weekly hours, certifications."""
    data = OnboardSerializer(data=request.data)
    data.is_valid(raise_exception=True)
    values = data.validated_data
    first, last = values['first_name'].strip(), values['last_name'].strip()
    with transaction.atomic():
        anchor = lock_resources()
        with schema_context('public'):
            # Identity for the planner only; signing in still needs a platform account (administrator).
            base = slugify(f'{first} {last}')[:40] or 'collaborateur'
            user = get_user_model().objects.create(
                username=f'{request.tenant.schema_name}-{base}-{secrets.token_hex(3)}'[:150],
                first_name=first, last_name=last, is_active=True, password=make_password(None))
        profile = EmployeeProfileSerializer(data={
            'user': user.pk, 'platform_account': values.get('platform_account'), 'role': values['role'],
            'secondary_roles': values.get('secondary_roles', []),
            'contract_type': values['contract_type'], 'hire_date': values['hire_date'], 'is_available': True,
        }, context={'request': request})
        profile.is_valid(raise_exception=True)
        employee = profile.save()
        EmployeeQualification.objects.bulk_create(EmployeeQualification(employee=employee, **item) for item in values['qualifications'])
        EmployeeAvailability.objects.bulk_create(EmployeeAvailability(employee=employee, availability_type='SHIFT', **item) for item in values['shifts'])
        EmployeeCertification.objects.bulk_create(EmployeeCertification(employee=employee, **item) for item in values['certifications'])
        resources_changed(actor_identity(request), anchor=anchor, resources_locked=True, kind='RESOURCE_CREATED',
                          model='employeeprofile', id=str(employee.pk))
    now = timezone.now()
    today, settings, load, counts, by_employee = _context(now)
    row = employee_row(_employees().get(pk=employee.pk), now, today, settings, load.get(employee.pk), counts[employee.pk], by_employee.get(employee.pk, ()))
    return Response(row, status=201)
