import test from 'node:test';
import assert from 'node:assert/strict';
import { MAX_MESSAGES, outgoing, replanResult, suggestionsFor } from './assistantHelpers.js';

test('suggestions follow the post', () => {
  assert.match(suggestionsFor('MANAGER')[0], /retard/);
  assert.match(suggestionsFor('COMPTABILITE')[0], /impayés/);
  assert.match(suggestionsFor('CAO')[0], /dossier/);
});

test('outgoing keeps the last turns, starts with the user and drops errors', () => {
  const history = Array.from({ length: 12 }, (_, i) => ({ role: i % 2 ? 'assistant' : 'user', text: `m${i}` }));
  history.push({ role: 'assistant', text: 'Erreur', error: true });
  const rows = outgoing(history, '  Où en est PAT-1 ?  ');
  assert.ok(rows.length <= MAX_MESSAGES);
  assert.equal(rows[0].role, 'user');
  assert.deepEqual(rows.at(-1), { role: 'user', text: 'Où en est PAT-1 ?' });
  assert.ok(!rows.some(row => row.text === 'Erreur'));
  assert.equal(outgoing([], 'x'.repeat(1500))[0].text.length, 1000);
});

test('replan result text', () => {
  assert.equal(replanResult({ status: 'DONE', progress: { changed: 4, blocked: 2 } }), 'Planning recalculé : 4 tâche(s) déplacée(s), 2 en attente.');
  assert.match(replanResult({ status: 'FAILED' }), /échoué/);
  assert.equal(replanResult({ status: 'EMPTY' }), 'Planning recalculé.');
});
