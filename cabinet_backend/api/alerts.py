from datetime import timedelta
from decimal import Decimal
from django.utils import timezone
from .models import Equipment, StaffMember, StockItem, Inventory


def _qty(value):
    """Human quantity: 4.000000 -> 4, 350.500000 -> 350.5 (never scientific notation)."""
    if isinstance(value, Decimal):
        text = format(value.normalize(), 'f')
        return text.rstrip('0').rstrip('.') if '.' in text else text
    return f'{value:g}'


# Each alert goes only to the posts that can act on it; contracts and certificates are personal data.
ALERT_ROLES = {'stock': {'MANAGER', 'FAO', 'RECEPTION'}, 'expiry': {'MANAGER', 'FAO', 'RECEPTION'},
               'maintenance': {'MANAGER', 'FAO'}}


def laboratory_alerts(today=None, roles=('MANAGER',)):
    today = today or timezone.localdate()
    deadline = today + timedelta(days=7)
    alerts = []

    def add(kind, section, item, message, date=None, reference=None, name=None):
        alerts.append({
            'id': f'{kind}-{item.pk}', 'type': kind, 'section': section,
            'resource_id': item.pk, 'name': name or getattr(item, 'name', str(item)),
            'reference': reference or getattr(item, 'reference', str(item.pk)),
            'message': message, 'due_date': date.isoformat() if date else None,
            'overdue': bool(date and date < today) if date else kind == 'stock',
        })

    def date_message(date):
        days = (date - today).days
        if days < 0:
            return f'est dépassée depuis le {date:%d/%m/%Y}'
        if days == 0:
            return 'arrive à échéance aujourd’hui'
        return f'arrive à échéance dans {days} jour(s), le {date:%d/%m/%Y}'

    for item in StockItem.objects.all():
        if item.quantity <= item.minimum_quantity:
            add('stock', 'stock', item, f'Votre stock de « {item.name} » est au seuil d’alerte ou en dessous : {_qty(item.quantity)} {item.unit} restant(s), seuil {_qty(item.minimum_quantity)} {item.unit}.')
        if item.expiry_date and item.expiry_date < today:
            add('expiry', 'stock', item, f'Votre stock de « {item.name} » est périmé depuis le {item.expiry_date:%d/%m/%Y}.', item.expiry_date)

    for item in Inventory.objects.all():
        if item.is_low_stock:
            add('stock', 'inventory', item,
                f'Le stock de matière « {item.material_name} » est au seuil d’alerte ou en dessous : {_qty(item.quantity)} {item.unit} restant(s), seuil {_qty(item.alert_threshold)} {item.unit}.',
                reference=item.material_name, name=item.material_name)

    for item in Equipment.objects.filter(maintenance_date__lte=deadline):
        add('maintenance', 'equipment', item, f'La maintenance de votre machine « {item.name} » {date_message(item.maintenance_date)}.', item.maintenance_date)
    for item in StaffMember.objects.all():
        if item.contract_end_date and item.contract_end_date <= deadline:
            add('contract', 'staff', item, f'La date de fin du contrat de « {item.name} » {date_message(item.contract_end_date)}.', item.contract_end_date)
        if item.qualification_expiry_date and item.qualification_expiry_date <= deadline:
            add('qualification', 'staff', item, f'La validité des qualifications de « {item.name} » {date_message(item.qualification_expiry_date)}.', item.qualification_expiry_date)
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