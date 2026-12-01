export const ROLES = [['RECEPTION', 'Réception'], ['CAO', 'CAO'], ['FAO', 'FAO'], ['QUALITE', 'Qualité'], ['COURSIER', 'Coursier']];
export const PRODUCTION_ROLES = ROLES.filter(([key]) => key !== 'COURSIER');

// "CAO + FAO, Qualité": main post first, then the secondary ones (Step 8.11).
export function postsLabel(row) {
  const extra = row.secondary_labels || [];
  return extra.length ? `${row.role_label} + ${extra.join(', ')}` : row.role_label;
}
export const CONTRACTS = [['CDI', 'CDI'], ['CDD', 'CDD'], ['STAGE', 'Stage']];
export const CERT_KINDS = [['DIPLOME', 'Diplôme'], ['CERTIFICATION', 'Certification'], ['FORMATION', 'Formation']];
export const WEEKDAYS = ['Lun', 'Mar', 'Mer', 'Jeu', 'Ven', 'Sam', 'Dim'];
export const CERT_STATES = {
  VALIDE: ['Valide', 'ok'], PERMANENTE: ['Sans expiration', 'ok'],
  A_RENOUVELER: ['À renouveler', 'warning'], EXPIREE: ['Expirée', 'critical'],
};
export const PRESENCE_TONES = { EN_POSTE: 'ok', ATTENDU: 'neutral', HORS_HORAIRE: 'neutral', REPOS: 'neutral', ABSENT: 'warning', INDISPONIBLE: 'critical' };

export function seniorityLabel(months) {
  if (months == null) return '—';
  if (months < 1) return 'moins d’un mois';
  const years = Math.floor(months / 12), rest = months % 12;
  const parts = [];
  if (years) parts.push(`${years} an${years > 1 ? 's' : ''}`);
  if (rest) parts.push(`${rest} mois`);
  return parts.join(' et ');
}

export const shortTime = value => String(value || '').slice(0, 5);

// "Lun–Ven 08:00–17:00 · Sam 08:00–12:00": consecutive days with the same hours are grouped.
export function shiftsSummary(shifts) {
  if (!shifts?.length) return 'Horaires du laboratoire';
  const byDay = new Map();
  for (const shift of shifts) {
    const hours = `${shortTime(shift.start_time)}–${shortTime(shift.end_time)}`;
    byDay.set(shift.weekday, byDay.has(shift.weekday) ? `${byDay.get(shift.weekday)}, ${hours}` : hours);
  }
  const days = [...byDay.keys()].sort((a, b) => a - b);
  const groups = [];
  for (const day of days) {
    const last = groups.at(-1);
    if (last && last.end === day - 1 && last.hours === byDay.get(day)) last.end = day;
    else groups.push({ start: day, end: day, hours: byDay.get(day) });
  }
  return groups.map(g => `${WEEKDAYS[g.start]}${g.end > g.start ? `${g.end - g.start > 1 ? '–' : ', '}${WEEKDAYS[g.end]}` : ''} ${g.hours}`).join(' · ');
}

// Who can take a task needing this skill: holds it, not expired (the planner's own rule).
export function canDo(row, skill) {
  return !skill || row.qualifications.some(q => q.qualification === skill && !q.expired);
}

export function filterPersonnel(rows, { search = '', skill = '', presence = 'ALL' } = {}) {
  const text = search.trim().toLocaleLowerCase('fr');
  return rows.filter(row => (!text || `${row.name} ${row.role_label}`.toLocaleLowerCase('fr').includes(text))
    && canDo(row, skill)
    && (presence === 'ALL' || (presence === 'ON_DUTY' ? row.presence.status === 'EN_POSTE' : presence === 'AWAY' ? ['ABSENT', 'INDISPONIBLE'].includes(row.presence.status) : row.warnings.length > 0)));
}

export function defaultShifts() {
  return [0, 1, 2, 3, 4].map(weekday => ({ weekday, start_time: '08:00', end_time: '17:00' }));
}

export function onboardPayload(form) {
  return {
    first_name: form.first_name.trim(), last_name: form.last_name.trim(), role: form.role, contract_type: form.contract_type,
    secondary_roles: form.role === 'COURSIER' ? [] : (form.secondary_roles || []).filter(r => r !== form.role),
    hire_date: form.hire_date, platform_account: form.platform_account ? Number(form.platform_account) : null,
    qualifications: form.qualifications.filter(q => q.qualification.trim()).map(q => ({ qualification: q.qualification.trim(), proficiency_level: Number(q.proficiency_level) || 3, valid_until: q.valid_until || null })),
    shifts: form.shifts.map(s => ({ weekday: Number(s.weekday), start_time: s.start_time, end_time: s.end_time })),
    certifications: form.certifications.filter(c => c.title.trim()).map(c => ({ kind: c.kind, title: c.title.trim(), issuer: c.issuer.trim(), obtained_on: c.obtained_on, expires_on: c.expires_on || null, qualification: c.qualification.trim() })),
  };
}
