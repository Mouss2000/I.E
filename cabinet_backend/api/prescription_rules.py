"""Guided prescription: what each work type allows and requires (technician interview, 2 Dec 2026).

A known work type limits the forms and materials offered and adds its mandatory information.
A free-text work type ("Autre…") is accepted as before and is reviewed by the lab at analysis.
The dentist portal mirrors these rules in cabinet_frontend/src/prescriptionOptions.js.
"""
from rest_framework import serializers

ALL_MATERIALS = ['Zircone', 'E-Max', 'Céramo-Métal', '100% Métal', 'Provisoire Résine']
WORK_TYPES = {
    'Couronne': {'forms': ['Anatomique', 'Réduite (pour céramique)'], 'materials': ALL_MATERIALS},
    'Bridge (élément)': {'forms': ['Anatomique', 'Réduite (pour céramique)', 'Pontique'],
                         'materials': ['Zircone', 'E-Max', 'Céramo-Métal', '100% Métal', 'Provisoire Résine']},
    'Inlay / Onlay': {'forms': ['Anatomique'], 'materials': ['E-Max', 'Zircone', '100% Métal']},
    'Facette': {'forms': ['Anatomique'], 'materials': ['E-Max']},
    'Couronne sur implant': {'forms': ['Anatomique', 'Réduite (pour céramique)'],
                             'materials': ['Zircone', 'E-Max', 'Céramo-Métal', '100% Métal']},
    'Provisoire': {'forms': ['Anatomique', 'Pontique'], 'materials': ['Provisoire Résine']},
}
REMARK_CATEGORIES = {
    'ESTHETIQUE': 'Teinte et esthétique', 'OCCLUSION': 'Occlusion et contacts',
    'PREPARATION': 'Préparation et limites', 'IMPLANT': 'Implant (système, diamètre, connexion)', 'AUTRE': 'Autre',
}
BRIDGE = 'Bridge (élément)'
IMPLANT_CROWN = 'Couronne sur implant'


class RemarkSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=list(REMARK_CATEGORIES))
    text = serializers.CharField(max_length=500, trim_whitespace=True)


def validate_guided_items(items, remarks):
    """Raise a field-keyed ValidationError when a known work type is filled inconsistently."""
    for item in items:
        rule = WORK_TYPES.get(item.get('function'))
        if rule is None:
            continue
        if item.get('form') not in rule['forms']:
            raise serializers.ValidationError({'clinical_items': f"Choose a form allowed for {item['function']} (tooth {item['tooth_number']})."})
        if item.get('material') not in rule['materials']:
            raise serializers.ValidationError({'clinical_items': f"Choose a material allowed for {item['function']} (tooth {item['tooth_number']})."})
    if sum(item.get('function') == BRIDGE for item in items) == 1:
        raise serializers.ValidationError({'clinical_items': 'A bridge needs at least two elements.'})
    if any(item.get('function') == IMPLANT_CROWN for item in items) and not any(r['category'] == 'IMPLANT' for r in remarks):
        raise serializers.ValidationError({'dentist_remarks': 'Describe the implant (system, diameter, connection) for an implant crown.'})
