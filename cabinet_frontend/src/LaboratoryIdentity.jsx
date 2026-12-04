import { useEffect, useRef, useState } from 'react';
import api from './api/client';
import { workstation } from './api/contracts';
import { errorMessage, frenchMessage } from './api/messages';
import { notify } from './notifications';

const fields = [
  ['legal_name', 'Dénomination légale', 'text', 255],
  ['city', 'Ville du laboratoire', 'text', 120],
  ['address', 'Adresse du laboratoire', 'textarea'],
  ['phone', 'Téléphone du laboratoire', 'tel', 50],
  ['email', 'E-mail du laboratoire', 'email', 254],
  ['ice', 'ICE (15 chiffres)', 'text', 15],
  ['identifiant_fiscal', 'Identifiant fiscal (IF)', 'text', 50],
  ['registre_commerce', 'Registre du commerce (RC)', 'text', 50],
  ['patente', 'Patente', 'text', 50],
];
const draft = data => Object.fromEntries(fields.map(([key]) => [key, data?.[key] ?? '']));
const inputClass = 'w-full rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm read-only:bg-slate-50 focus-visible:outline-2 focus-visible:outline-teal-600';

export default function LaboratoryIdentity() {
  const role = workstation();
  const canRead = ['MANAGER', 'COMPTABILITE'].includes(role);
  const canWrite = role === 'MANAGER';
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState(() => draft());
  const [profile, setProfile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [reload, setReload] = useState(0);
  const [error, setError] = useState('');
  const [fieldErrors, setFieldErrors] = useState({});
  const busy = useRef(false);
  const iceInput = useRef(null);

  useEffect(() => {
    if (!open || !canRead) return;
    const controller = new AbortController();
    api.get('laboratory-profile/', { signal: controller.signal, feedback: false })
      .then(({ data }) => {
        if (!controller.signal.aborted) { setProfile(data); setForm(draft(data)); setError(''); setFieldErrors({}); }
      }).catch(cause => {
        if (!controller.signal.aborted) { const message = errorMessage(cause); setError(message); notify(message, 'error'); }
      }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [open, canRead, reload]);

  async function save(event) {
    event.preventDefault();
    if (busy.current || !canWrite || loading) return;
    if (form.ice && !/^[0-9]{15}$/.test(form.ice)) {
      const message = 'L\u2019ICE doit contenir exactement 15 chiffres. Ce champ peut rester vide.';
      setFieldErrors({ ice: [message] }); setError(message); notify(message, 'error'); iceInput.current?.focus(); return;
    }
    busy.current = true; setSaving(true); setError(''); setFieldErrors({});
    const payload = Object.fromEntries(fields.map(([key]) => [key, key === 'ice' ? form[key] : form[key].trim()]));
    try {
      const { data } = await api.put('laboratory-profile/', payload, { feedback: false });
      setProfile(data); setForm(draft(data)); notify('Identit\u00e9 du laboratoire enregistr\u00e9e.');
    } catch (cause) {
      const message = errorMessage(cause);
      setFieldErrors(cause.response?.data ?? {}); setError(message); notify(message, 'error');
    } finally { busy.current = false; setSaving(false); }
  }

  if (!canRead) return null;
  return <details className="rounded-2xl border border-slate-200 bg-white p-4 sm:p-6" onToggle={event => {
    const next = event.currentTarget.open;
    if (next && !open) setLoading(true);
    setOpen(next);
  }}>
    <summary className="cursor-pointer font-semibold focus-visible:outline-2 focus-visible:outline-teal-600">Identité du laboratoire</summary>
    {open && <div className="mt-4 space-y-4">
      <p className="text-sm text-slate-600">Cette identité apparaît sur les nouveaux documents. Les champs fiscaux sont facultatifs. Sans dénomination, le nom du laboratoire est utilisé.</p>
      {!canWrite && <p className="text-sm font-medium text-teal-700">Lecture seule — seul le responsable peut modifier ces informations.</p>}
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      {loading ? <p role="status">Chargement de l’identité…</p> : !profile ? <button type="button" onClick={() => { setLoading(true); setReload(value => value + 1); }}>Réessayer le chargement</button> : <form aria-label="Identité du laboratoire" noValidate onSubmit={save} className="space-y-4">
        <fieldset disabled={saving} className="grid gap-4 sm:grid-cols-2">
          <legend className="sr-only">Coordonnées et identifiants du laboratoire</legend>
          {fields.map(([key, label, type, maxLength]) => {
            const id = 'lab-identity-' + key;
            const messages = [].concat(fieldErrors[key] ?? []).map(value => frenchMessage(value));
            const props = { id, value: form[key], readOnly: !canWrite, maxLength, className: inputClass,
              'aria-invalid': messages.length > 0, 'aria-describedby': messages.length ? id + '-error' : undefined,
              onChange: event => setForm(previous => ({ ...previous, [key]: event.target.value })) };
            return <div key={key} className={type === 'textarea' ? 'sm:col-span-2' : ''}>
              <label htmlFor={id} className="mb-1 block text-sm text-slate-700">{label}</label>
              {type === 'textarea' ? <textarea {...props} rows={2} /> : <input {...props} type={type} inputMode={key === 'ice' ? 'numeric' : undefined} ref={key === 'ice' ? iceInput : undefined} />}
              {messages.length > 0 && <p id={id + '-error'} className="mt-1 text-sm text-red-700">{messages.join(' ')}</p>}
            </div>;
          })}
        </fieldset>
        {profile.updated_at && <p className="text-xs text-slate-500">Dernière mise à jour : {new Intl.DateTimeFormat('fr-FR', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Africa/Casablanca' }).format(new Date(profile.updated_at))}</p>}
        {canWrite && <button type="submit" disabled={saving} className="rounded-xl bg-teal-700 px-4 py-2.5 text-sm font-medium text-white disabled:opacity-50">{saving ? 'Enregistrement…' : 'Enregistrer l’identité'}</button>}
      </form>}
      {profile && !loading && <LaboratoryStamp hasStamp={Boolean(profile.has_stamp)} version={profile.updated_at} canWrite={canWrite}
        onChange={data => setProfile(previous => ({ ...previous, has_stamp: data.has_stamp, updated_at: data.updated_at }))} />}
    </div>}
  </details>;
}


function LaboratoryStamp({ hasStamp, version, canWrite, onChange }) {
  const [preview, setPreview] = useState('');
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const input = useRef(null);

  useEffect(() => {
    if (!hasStamp) return undefined;
    const controller = new AbortController(); let url = '';
    api.get('laboratory-profile/stamp/', { signal: controller.signal, responseType: 'blob', feedback: false })
      .then(({ data }) => { if (!controller.signal.aborted) { url = URL.createObjectURL(data); setPreview(url); } })
      .catch(() => { if (!controller.signal.aborted) setPreview(''); });
    return () => { controller.abort(); if (url) URL.revokeObjectURL(url); };
  }, [hasStamp, version]);

  async function send(method) {
    if (busy) return;
    if (method === 'put') {
      if (!file) { setError('Choisissez une image PNG ou JPEG du cachet.'); return; }
      if (!['image/png', 'image/jpeg'].includes(file.type) || file.size > 2 * 1024 * 1024) {
        const message = 'Le cachet doit être une image PNG ou JPEG de 2 Mo maximum.'; setError(message); notify(message, 'error'); return;
      }
    }
    setBusy(true); setError('');
    try {
      let response;
      if (method === 'put') { const body = new FormData(); body.append('file', file); response = await api.put('laboratory-profile/stamp/', body, { feedback: false }); }
      else response = await api.delete('laboratory-profile/stamp/', { feedback: false });
      onChange(response.data); setFile(null); if (input.current) input.current.value = '';
      notify(method === 'put' ? 'Cachet du laboratoire enregistré.' : 'Cachet du laboratoire retiré.');
    } catch (cause) {
      const message = [].concat(cause.response?.data?.file ?? []).map(value => frenchMessage(value)).join(' ') || errorMessage(cause);
      setError(message); notify(message, 'error');
    } finally { setBusy(false); }
  }

  return <section aria-label="Cachet et signature" className="space-y-3 border-t border-slate-100 pt-4">
    <h3 className="font-semibold">Cachet et signature</h3>
    <p className="text-sm text-slate-600">Image imprimée en bas des nouveaux bons de livraison, factures et avoirs. Les documents déjà émis ne changent pas.</p>
    {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    {hasStamp ? (preview ? <img src={preview} alt="Cachet actuel du laboratoire" className="max-h-28 rounded-lg border border-slate-200 bg-white p-2" />
      : <p role="status" className="text-sm text-slate-500">Chargement du cachet…</p>)
      : <p className="text-sm text-slate-500">Aucun cachet enregistré.</p>}
    {canWrite && <div className="flex flex-wrap items-end gap-3">
      <div>
        <label htmlFor="lab-identity-stamp" className="mb-1 block text-sm text-slate-700">Image du cachet (PNG ou JPEG, 2 Mo max)</label>
        <input id="lab-identity-stamp" ref={input} type="file" accept="image/png,image/jpeg" disabled={busy}
          onChange={event => { setFile(event.target.files?.[0] ?? null); setError(''); }} className="text-sm" />
      </div>
      <button type="button" disabled={busy || !file} onClick={() => send('put')} className="rounded-xl bg-teal-700 px-4 py-2.5 text-sm font-medium text-white disabled:opacity-50">{busy ? 'Envoi…' : 'Enregistrer le cachet'}</button>
      {hasStamp && <button type="button" disabled={busy} onClick={() => send('delete')} className="rounded-xl border border-slate-300 px-4 py-2.5 text-sm font-medium text-slate-700 disabled:opacity-50">Retirer le cachet</button>}
    </div>}
  </section>;
}
