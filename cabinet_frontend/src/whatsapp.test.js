import assert from 'node:assert/strict';
import test from 'node:test';
import { caseMessageKind, designMessage, reminderMessage, shippedMessage, whatsappLink, whatsappNumber } from './whatsapp.js';

test('Moroccan numbers become international digits, unusable ones are refused', () => {
  assert.equal(whatsappNumber('06 12 34 56 78'), '212612345678');
  assert.equal(whatsappNumber('0522-10-00-00'), '212522100000');
  assert.equal(whatsappNumber('+212 7 00 11 22 33'), '212700112233');
  assert.equal(whatsappNumber('00212612345678'), '212612345678');
  assert.equal(whatsappNumber('0000000000'), null);
  assert.equal(whatsappNumber('12345'), null);
  assert.equal(whatsappNumber(''), null);
});

test('links are encoded and absent without a usable number', () => {
  const link = whatsappLink('0612345678', 'Bonjour & merci ?');
  assert.equal(link, 'https://wa.me/212612345678?text=Bonjour%20%26%20merci%20%3F');
  assert.equal(whatsappLink('', 'x'), null);
});

test('messages name the doctor, the case and the laboratory, never a PIN', () => {
  const order = { dentist_name: 'Amine Sqalli', patient_ref: 'REF-12', delivery_pin: '1234' };
  const shipped = shippedMessage(order, 'Labo Oasis');
  assert.match(shipped, /Bonjour Dr Amine Sqalli/);
  assert.match(shipped, /REF-12 est en route/);
  assert.match(shipped, /— Labo Oasis$/);
  assert.doesNotMatch(shipped, /1234/);
  assert.match(shippedMessage({ dentist_name: 'Dr Hind Raji', patient_ref: 'A' }, ''), /^Bonjour Dr Hind Raji,/);
  assert.match(designMessage(order, 'Labo Oasis'), /attend votre validation/);
  const reminder = reminderMessage({ clinicName: 'Cabinet Rif', amount: '1 200,00 MAD', days: 12 }, 'Labo Oasis');
  assert.match(reminder, /1 200,00 MAD reste à régler par Cabinet Rif, échue depuis 12 jours/);
  assert.doesNotMatch(reminderMessage({ clinicName: 'C', amount: '1 MAD', days: 0 }, ''), /échue/);
});

test('only shipped and design-waiting cases offer a message', () => {
  assert.equal(caseMessageKind('EN_ROUTE_CABINET'), 'shipped');
  assert.equal(caseMessageKind('VALIDATION_CAO'), 'design');
  assert.equal(caseMessageKind('FINITION'), null);
});
