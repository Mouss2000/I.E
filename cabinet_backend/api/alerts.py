from datetime import timedelta
from decimal import Decimal
from django.utils import timezone
from .models import Inventory


def _qty(value):
    """Human quantity: 4.000000 -> 4, 350.500000 -> 350.5 (never scientific notation)."""
    if isinstance(value, Decimal):
        text = format(value.normalize(), 'f')
        return text.rstrip('0').rstrip('.') if '.' in text else text
    return f'{value:g}'


# Each alert goes only to the posts that can act on it; contracts and certificates are personal data.
ALERT_ROLES = {'stock': {'MANAGER', 'FAO', 'RECEPTION'}}


def laboratory_alerts(today=None, roles=('MANAGER',)):
    today = today or timezone.localdate()
    alerts = []

    def add(kind, section, item, message, date=None, reference=None, name=None):
        alerts.append({
            'id': f'{kind}-{item.pk}', 'type': kind, 'section': section,
            'resource_id': item.pk, 'name': name or getattr(item, 'name', str(item)),
            'reference': reference or getattr(item, 'reference', str(item.pk)),
            'message': message, 'due_date': date.isoformat() if date else None,
            'overdue': bool(date and date < today) if date else kind == 'stock',
        })

    for item in Inventory.objects.all():
        if item.is_low_stock:
            add('stock', 'inventory', item,
                f'Le stock de matière « {item.material_name} » est au seuil d’alerte ou en dessous : {_qty(item.quantity)} {item.unit} restant(s), seuil {_qty(item.alert_threshold)} {item.unit}.',
                reference=item.material_name, name=item.material_name)

    if 'MANAGER' in roles:  # personal data: certification renewals are shown to the manager only
        from .planning import employee_name
        from .planning_models import EmployeeCertification
        renewal = today + timedelta(days=30)
        for cert in EmployeeCertification.objects.select_related('employee__user', 'employee__platform_account').filter(expires_on__lte=renewal):
            person = employee_name(cert.employee)
            verb = f'a expiré le {cert.expires_on:%d/%m/%Y}' if cert.expires_on < today else f'expire le {cert.expires_on:%d/%m/%Y}'
            alerts.append({
                'id': f'certification-{cert.pk}', 'type': 'certification', 'section': 'personnel',
                'resource_id': cert.employee_id, 'name': person, 'reference': cert.title,
                'message': f'La certification « {cert.title} » de {person} {verb}. Avertissement seulement : le planning n’est pas bloqué.',
                'due_date': cert.expires_on.isoformat(), 'overdue': cert.expires_on < today,
            })
    alerts = [a for a in alerts if set(roles) & ALERT_ROLES.get(a['type'], {'MANAGER'})]
    return sorted(alerts, key=lambda alert: (not alert['overdue'], alert['due_date'] or '', alert['id']))