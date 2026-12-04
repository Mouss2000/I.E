// "Envoyer sur WhatsApp": opens WhatsApp with a ready-written message; the person presses send.
// No WhatsApp service is called by the application (external delivery stays disabled).

// Moroccan numbers to international digits: 06…/07…/05… -> 2126…; +212 / 00212 kept. Null when unusable.
export function whatsappNumber(raw) {
  let digits = String(raw || '').replace(/\D/g, '');
  if (digits.startsWith('00') && digits.length > 10) digits = digits.slice(2);
  if (digits.startsWith('0') && digits.length === 10) digits = '212' + digits.slice(1);
  // A placeholder such as 0000000000 is not a reachable number.
  if (digits.startsWith('212') && digits.length === 12 && !/^2120+$/.test(digits)) return digits;
  return null;
}

export function whatsappLink(phone, text) {
  const number = whatsappNumber(phone);
  return number ? `https://wa.me/${number}?text=${encodeURIComponent(text)}` : null;
}

const signature = lab => (lab ? `\n— ${lab}` : '');
const doctor = name => {
  const clean = String(name || '').trim();
  return clean ? (/^dr\.?\s/i.test(clean) ? clean : `Dr ${clean}`) : 'Docteur';
};

export function shippedMessage(order, lab) {
  return `Bonjour ${doctor(order.dentist_name)},\nle travail ${order.patient_ref} est en route vers votre cabinet. `
    + `Merci de garder votre code PIN de livraison : le coursier vous le demandera à la remise.${signature(lab)}`;
}

export function designMessage(order, lab) {
  return `Bonjour ${doctor(order.dentist_name)},\nle design du travail ${order.patient_ref} attend votre validation `
    + `dans Gestion Labo (Mes commandes). Le délai de fabrication reprend dès votre réponse.${signature(lab)}`;
}

export function reminderMessage({ clinicName, amount, days }, lab) {
  const since = days > 0 ? `, échue depuis ${days} jour${days > 1 ? 's' : ''}` : '';
  return `Bonjour,\nsauf erreur de notre part, une somme de ${amount} reste à régler par ${clinicName || 'votre cabinet'}${since}. `
    + `Merci de nous indiquer la date de règlement prévue.${signature(lab)}`;
}

// Which case message fits the current step (lab side only).
export function caseMessageKind(status) {
  return status === 'EN_ROUTE_CABINET' ? 'shipped' : status === 'VALIDATION_CAO' ? 'design' : null;
}
