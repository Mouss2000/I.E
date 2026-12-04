"""AI helper ("Assistant IA") backed by Gemini.

The model never touches the database: it can only call the read-only tools below, each one scoped
to the caller's laboratory and role. Actions are never executed here; the helper may only *propose*
one (Replanifier), and the user confirms it in the interface through the normal, permission-checked API.
Only short, already anonymised case data (patient_ref = PAT-xxxx, Loi 09-08) is sent to the model.
"""
import json
import logging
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

GEMINI_URL = 'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
MAX_MESSAGES = 8          # conversation turns kept (the browser holds the history)
MAX_CHARS = 1000          # per message
MAX_TOOL_ROUNDS = 4       # tool calls per question
MAX_ROWS = 10             # rows per tool result: keeps prompts small and fast
RATE_LIMIT = 20           # questions per account ...
RATE_WINDOW = 600         # ... per 10 minutes, to stay inside the free Gemini quota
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


# ---------------------------------------------------------------- Gemini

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
        "- Tu ne modifies aucune donnée. Pour relancer le planning, appelle propose_replan puis dis à l'utilisateur de "
        "cliquer sur « Confirmer la replanification ». Pour toute autre action, explique où la faire dans l'application.\n"
        "- Si une information n'est pas accessible à ce poste, dis-le simplement.\n"
        "Repères de l'application : À faire (file de travail du poste), Commandes (dossiers et « Historique complet »), "
        "Planning (calendrier, charge, bouton Replanifier), Mon planning (technicien), Stocks et lots, Personnel, "
        "Facturation (relevés, périodes, paiements), Tableau de bord (graphiques), Configuration (tarifs, laboratoire). "
        "Une reprise (contrôle qualité refusé) se déclare depuis le dossier dans Commandes. "
        "Statuts « en attente » : étapes qui attendent une validation externe (expédition, coursier, dentiste)."
    )


def declarations(role):
    result = []
    for name in tools_for(role):
        _, _, description, params, required = TOOLS[name]
        declaration = {'name': name, 'description': description}
        if params:
            declaration['parameters'] = {'type': 'object', 'properties': params, 'required': required}
        result.append(declaration)
    return result


def call_gemini(body):
    """One generateContent request. Isolated so tests can replace it."""
    request = urllib.request.Request(
        GEMINI_URL.format(model=settings.GEMINI_MODEL), data=json.dumps(body, ensure_ascii=False).encode('utf-8'), method='POST',
        headers={'Content-Type': 'application/json', 'x-goog-api-key': settings.GEMINI_API_KEY})
    try:
        with urllib.request.urlopen(request, timeout=settings.GEMINI_TIMEOUT) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        logger.warning('Gemini HTTP %s: %s', exc.code, exc.read()[:300])
        raise AssistantError('quota' if exc.code == 429 else 'service') from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        logger.warning('Gemini unreachable: %s', exc)
        raise AssistantError('service') from exc


def converse(messages, role, lab_name):
    contents = [{'role': 'model' if m['role'] == 'assistant' else 'user', 'parts': [{'text': m['text']}]} for m in messages]
    body = {'systemInstruction': {'parts': [{'text': system_prompt(role, lab_name)}]},
            'tools': [{'functionDeclarations': declarations(role)}],
            'generationConfig': {'maxOutputTokens': 2048}}
    used, proposals = [], []
    for _ in range(MAX_TOOL_ROUNDS + 1):
        data = call_gemini({**body, 'contents': contents})
        candidate = (data.get('candidates') or [{}])[0]
        parts = (candidate.get('content') or {}).get('parts') or []
        calls = [p['functionCall'] for p in parts if 'functionCall' in p]
        if not calls:
            text = ''.join(p.get('text', '') for p in parts if not p.get('thought')).strip()
            return text or "Je n'ai pas de réponse pour cette question.", used, proposals
        # Echo the model turn unchanged: it may carry thought signatures the next request needs.
        contents.append({'role': 'model', 'parts': parts})
        results = []
        for call in calls:
            name = call.get('name', '')
            result = run_tool(name, call.get('args'), role)
            used.append(name)
            if name == 'propose_replan' and 'error' not in result and 'replan' not in proposals:
                proposals.append('replan')
            response = {'name': name, 'response': {'result': json.loads(json.dumps(result, default=str))}}
            if call.get('id'):
                response['id'] = call['id']
            results.append({'functionResponse': response})
        contents.append({'role': 'user', 'parts': results})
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
        if len(text) > MAX_CHARS:
            return None, f'Message trop long ({MAX_CHARS} caractères maximum).'
        if text:
            clean.append({'role': row['role'], 'text': text})
    if not clean or clean[-1]['role'] != 'user':
        return None, 'Posez une question.'
    while clean[0]['role'] != 'user':  # Gemini conversations start with the user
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
    if not settings.GEMINI_API_KEY:
        return Response({'detail': "L'assistant IA n'est pas configuré (clé Gemini absente)."}, status=503)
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
