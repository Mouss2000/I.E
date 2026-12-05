"""AI helper ("Assistant IA") backed by any OpenAI-compatible chat API (Groq by default).

The model never touches the database: it can only call the read-only tools below, each one scoped
to the caller's laboratory and role. Actions are never executed here; the helper may only *propose*
one (Replanifier), and the user confirms it in the interface through the normal, permission-checked API.
Only short, already anonymised case data (patient_ref = PAT-xxxx, Loi 09-08) is sent to the model.
"""
import json
import logging
import re
import urllib.error
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db.models import Prefetch, Q
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .permissions import TenantMemberPermission, actor_role

logger = logging.getLogger(__name__)

MAX_MESSAGES = 8          # conversation turns kept (the browser holds the history)
MAX_CHARS = 1000          # per user message
ASSISTANT_CHARS = 1500    # earlier answers sent back as context are cut to this
MAX_TOOL_ROUNDS = 4       # tool calls per question
MAX_ROWS = 10             # rows per tool result: keeps prompts small and fast
RATE_LIMIT = 20           # questions per account ...
RATE_WINDOW = 600         # ... per 10 minutes, to stay inside the provider's free quota
CLOSED = ('LIVRE', 'ESSAYAGE', 'CLOTURE')
FINANCE_ROLES = {'MANAGER', 'COMPTABILITE'}


class AssistantError(Exception):
    pass


# ---------------------------------------------------------------- tools (read only)

def _day(value):
    return timezone.localtime(value).strftime('%Y-%m-%d %H:%M') if value else None


def _status(order):
    from .workflow import LABELS
    return LABELS.get(order.status, order.status)


def _current_tasks(order):
    return [t for t in order.assistant_tasks if t.production_attempt == order.production_attempt
            and t.intake_revision == order.intake_revision]


def _orders():
    from .models import Prescription
    from .planning_models import PlanningTask
    tasks = PlanningTask.objects.exclude(status='CANCELLED').select_related('assigned_employee__user', 'assigned_employee__platform_account')
    return (Prescription.objects.select_related('partner_clinic')
            .prefetch_related(Prefetch('planning_tasks', queryset=tasks.order_by('sequence'), to_attr='assistant_tasks')))


def find_case(reference):
    from .planning import case_risk, employee_name
    reference = str(reference or '').strip()[:60]
    if not reference:
        return {'error': 'Référence manquante.'}
    query = _orders()
    rows = list(query.filter(patient_ref__iexact=reference)[:MAX_ROWS]) or list(
        query.filter(patient_ref__icontains=reference).order_by('-created_at')[:5])
    cases = []
    for order in rows:
        tasks = _current_tasks(order)
        open_case = order.status not in CLOSED
        risk = case_risk(order, tasks) if open_case and not order.delivered_at else None
        cases.append({
            'reference': order.patient_ref, 'status': _status(order), 'dentist': order.dentist_name,
            'clinic': order.partner_clinic.name if order.partner_clinic else None, 'material': order.material,
            'service': order.get_delivery_service_display(), 'created': _day(order.created_at),
            'deadline': _day(risk['deadline']) if risk else None, 'projected_end': _day(risk['projected_end']) if risk else None,
            'risk': risk['risk'] if risk else None, 'paused': order.is_paused,
            'delivered': _day(order.delivered_at),
            'tasks': [{'step': t.title, 'status': t.status,
                       'technician': employee_name(t.assigned_employee) if t.assigned_employee else None,
                       'planned_start': _day(t.planned_start), 'planned_end': _day(t.planned_end),
                       'waiting_reason': t.blocking_reason or None}
                      for t in tasks if t.status not in ('COMPLETED',)][:8],
        })
    return {'found': len(cases), 'cases': cases}


def search_cases(text='', scope='all', days=None):
    query = _orders()
    text = str(text or '').strip()[:100]
    if text:
        query = query.filter(Q(patient_ref__icontains=text) | Q(dentist_name__icontains=text)
                             | Q(partner_clinic__name__icontains=text) | Q(material__icontains=text)
                             | Q(clinical_items__function__icontains=text)).distinct()
    if scope == 'open':
        query = query.exclude(status__in=CLOSED)
    elif scope == 'closed':
        query = query.filter(status__in=CLOSED)
    try:
        days = int(days) if days else None
    except (TypeError, ValueError):
        days = None
    if days:
        query = query.filter(created_at__gte=timezone.now() - timedelta(days=min(days, 3650)))
    total = query.count()
    rows = query.order_by('-created_at')[:MAX_ROWS]
    return {'total': total, 'shown': min(total, MAX_ROWS), 'cases': [
        {'reference': o.patient_ref, 'status': _status(o), 'dentist': o.dentist_name,
         'clinic': o.partner_clinic.name if o.partner_clinic else None, 'material': o.material,
         'created': _day(o.created_at), 'delivered': _day(o.delivered_at)} for o in rows]}


def lab_summary():
    from .dashboard import operations_summary
    data = operations_summary(timezone.now())
    short = lambda rows: [{'reference': r['patient_ref'], 'deadline': _day(r['deadline_at']),
                           'projected_end': _day(r['projected_end']), 'stage': r['stage_label']} for r in rows[:MAX_ROWS]]
    return {'active_cases': data['active_cases'], 'late_total': len(data['late']), 'late': short(data['late']),
            'at_risk_total': len(data['at_risk']), 'at_risk': short(data['at_risk']),
            'due_today': data['deliveries_due_today'], 'due_this_week': data['deliveries_due_this_week'],
            'paused': data['paused_cases'], 'waiting': data['blocked_cases'],
            'stages': {s['label']: s['count'] for s in data['stages'] if s['count']},
            'rework_30_days': data['rework_30_days']}


def team_workload():
    from .dashboard import team_load
    return {'period': 'next 7 days', 'team': [
        {'name': r['name'], 'role': r['role'], 'planned_hours': round(r['planned_minutes'] / 60, 1),
         'available_hours': round(r['available_minutes'] / 60, 1),
         'load_percent': round(r['planned_minutes'] * 100 / r['available_minutes']) if r['available_minutes'] else None}
        for r in team_load(timezone.now())]}


def billing_summary():
    from .dashboard import finance_summary
    from .payments import receivables
    money = lambda value: format(value, '.2f')
    data = finance_summary(timezone.now())
    clinics = sorted(receivables(today=timezone.localdate()), key=lambda r: r['total_due'], reverse=True)[:MAX_ROWS]
    return {'currency': 'MAD', 'billed_this_month': money(data['billed_this_month']),
            'total_receivables': money(data['total_receivables']), 'over_60_days': money(data['over_60_days']),
            'open_disputes': data['open_disputes'],
            'clinics': [{'clinic': r['clinic'], 'due': money(r['total_due']), 'oldest_overdue_days': r['oldest_overdue_days']}
                        for r in clinics if r['total_due']]}


def propose_replan():
    return {'proposed': True, 'note': "Bouton de confirmation affiché à l'utilisateur ; rien n'est lancé sans son clic."}



def personnel_overview():
    from .personnel import ROLE_LABELS, _context, _employees, employee_row
    now = timezone.now()
    today, plan, load, counts, by_employee = _context(now)
    rows = [employee_row(e, now, today, plan, load.get(e.pk), counts[e.pk], by_employee.get(e.pk, ()))
            for e in _employees().order_by('role', 'pk')]
    return {'date': str(today), 'headcount': len(rows), 'team': [
        {'name': r['name'], 'role': r['role_label'],
         'other_posts': r['secondary_labels'], 'contract': r['contract_type'], 'seniority_months': r['seniority_months'],
         'presence': f"{r['presence']['label']} ({r['presence']['detail']})",
         'load_percent_this_week': round(r['load']['utilization']) if r['load'].get('utilization') is not None else None,
         'open_tasks': r['open_tasks'], 'tasks_to_reassign': len(r['to_reassign']),
         'absences_next_30_days': [f"{_day(a['starts_at'])} -> {_day(a['ends_at'])}" for a in r['absences']][:3],
         'warnings': [w['text'] for w in r['warnings']][:4]} for r in rows][:30]}


def expiring_certifications(days=60):
    from .personnel import certification_state
    from .planning import employee_name
    from .planning_models import EmployeeCertification, EmployeeQualification
    try:
        days = max(0, min(int(days), 365))
    except (TypeError, ValueError):
        days = 60
    today = timezone.localdate()
    limit = today + timedelta(days=days)
    certs = (EmployeeCertification.objects.select_related('employee__user', 'employee__platform_account')
             .filter(expires_on__lte=limit).order_by('expires_on'))
    skills = (EmployeeQualification.objects.select_related('employee__user', 'employee__platform_account')
              .filter(valid_until__lte=limit).order_by('valid_until'))
    return {'today': str(today), 'window_days': days,
            'certifications_total': certs.count(), 'certifications': [
                {'person': employee_name(c.employee), 'title': c.title, 'kind': c.get_kind_display(), 'issuer': c.issuer or None,
                 'expires_on': str(c.expires_on), 'state': {'EXPIREE': 'expirée', 'A_RENOUVELER': 'à renouveler'}.get(
                     certification_state(c, today), 'valide')} for c in certs[:MAX_ROWS * 2]],
            'skills_total': skills.count(), 'skills': [
                {'person': employee_name(q.employee), 'skill': q.qualification, 'valid_until': str(q.valid_until),
                 'expired': q.valid_until < today} for q in skills[:MAX_ROWS]],
            'note': "Une certification expirée avertit seulement ; une compétence expirée retire la personne de ces tâches dans le planning."}


def equipment_and_stock():
    from .alerts import _qty
    from .models import Inventory, Machine
    machines = list(Machine.objects.all())
    items = list(Inventory.objects.order_by('material_name'))
    low = [i for i in items if i.is_low_stock]
    return {'machines_total': len(machines),
            'machines_not_active': sum(m.status != 'ACTIF' for m in machines),
            'machines': [{'name': m.name, 'type': m.get_machine_type_display(), 'capacity': m.capacity,
                          'status': {'ACTIF': 'en service', 'MAINTENANCE': 'en maintenance', 'PANNE': 'en panne'}.get(m.status, m.status)}
                         for m in machines][:20],
            'materials_total': len(items), 'low_stock_total': len(low),
            'low_stock': [{'material': i.material_name, 'quantity': f'{_qty(i.quantity)} {i.get_unit_display()}',
                           'alert_threshold': f'{_qty(i.alert_threshold)} {i.get_unit_display()}'} for i in low][:MAX_ROWS * 2]}


def lab_configuration():
    from .laboratory_models import LaboratoryProfile
    from .planning_models import PlanningSettings
    from .pricing import BASE_PRICES, EXPRESS_RATE, IMPLANT_SUPPLEMENT, IMPLANT_WORK_TYPE
    profile = LaboratoryProfile.objects.filter(pk=1).first() or LaboratoryProfile()
    plan = PlanningSettings.objects.filter(pk=1).first() or PlanningSettings()
    legal = {'legal_name': profile.legal_name, 'address': profile.address, 'city': profile.city, 'phone': profile.phone,
             'email': profile.email, 'ice': profile.ice, 'identifiant_fiscal': profile.identifiant_fiscal,
             'registre_commerce': profile.registre_commerce, 'patente': profile.patente}
    days = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']
    return {'laboratory': {**{k: v or None for k, v in legal.items()}, 'stamp_uploaded': bool(profile.stamp_storage_name)},
            'missing_for_invoices': [k for k, v in legal.items() if not v] + ([] if profile.stamp_storage_name else ['stamp']),
            'working_hours': {'days': [days[d] for d in sorted(plan.working_days or []) if 0 <= d < 7],
                              'open': plan.open_time.strftime('%H:%M'), 'close': plan.close_time.strftime('%H:%M'),
                              'break': f"{plan.break_start:%H:%M}-{plan.break_end:%H:%M}", 'planning_horizon_days': plan.horizon_days},
            'tariffs_mad': {name: format(price, '.2f') for name, price in BASE_PRICES.items()},
            'express_surcharge_percent': int(EXPRESS_RATE * 100),
            'implant_supplement_mad': f'{IMPLANT_WORK_TYPE}: +{IMPLANT_SUPPLEMENT}',
            'where_to_change': 'Configuration (laboratoire, tarifs) et Planning (horaires).'}


STR = {'type': 'string'}
TOOLS = {
    'find_case': (find_case, set(), 'Statut, échéance, retard et tâches (technicien, dates, motif d’attente) d’un dossier par sa référence.',
                  {'reference': {**STR, 'description': 'Référence du dossier, ex. PAT-4829 ou PRO-261203-12'}}, ['reference']),
    'search_cases': (search_cases, set(), 'Recherche de dossiers (en cours ou historique) par texte : référence, dentiste, cabinet, matériau ou type de travail.',
                     {'text': STR, 'scope': {**STR, 'enum': ['open', 'closed', 'all']},
                      'days': {'type': 'integer', 'description': 'Créés dans les N derniers jours'}}, []),
    'lab_summary': (lab_summary, {'MANAGER'}, 'Résumé du jour : dossiers actifs, en retard, à risque, livraisons dues, en pause, en attente, reprises.', {}, []),
    'team_workload': (team_workload, {'MANAGER'}, 'Charge planifiée de chaque technicien sur les 7 prochains jours.', {}, []),
    'billing_summary': (billing_summary, FINANCE_ROLES, 'Facturation : facturé ce mois, créances totales et > 60 jours, litiges, montants dus par cabinet.', {}, []),
    'personnel_overview': (personnel_overview, {'MANAGER'}, 'Personnel : présence du jour, absences à venir, contrat, ancienneté, charge, tâches à réaffecter et alertes par personne.', {}, []),
    'expiring_certifications': (expiring_certifications, {'MANAGER'}, 'Certifications et compétences du personnel expirées ou qui expirent dans les N prochains jours.',
                                {'days': {'type': 'integer', 'description': 'Fenêtre en jours (défaut 60)'}}, []),
    'equipment_and_stock': (equipment_and_stock, {'MANAGER'}, 'Équipements (machines, capacité, en service / maintenance / panne) et matières en stock bas.', {}, []),
    'lab_configuration': (lab_configuration, {'MANAGER'}, 'Configuration du laboratoire : identité légale (ICE, IF, RC, patente, cachet), horaires de travail, tarifs et suppléments.', {}, []),
    'propose_replan': (propose_replan, {'MANAGER'}, 'Propose de relancer la replanification du laboratoire (l’utilisateur confirme par un bouton).', {}, []),
}


def tools_for(role):
    return [name for name, (_, roles, *_rest) in TOOLS.items() if not roles or role in roles]


def run_tool(name, args, role):
    if name not in tools_for(role):
        return {'error': 'Outil non autorisé pour ce poste.'}
    function, _, _, params, _ = TOOLS[name]
    args = {key: value for key, value in (args or {}).items() if key in params}
    try:
        return function(**args)
    except Exception:  # a tool failure must not end the conversation
        logger.exception('Assistant tool %s failed', name)
        return {'error': 'Lecture impossible pour le moment.'}


# ---------------------------------------------------------------- model (OpenAI-compatible chat API)

def system_prompt(role, lab_name):
    today = timezone.localdate().strftime('%A %d %B %Y')
    return (
        f"Tu es l'Assistant IA de Gestion Labo, logiciel d'un laboratoire de prothèse dentaire au Maroc ({lab_name}). "
        f"Nous sommes le {today}. L'utilisateur est au poste {role}.\n"
        "Règles :\n"
        "- Réponds dans la langue de l'utilisateur (français, darija ou anglais), en phrases courtes, en texte simple "
        "(listes avec « - », pas de tableaux ni de gras).\n"
        "- Pour tout fait sur les dossiers, le planning, l'équipe ou la facturation, utilise les outils. N'invente jamais "
        "un chiffre, une date ou une référence. Si un outil ne renvoie rien, dis-le.\n"
        "- Quand un outil renvoie un total (late_total, at_risk_total, total), donne toujours ce total d'abord, puis précise "
        "que tu montres seulement les plus urgents ou les plus récents (ex. « 120 dossiers en retard, voici les 10 plus urgents »).\n"
        "- Tu ne modifies aucune donnée. Ne parle du bouton « Confirmer la replanification » que si tu as appelé propose_replan "
        "dans cette réponse ; sinon, propose de le faire si c'est utile. Pour toute autre action, explique où la faire dans l'application.\n"
        "- Si une information n'est pas accessible à ce poste, dis-le simplement.\n"
        "- Personnel, certifications, équipements, stock et configuration du laboratoire sont réservés au responsable (MANAGER) : "
        "à un autre poste, dis que ces informations passent par le responsable.\n"
        "Repères de l'application : À faire (file de travail du poste), Commandes (dossiers et « Historique complet »), "
        "Planning (calendrier, charge, bouton Replanifier), Mon planning (technicien), Stocks et lots, Personnel, "
        "Facturation (relevés, périodes, paiements), Tableau de bord (graphiques), Configuration (tarifs, laboratoire). "
        "Une reprise (contrôle qualité refusé) se déclare depuis le dossier dans Commandes. "
        "Statuts « en attente » : étapes qui attendent une validation externe (expédition, coursier, dentiste)."
    )


def declarations(role):
    return [{'type': 'function', 'function': {
        'name': name, 'description': TOOLS[name][2],
        'parameters': {'type': 'object', 'properties': TOOLS[name][3], 'required': TOOLS[name][4]}}}
        for name in tools_for(role)]


def call_model(body):
    """One chat/completions request. Isolated so tests can replace it."""
    request = urllib.request.Request(
        settings.LLM_BASE_URL.rstrip('/') + '/chat/completions', data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
        method='POST', headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {settings.LLM_API_KEY}',
                                'User-Agent': 'GestionLabo-Assistant/1.0'})
    try:
        with urllib.request.urlopen(request, timeout=settings.LLM_TIMEOUT) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        logger.warning('Assistant model HTTP %s: %s', exc.code, exc.read()[:300])
        raise AssistantError('quota' if exc.code == 429 else 'service') from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        logger.warning('Assistant model unreachable: %s', exc)
        raise AssistantError('service') from exc


def plain(text):
    """The panel shows plain text: drop Markdown bold/headings the model may add anyway."""
    text = re.sub(r'\*\*(.+?)\*\*|__(.+?)__', lambda m: m.group(1) or m.group(2), text)
    return re.sub(r'(?m)^#{1,6}\s+', '', text).strip()


def _arguments(raw):
    try:
        value = json.loads(raw or '{}')
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def converse(messages, role, lab_name):
    history = [{'role': 'system', 'content': system_prompt(role, lab_name)}]
    history += [{'role': m['role'], 'content': m['text']} for m in messages]
    body = {'model': settings.LLM_MODEL, 'tools': declarations(role), 'tool_choice': 'auto',
            'temperature': 0.2, 'max_completion_tokens': 2048}
    if settings.LLM_MODEL.startswith('openai/gpt-oss'):
        body['reasoning_effort'] = 'low'  # short questions: keep answers fast and inside the free quota
    used, proposals = [], []
    for _ in range(MAX_TOOL_ROUNDS + 1):
        data = call_model({**body, 'messages': history})
        message = ((data.get('choices') or [{}])[0]).get('message') or {}
        calls = [c for c in message.get('tool_calls') or [] if c.get('function')]
        if not calls:
            text = plain(message.get('content') or '')
            return text or "Je n'ai pas de réponse pour cette question.", used, proposals
        history.append({'role': 'assistant', 'content': message.get('content') or '', 'tool_calls': calls})
        for call in calls:
            name = call['function'].get('name', '')
            result = run_tool(name, _arguments(call['function'].get('arguments')), role)
            used.append(name)
            if name == 'propose_replan' and 'error' not in result and 'replan' not in proposals:
                proposals.append('replan')
            history.append({'role': 'tool', 'tool_call_id': call.get('id', ''),
                            'content': json.dumps(result, ensure_ascii=False, default=str)})
    return "La question demande trop d'étapes. Reformulez-la plus simplement.", used, proposals


# ---------------------------------------------------------------- endpoint

LAB_ROLES = {'MANAGER', 'RECEPTION', 'CAO', 'FAO', 'QUALITE', 'COMPTABILITE'}


class AssistantPermission(TenantMemberPermission):
    """Every laboratory post may ask (couriers and dentists may not); tools are then narrowed by role."""
    def has_permission(self, request, view):
        return super().has_permission(request, view) and actor_role(request) in LAB_ROLES


def _messages(payload):
    rows = payload.get('messages') if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        return None, 'Posez une question.'
    clean = []
    for row in rows[-MAX_MESSAGES:]:
        if not isinstance(row, dict) or row.get('role') not in ('user', 'assistant') or not isinstance(row.get('text'), str):
            return None, 'Conversation invalide.'
        text = row['text'].strip()
        if row['role'] == 'assistant':
            text = text[:ASSISTANT_CHARS]  # an earlier answer may be long: keep its start as context
        elif len(text) > MAX_CHARS:
            return None, f'Message trop long ({MAX_CHARS} caractères maximum).'
        if text:
            clean.append({'role': row['role'], 'text': text})
    if not clean or clean[-1]['role'] != 'user':
        return None, 'Posez une question.'
    while clean[0]['role'] != 'user':  # conversations start with the user
        clean.pop(0)
    return clean, None


def _log(request, question, used):
    from customers.models import AccessLog, PlatformAccount
    account = request.user if isinstance(request.user, PlatformAccount) else None
    name = account.name if account else getattr(request.user, 'username', 'Utilisateur')
    try:
        AccessLog.objects.create(account=account, name=name[:150], event='ASSISTANT',
                                 details=f"{question[:180]} | {','.join(dict.fromkeys(used)) or '-'}"[:255])
    except Exception:
        logger.warning('Assistant question not logged.', exc_info=True)


@api_view(['POST'])
@permission_classes([AssistantPermission])
def assistant_view(request):
    if not settings.LLM_API_KEY:
        return Response({'detail': "L'assistant IA n'est pas configuré (clé API absente)."}, status=503)
    messages, error = _messages(request.data)
    if error:
        return Response({'detail': error}, status=400)
    key = f'assistant-rate:{request.tenant.schema_name}:{request.user.pk}'
    try:
        count = cache.get_or_set(key, 0, RATE_WINDOW)
        if count >= RATE_LIMIT:
            return Response({'detail': 'Trop de questions en peu de temps. Réessayez dans quelques minutes.'}, status=429)
        cache.incr(key)
    except Exception:
        logger.warning('Assistant rate limit unavailable.', exc_info=True)
    role = actor_role(request)
    try:
        reply, used, proposals = converse(messages, role, request.tenant.name)
    except AssistantError as exc:
        detail = ("Le quota gratuit de l'assistant est atteint. Réessayez plus tard." if str(exc) == 'quota'
                  else "L'assistant ne répond pas pour le moment. Réessayez dans un instant.")
        return Response({'detail': detail}, status=503)
    _log(request, messages[-1]['text'], used)
    return Response({'reply': reply, 'tools_used': list(dict.fromkeys(used)), 'proposals': proposals})
