import { useState } from 'react';
import { ArrowRight } from 'lucide-react';
import platform from './api/platform';
import { errorText } from './api/contracts';
import { Feedback } from './IntegrationUI';
import { useTenant } from './contexts/useTenant';
import SidebarLogo from './SidebarLogo';
import { productVersion } from './version';
import { DentalTooth } from './ToothPicker';
import { previewMode } from './api/preview';

const inputClass = 'mt-2 w-full rounded-xl border border-slate-200 bg-white px-3 py-3 text-sm text-slate-900 outline-none focus:border-sky-400 focus:ring-1 focus:ring-sky-400 disabled:opacity-50';

export default function DemoLogin({ setUser }) {
  const [name, setName] = useState(previewMode ? 'Démo' : '');
  const [password, setPassword] = useState(previewMode ? 'demo' : '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [forgot, setForgot] = useState(false); // "Mot de passe oublié ?" sends a request to the administrator
  const [helpSent, setHelpSent] = useState('');
  const { setTenant, clearTenant } = useTenant();
  // Only an e-mail (or login name) and a password: the account itself opens the right space and laboratory,
  // so the signed-out page never lists laboratories or roles.

  async function requestHelp(event) {
    event.preventDefault();
    if (busy) return;
    setBusy(true); setError('');
    try {
      const { data } = await platform.post('password-help/', { name: name.trim() });
      setHelpSent(data.detail);
    } catch (err) { setError(errorText(err)); } finally { setBusy(false); }
  }
  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    if (forgot) return requestHelp(event);
    setBusy(true); setError('');
    try {
      let user;
      {
        const { data } = await platform.post('login/', { name: name.trim(), password });
        const role = { ADMIN: 'Administrateur', DENTIST: 'Cabinet Dentaire', LAB: 'Laboratoire', COURIER: 'Coursier' }[data.account.role];
        user = { id: data.account.id, name: data.account.name, role, email: data.account.email, workstation_role: data.account.workstation_role, must_change_password: Boolean(data.account.must_change_password) };
        if (data.account.laboratory_id) setTenant(data.account.laboratory_id, data.account.laboratory_name);
        else clearTenant();
        sessionStorage.setItem('demo_token', data.token);
      }
      sessionStorage.setItem('demo_user', JSON.stringify(user)); setUser(user);
    } catch (err) {
      setError(errorText(err));
    } finally { setBusy(false); }
  }

  return <div className="login-page"><div className="login-art"><span className="section-kicker">LABORATOIRES DE PROTHÈSES DENTAIRES</span><h2>Le savoir-faire dentaire,<br/>la gestion en toute clarté.</h2><div className="login-tooth-orbit"><span/><DentalTooth number={16}/><i/></div><p>De la prescription à la livraison,<br/>pilotez la fabrication de vos prothèses.</p><div className="login-art-footer"><span>Gestion Labo</span><span>Production & collaboration</span></div></div><section className="w-full max-w-lg rounded-3xl border border-slate-200/80 bg-slate-50 p-6 shadow-2xl backdrop-blur-md sm:p-8">
    <SidebarLogo />
    <h1 className="text-center text-2xl font-semibold">Votre espace Gestion Labo</h1><p className="mt-3 text-center text-sm text-slate-500">Identifiez-vous avec votre e-mail ou votre identifiant.</p>
    <form onSubmit={submit} className="mt-7 space-y-5"><fieldset disabled={busy} className="space-y-5">
      <label htmlFor="login-name" className="block text-sm text-slate-600">E-mail ou identifiant<input id="login-name" autoComplete="username" required maxLength={254} pattern=".*\S.*" value={name} onChange={event => setName(event.target.value)} placeholder="nom@exemple.ma" className={inputClass} /></label>
      {!forgot && <label htmlFor="login-password" className="block text-sm text-slate-600">Mot de passe<input id="login-password" type="password" autoComplete="current-password" required maxLength={256} value={password} onChange={event => setPassword(event.target.value)} className={inputClass} /></label>}
    </fieldset>
    {forgot && (helpSent ? <p role="status" className="rounded-xl border border-teal-200 bg-teal-50 p-3 text-sm text-teal-900">{helpSent}</p>
      : <p className="text-xs text-slate-500">Indiquez votre e-mail ou votre identifiant : l’administrateur recevra votre demande et vous remettra un mot de passe temporaire, à changer à la connexion.</p>)}
    <Feedback error={error} />
    <button disabled={busy || (forgot && Boolean(helpSent))} className="flex w-full items-center justify-center gap-2 rounded-xl bg-teal-600 px-4 py-3 font-medium hover:bg-teal-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-400 disabled:opacity-50">{forgot ? (busy ? 'Envoi…' : helpSent ? 'Demande envoyée' : 'Envoyer la demande à l’administrateur') : busy ? 'Connexion…' : 'Accéder à mon espace'}<ArrowRight aria-hidden="true" className="h-4 w-4" /></button></form>
    <p className="mt-4 text-center text-sm"><button type="button" onClick={() => { setForgot(value => !value); setHelpSent(''); setError(''); }} className="text-teal-800 underline underline-offset-2">{forgot ? '← Retour à la connexion' : 'Mot de passe oublié ?'}</button></p>
    <p className="mt-4 text-xs leading-relaxed text-slate-500">Accès personnel sécurisé. Pour obtenir un compte, contactez l’administration.</p>
    <p className="mt-4 text-center text-xs font-medium text-teal-800">{productVersion}</p>
  </section></div>;
}
