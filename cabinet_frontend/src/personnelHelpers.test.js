import assert from 'node:assert/strict';
import test from 'node:test';
import { canDo, defaultShifts, filterPersonnel, onboardPayload, postsLabel, seniorityLabel, shiftsSummary } from './personnelHelpers.js';

test('seniority reads naturally in French', () => {
  assert.equal(seniorityLabel(0), 'moins d’un mois');
  assert.equal(seniorityLabel(5), '5 mois');
  assert.equal(seniorityLabel(12), '1 an');
  assert.equal(seniorityLabel(23), '1 an et 11 mois');
  assert.equal(seniorityLabel(26), '2 ans et 2 mois');
});

test('weekly hours are grouped by consecutive identical days', () => {
  assert.equal(shiftsSummary(defaultShifts()), 'Lun–Ven 08:00–17:00');
  assert.equal(shiftsSummary([...defaultShifts(), { weekday: 5, start_time: '08:00:00', end_time: '12:00:00' }]), 'Lun–Ven 08:00–17:00 · Sam 08:00–12:00');
  assert.equal(shiftsSummary([{ weekday: 0, start_time: '08:00', end_time: '12:00' }, { weekday: 1, start_time: '08:00', end_time: '12:00' }]), 'Lun, Mar 08:00–12:00');
  assert.equal(shiftsSummary([]), 'Horaires du laboratoire');
});

const rows = [
  { name: 'Salma', role_label: 'CAO', presence: { status: 'EN_POSTE' }, warnings: [], qualifications: [{ qualification: 'cad', expired: false }] },
  { name: 'Youssef', role_label: 'FAO', presence: { status: 'ABSENT' }, warnings: [{ text: 'x' }], qualifications: [{ qualification: 'cad', expired: true }] },
];

test('skill filter follows the planner rule: expired skills do not count', () => {
  assert.equal(canDo(rows[0], 'cad'), true);
  assert.equal(canDo(rows[1], 'cad'), false);
  assert.deepEqual(filterPersonnel(rows, { skill: 'cad' }).map(r => r.name), ['Salma']);
  assert.deepEqual(filterPersonnel(rows, { presence: 'AWAY' }).map(r => r.name), ['Youssef']);
  assert.deepEqual(filterPersonnel(rows, { presence: 'WARN' }).map(r => r.name), ['Youssef']);
  assert.deepEqual(filterPersonnel(rows, { search: 'fao' }).map(r => r.name), ['Youssef']);
});

test('onboarding payload drops empty rows and normalises values', () => {
  const payload = onboardPayload({ first_name: ' Salma ', last_name: 'B', role: 'CAO', contract_type: 'CDD', hire_date: '2026-11-25', platform_account: '',
    qualifications: [{ qualification: ' cad ', proficiency_level: '4', valid_until: '' }, { qualification: '', proficiency_level: 3, valid_until: '' }],
    shifts: defaultShifts(), certifications: [{ kind: 'DIPLOME', title: ' BTS ', issuer: '', obtained_on: '2024-07-01', expires_on: '', qualification: '' }, { kind: 'CERTIFICATION', title: ' ', issuer: '', obtained_on: '', expires_on: '', qualification: '' }] });
  assert.equal(payload.first_name, 'Salma');
  assert.equal(payload.platform_account, null);
  assert.deepEqual(payload.qualifications, [{ qualification: 'cad', proficiency_level: 4, valid_until: null }]);
  assert.equal(payload.certifications.length, 1);
  assert.equal(payload.certifications[0].expires_on, null);
  assert.equal(payload.shifts.length, 5);
});

test('posts label shows the main post then the secondary ones', () => {
  assert.equal(postsLabel({ role_label: 'CAO', secondary_labels: ['FAO', 'Qualité'] }), 'CAO + FAO, Qualité');
  assert.equal(postsLabel({ role_label: 'FAO' }), 'FAO');
  const payload = onboardPayload({ first_name: 'A', last_name: 'B', role: 'CAO', contract_type: 'CDI', hire_date: '2026-11-28', platform_account: '', secondary_roles: ['FAO', 'CAO'],
    qualifications: [], shifts: [], certifications: [] });
  assert.deepEqual(payload.secondary_roles, ['FAO']);
  assert.deepEqual(onboardPayload({ first_name: 'A', last_name: 'B', role: 'COURSIER', contract_type: 'CDI', hire_date: '2026-11-28', platform_account: '', secondary_roles: ['FAO'], qualifications: [], shifts: [], certifications: [] }).secondary_roles, []);
});
