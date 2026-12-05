// Pure helpers for the AI helper panel (unit-tested with node --test).

export const MAX_MESSAGES = 8;
export const MAX_CHARS = 1000;
export const ASSISTANT_CHARS = 1500; // earlier answers are sent back shortened, as context only

const SUGGESTIONS = {
  MANAGER: ['Quels dossiers sont en retard ?', 'Quelle est la charge de l’équipe cette semaine ?', 'Combien de bridges avons-nous livrés ce mois-ci ?', 'Quelles certifications expirent bientôt ?'],
  COMPTABILITE: ['Quels cabinets ont le plus d’impayés ?', 'Combien avons-nous facturé ce mois-ci ?'],
};
const TECHNICIAN = ['Où en est le dossier PAT-… ?', 'Comment déclarer une reprise ?'];

export function suggestionsFor(role) {
  return SUGGESTIONS[role] || TECHNICIAN;
}

// Only the last turns go to the server; the conversation must start with the user.
export function outgoing(history, question) {
  const rows = [...history, { role: 'user', text: question.trim().slice(0, MAX_CHARS) }]
    .filter(row => row.text && !row.error)
    .map(({ role, text }) => ({ role, text: role === 'assistant' ? text.slice(0, ASSISTANT_CHARS) : text }))
    .slice(-MAX_MESSAGES);
  while (rows.length && rows[0].role !== 'user') rows.shift();
  return rows;
}

export function replanResult(data) {
  if (data?.status === 'FAILED') return 'La replanification a échoué ; réessayez depuis Planning.';
  const r = data?.progress || {};
  return r.changed != null ? `Planning recalculé : ${r.changed} tâche(s) déplacée(s), ${r.blocked} en attente.` : 'Planning recalculé.';
}
