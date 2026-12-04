// Common dental-lab prescription values; "Autre…" always allows free text (server limits unchanged).
export const OTHER = '__other__';
// Most frequent rework causes reported by a practising technician (interview, 2 Dec 2026).
export const REWORK_CAUSES = ['Fracture', 'Manque', 'Surocclusion', 'Mauvaise adaptation'];
export const functionOptions = ['Couronne', 'Bridge (élément)', 'Inlay / Onlay', 'Facette', 'Couronne sur implant', 'Provisoire'];
export const formOptions = ['Anatomique', 'Réduite (pour céramique)', 'Pontique'];
export const shadeOptions = ['A1', 'A2', 'A3', 'A3.5', 'A4', 'B1', 'B2', 'B3', 'B4', 'C1', 'C2', 'C3', 'C4', 'D2', 'D3', 'D4'];

// Guided prescription (technician interview, 2 Dec 2026). Mirrors cabinet_backend/api/prescription_rules.py:
// a known work type limits forms and materials and adds its mandatory information; "Autre…" stays free.
const allMaterials = ['Zircone', 'E-Max', 'Céramo-Métal', '100% Métal', 'Provisoire Résine'];
export const workTypes = {
  'Couronne': { forms: ['Anatomique', 'Réduite (pour céramique)'], materials: allMaterials, hint: 'Indiquez la teinte ; précisez les limites si la préparation est complexe.' },
  'Bridge (élément)': { forms: ['Anatomique', 'Réduite (pour céramique)', 'Pontique'], materials: allMaterials, hint: 'Sélectionnez toutes les dents du bridge : piliers et pontiques (au moins deux éléments).' },
  'Inlay / Onlay': { forms: ['Anatomique'], materials: ['E-Max', 'Zircone', '100% Métal'], hint: 'Matériaux possibles : E-Max, Zircone ou métal.' },
  'Facette': { forms: ['Anatomique'], materials: ['E-Max'], hint: 'Facette en E-Max ; une remarque esthétique est conseillée.' },
  'Couronne sur implant': { forms: ['Anatomique', 'Réduite (pour céramique)'], materials: ['Zircone', 'E-Max', 'Céramo-Métal', '100% Métal'], hint: 'Obligatoire : une remarque « Implant » avec le système, le diamètre et la connexion. Supplément implant ajouté au prix du matériau.' },
  'Provisoire': { forms: ['Anatomique', 'Pontique'], materials: ['Provisoire Résine'], hint: 'Provisoire en résine.' },
};
export const remarkCategories = [
  ['ESTHETIQUE', 'Teinte et esthétique'], ['OCCLUSION', 'Occlusion et contacts'], ['PREPARATION', 'Préparation et limites'],
  ['IMPLANT', 'Implant (système, diamètre, connexion)'], ['AUTRE', 'Autre'],
];
// Catalog price of one tooth: material + implant supplement for an implant crown (server: api/pricing.py).
export const IMPLANT_WORK_TYPE = 'Couronne sur implant';
export function itemPrice(item, catalog) {
  if (!catalog || !Object.hasOwn(catalog.materials, item.material)) return null;
  return Number(catalog.materials[item.material]) + (item.function === IMPLANT_WORK_TYPE ? Number(catalog.implant_supplement || 0) : 0);
}

export const remarkLabel = category => remarkCategories.find(([key]) => key === category)?.[1] || category;

// Keep form/material only when still allowed by the chosen work type.
export function withWorkType(item, fn) {
  const rule = workTypes[fn];
  if (!rule) return { ...item, function: fn };
  return { ...item, function: fn, form: rule.forms.includes(item.form) ? item.form : rule.forms.length === 1 ? rule.forms[0] : '',
    material: rule.materials.includes(item.material) ? item.material : rule.materials.length === 1 ? rule.materials[0] : '' };
}

// French list of what is still missing before the prescription can be sent (empty = complete).
export function missingInformation({ lab, clinic, patient, items, remarks, track, file, uploaded, disinfected }) {
  const missing = [];
  if (!lab) missing.push('le laboratoire destinataire');
  if (!clinic) missing.push('le cabinet de collecte');
  if (!patient.trim()) missing.push('la référence patient');
  if (!items.length) missing.push('au moins une dent sur le schéma');
  for (const item of items) {
    const absent = [['function', 'type de travail'], ['form', 'forme'], ['material', 'matériau'], ['shade', 'teinte']].filter(([key]) => !String(item[key] || '').trim()).map(([, label]) => label);
    if (absent.length) missing.push(`dent ${item.tooth_number} : ${absent.join(', ')}`);
  }
  if (items.filter(item => item.function === 'Bridge (élément)').length === 1) missing.push('un deuxième élément de bridge');
  if (items.some(item => item.function === 'Couronne sur implant') && !remarks.some(remark => remark.category === 'IMPLANT' && remark.text.trim()))
    missing.push('la remarque « Implant » (système, diamètre, connexion)');
  if (remarks.some(remark => !remark.text.trim())) missing.push('le texte des remarques ajoutées');
  if (track === 'NUMERIQUE' && !file && !uploaded) missing.push('le fichier STL');
  if (!disinfected) missing.push('la confirmation de désinfection');
  return missing;
}
