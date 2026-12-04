import assert from 'node:assert/strict';
import test from 'node:test';
import { itemPrice, missingInformation, withWorkType, workTypes } from './prescriptionOptions.js';

const base = { lab: 'labo1', clinic: '1', patient: 'PAT-1', remarks: [], track: 'PHYSIQUE', file: null, uploaded: false, disinfected: true };
const tooth = (n, fn = 'Couronne', extra = {}) => ({ tooth_number: n, function: fn, form: 'Anatomique', material: 'Zircone', shade: 'A2', ...extra });

test('choosing a work type keeps only allowed values and fills single choices', () => {
  assert.deepEqual(withWorkType(tooth(11, '', { form: 'Pontique', material: 'Zircone' }), 'Facette'),
    { tooth_number: 11, function: 'Facette', form: 'Anatomique', material: 'E-Max', shade: 'A2' });
  assert.equal(withWorkType(tooth(11), 'Couronne sur implant').material, 'Zircone');
  assert.equal(withWorkType(tooth(11, 'Couronne', { material: 'Provisoire Résine' }), 'Couronne sur implant').material, '');
  assert.deepEqual(withWorkType(tooth(11), 'Gouttière'), { ...tooth(11), function: 'Gouttière' });
  assert.deepEqual(workTypes.Provisoire.materials, ['Provisoire Résine']);
});

test('the checklist names every missing mandatory element in French', () => {
  assert.deepEqual(missingInformation({ ...base, items: [tooth(11)] }), []);
  assert.deepEqual(missingInformation({ ...base, lab: '', clinic: '', patient: ' ', items: [], disinfected: false }),
    ['le laboratoire destinataire', 'le cabinet de collecte', 'la référence patient', 'au moins une dent sur le schéma', 'la confirmation de désinfection']);
  assert.deepEqual(missingInformation({ ...base, items: [tooth(11, '', { form: '', shade: '' })] }), ['dent 11 : type de travail, forme, teinte']);
  assert.deepEqual(missingInformation({ ...base, items: [tooth(11, 'Bridge (élément)')] }), ['un deuxième élément de bridge']);
  assert.deepEqual(missingInformation({ ...base, items: [tooth(11, 'Bridge (élément)'), tooth(12, 'Bridge (élément)', { form: 'Pontique' })] }), []);
  const implant = { ...base, items: [tooth(36, 'Couronne sur implant')] };
  assert.deepEqual(missingInformation(implant), ['la remarque « Implant » (système, diamètre, connexion)']);
  assert.deepEqual(missingInformation({ ...implant, remarks: [{ category: 'IMPLANT', text: 'Straumann BL 4.1 RC' }] }), []);
  assert.deepEqual(missingInformation({ ...base, items: [tooth(11)], remarks: [{ category: 'AUTRE', text: ' ' }] }), ['le texte des remarques ajoutées']);
  assert.deepEqual(missingInformation({ ...base, items: [tooth(11)], track: 'NUMERIQUE' }), ['le fichier STL']);
});

test('an implant crown costs the material price plus the implant supplement', () => {
  const catalog = { materials: { Zircone: '1200.00', 'E-Max': '1500.00' }, implant_supplement: '600.00' };
  assert.equal(itemPrice(tooth(11), catalog), 1200);
  assert.equal(itemPrice(tooth(36, 'Couronne sur implant'), catalog), 1800);
  assert.equal(itemPrice(tooth(36, 'Couronne sur implant', { material: 'E-Max' }), catalog), 2100);
  assert.equal(itemPrice(tooth(36, 'Couronne sur implant'), { materials: catalog.materials }), 1200);
  assert.equal(itemPrice(tooth(11, 'Couronne', { material: '' }), catalog), null);
  assert.equal(itemPrice(tooth(11), null), null);
});
