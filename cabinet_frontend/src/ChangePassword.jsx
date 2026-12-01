import { useState } from 'react';
import { KeyRound } from 'lucide-react';
import platform from './api/platform';
import { errorText } from './api/contracts';

const field = 'w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900';

// Any signed-in person changes their own password; the server signs out their other sessions.
export default function ChangePassword({ forced = false, onDone }) {
  const [open, setOpen] = useState(forced);
  const [form, setForm] = useState({ current: '', next: '', confirm: '' });
  const [state, setState] = useState({ busy: false, error: '', done: '' });
  const set = (key, value) => setForm(previous => ({ ...previous, [key]: value }));
  const mismatch = form.confirm && form.next !== form.confirm;
  const ready = form.current && form.next.length >= 8 && form.next === form.confirm;
  const submit = async event => {
    event.preventDefault();
    setState({ busy: true, error: '', done: '' });
    try {
      const response = await platform.post('me/password/', { current_password: form.current, new_password: form.next });
      setForm({ current: '', next: '', confirm: '' });
      setState({ busy: false, error: '', done: response.data?.detail || 'Mot de passe modifié.' });
      if (forced) { onDone?.(); return; }
      setOpen(false);
    } catch (error) { setState({ busy: false, error: errorText(error), done: '' }); }
  };
  if (!open) return <div className="space-y-1">
    <button type="button" onClick={() => { setOpen(true); setState({ busy: false, error: '', done: '' }); }} className="flex w-full items-center gap-2 rounded-xl px-3 py-3 text-sm text-slate-700 transition-colors hover:bg-slate-100"><KeyRound className="h-4 w-4" />Changer mon mot de passe</button>
    {state.done && <p role="status" className="px-3 text-xs text-teal-800">{state.done}</p>}
  </div>;
  return <form onSubmit={submit} className="space-y-2 px-3 py-2" aria-label="Changer mon mot de passe">
    <label className="block text-xs text-slate-600" htmlFor="pw-current">Mot de passe actuel</label>
    <input id="pw-current" className={field} type="password" autoComplete="current-password" value={form.current} onChange={e => set('current', e.target.value)} />
    <label className="block text-xs text-slate-600" htmlFor="pw-next">Nouveau mot de passe (8 caractères minimum)</label>
    <input id="pw-next" className={field} type="password" autoComplete="new-password" value={form.next} onChange={e => set('next', e.target.value)} />
    <label className="block text-xs text-slate-600" htmlFor="pw-confirm">Confirmer le nouveau mot de passe</label>
    <input id="pw-confirm" className={field} type="password" autoComplete="new-password" value={form.confirm} onChange={e => set('confirm', e.target.value)} aria-invalid={Boolean(mismatch)} />
    {mismatch && <p className="text-xs text-red-700">Les deux mots de passe ne correspondent pas.</p>}
    {state.error && <p role="alert" className="text-xs text-red-700">{state.error}</p>}
    <div className="flex gap-2 pt-1">
      <button type="submit" disabled={!ready || state.busy} className="rounded-lg bg-teal-700 px-3 py-2 text-sm font-medium text-white disabled:opacity-40">{state.busy ? 'Enregistrement…' : 'Enregistrer'}</button>
      {!forced && <button type="button" onClick={() => { setOpen(false); setForm({ current: '', next: '', confirm: '' }); setState({ busy: false, error: '', done: '' }); }} className="rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-700">Annuler</button>}
    </div>
  </form>;
}

// Shown right after sign-in when the administrator issued the password: nothing else opens until it is changed.
export function ForcedPasswordChange({ user, onDone, onLogout }) {
  return <main className="flex min-h-screen items-center justify-center bg-slate-50 p-4">
    <section className="w-full max-w-md space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm" aria-label="Choisir votre mot de passe">
      <div className="flex items-center gap-2 text-teal-800"><KeyRound className="h-5 w-5" /><h1 className="text-lg font-semibold text-slate-900">Choisissez votre mot de passe</h1></div>
      <p className="text-sm text-slate-600">Bonjour {user.name}. Votre mot de passe a été remis par l’administrateur : remplacez-le par un mot de passe personnel que vous seul connaissez.</p>
      <ChangePassword forced onDone={onDone} />
      <button type="button" onClick={onLogout} className="text-sm text-slate-500 underline underline-offset-2">Se déconnecter</button>
    </section>
  </main>;
}
