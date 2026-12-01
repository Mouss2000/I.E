import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AlertTriangle, Award, Plus, Repeat, Search, Trash2, UserPlus, X } from 'lucide-react';
import api from './api/client';
import { errorText, retryableRequest } from './api/contracts';
import { labDateTime, labISO } from './planningTime';
import { Button, control, Feedback, Field } from './IntegrationUI';
import { KpiCard } from './charts/ChartKit';
import { CERT_KINDS, CERT_STATES, CONTRACTS, PRESENCE_TONES, PRODUCTION_ROLES, ROLES, WEEKDAYS, defaultShifts, filterPersonnel, onboardPayload, postsLabel, seniorityLabel, shiftsSummary } from './personnelHelpers';

const TONES = {
  ok: 'border-emerald-200 bg-emerald-50 text-emerald-800', neutral: 'border-slate-200 bg-slate-50 text-slate-700',
  warning: 'border-amber-200 bg-amber-50 text-amber-900', critical: 'border-red-200 bg-red-50 text-red-800',
};
const dateLabel = value => value ? new Intl.DateTimeFormat('fr-FR').format(new Date(`${String(value).slice(0, 10)}T12:00:00`)) : '—';
const dateTimeLabel = value => value ? new Intl.DateTimeFormat('fr-FR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', timeZone: 'Africa/Casablanca' }).format(new Date(value)) : '—';
const contractLabel = value => CONTRACTS.find(([key]) => key === value)?.[1] || value;
const kindLabel = value => CERT_KINDS.find(([key]) => key === value)?.[1] || value;

function Badge({ tone = 'neutral', children }) {
  return <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium ${TONES[tone]}`}>{children}</span>;
}

function LoadBar({ value }) {
  if (value == null) return <span className="text-xs text-slate-500">Aucun horaire cette semaine</span>;
  const width = Math.min(100, Math.max(0, value));
  return <div className="flex items-center gap-2" aria-label={`Charge de la semaine : ${Math.round(value)} %`}>
    <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-100"><div className="h-full rounded-full" style={{ width: `${width}%`, background: value > 100 ? '#b42318' : '#2d8076' }} /></div>
    <span className="w-12 text-right text-xs tabular-nums text-slate-700">{Math.round(value)} %</span>
  </div>;
}

export default function PersonnelWorkspace({ focus }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [filters, setFilters] = useState({ search: '', skill: '', presence: 'ALL' });
  const [selected, setSelected] = useState(focus?.employee ?? null);
  const [onboarding, setOnboarding] = useState(false);

  const load = useCallback(() => api.get('personnel/').then(response => { const d = response.data || {}; setData({ planning_pending: Boolean(d.planning_pending), employees: d.employees || [], skills: d.skills || [], summary: { headcount: 0, on_duty: 0, absent: 0, renewals: 0, to_reassign: 0, ...d.summary } }); setError(''); }).catch(e => setError(errorText(e))), []);
  useEffect(() => { load(); }, [load]);
  // While the worker replans (about a second), refresh until the task lists are current (max ~15 s,
  // then the lists are shown anyway so a stopped worker never hides them).
  const [polls, setPolls] = useState(0);
  const replanning = Boolean(data?.planning_pending) && polls < 10;
  useEffect(() => {
    if (!replanning) return undefined;
    const timer = setTimeout(() => { setPolls(count => count + 1); load(); }, 1500);
    return () => clearTimeout(timer);
  }, [data, replanning, load]);

  const rows = useMemo(() => filterPersonnel(data?.employees || [], filters), [data, filters]);
  const current = data?.employees.find(row => row.id === selected) || null;
  const summary = data?.summary;
  const setFilter = (key, value) => setFilters(previous => ({ ...previous, [key]: value }));

  if (error && !data) return <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</p>;
  if (!data) return <p className="text-sm text-slate-500">Chargement de l’équipe…</p>;
  return <section className="space-y-5" aria-label="Personnel du laboratoire">
    <Feedback error={error} notice={notice} />
    <div className="kpi-grid">
      <KpiCard label="Effectif" value={summary.headcount} detail="Collaborateurs connus du planning" onClick={() => setFilters({ search: '', skill: '', presence: 'ALL' })} />
      <KpiCard label="En poste maintenant" value={summary.on_duty} detail="Dans leur horaire, sans absence" onClick={() => setFilter('presence', 'ON_DUTY')} />
      <KpiCard label="Absents ou indisponibles" value={summary.absent} detail="Congé, absence ou retiré du planning" onClick={() => setFilter('presence', 'AWAY')} />
      <KpiCard label="Certifications à renouveler" value={summary.renewals} detail="Expirées ou à moins de 30 jours" onClick={() => setFilter('presence', 'WARN')} />
      <KpiCard label="Tâches à réaffecter" value={summary.to_reassign} detail="Collaborateur absent ou en conflit" onClick={() => setFilter('presence', 'WARN')} />
    </div>

    <div className="flex flex-wrap items-end gap-3 rounded-2xl border border-slate-200 bg-white p-4">
      <label className="block min-w-[200px] flex-1 space-y-2 text-sm text-slate-600">Rechercher<span className="relative block"><Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" /><input className={`${control} pl-9`} value={filters.search} onChange={e => setFilter('search', e.target.value)} placeholder="Nom ou poste" /></span></label>
      <div className="min-w-[200px]"><Field label="Qui peut faire cette tâche ?"><select className={control} value={filters.skill} onChange={e => setFilter('skill', e.target.value)}><option value="">Toutes compétences</option>{data.skills.map(skill => <option key={skill} value={skill}>{skill}</option>)}</select></Field></div>
      <div className="min-w-[180px]"><Field label="Présence"><select className={control} value={filters.presence} onChange={e => setFilter('presence', e.target.value)}><option value="ALL">Tous</option><option value="ON_DUTY">En poste</option><option value="AWAY">Absents / indisponibles</option><option value="WARN">Avec avertissement</option></select></Field></div>
      <button type="button" onClick={() => setOnboarding(true)} className="inline-flex items-center gap-2 rounded-xl bg-teal-700 px-4 py-2 text-sm font-medium text-white hover:bg-teal-800"><UserPlus className="h-4 w-4" />Nouveau collaborateur</button>
    </div>
    {filters.skill && <p className="text-sm text-slate-600">{rows.length} collaborateur(s) avec la compétence « {filters.skill} » valide. Le planning n’affecte une tâche qu’à ces personnes.</p>}

    <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
      {rows.map(row => <article key={row.id} className="flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white p-4">
        <header className="flex items-start justify-between gap-3">
          <div><h3 className="font-semibold text-slate-900">{row.name}</h3><p className="text-xs text-slate-500">{postsLabel(row)} · {contractLabel(row.contract_type)} · depuis le {dateLabel(row.hire_date)} ({seniorityLabel(row.seniority_months)})</p></div>
          <Badge tone={PRESENCE_TONES[row.presence.status]}>{row.presence.label}</Badge>
        </header>
        <p className="text-xs text-slate-600">{row.presence.detail}</p>
        <div className="flex flex-wrap gap-1.5">{row.qualifications.length ? row.qualifications.map(q => <Badge key={q.id} tone={q.expired ? 'critical' : 'neutral'}>{q.expired ? <s>{q.qualification}</s> : q.qualification} · niv. {q.proficiency_level}</Badge>) : <span className="text-xs text-slate-500">Aucune compétence déclarée</span>}</div>
        <div className="flex flex-wrap gap-1.5">{row.certifications.map(c => <Badge key={c.id} tone={CERT_STATES[c.state][1]}><Award className="h-3 w-3" />{c.title}</Badge>)}</div>
        <div><p className="mb-1 text-xs text-slate-500">Charge de la semaine · {row.open_tasks} tâche(s) ouverte(s)</p><LoadBar value={row.load.utilization} /></div>
        {row.warnings.length > 0 && <ul className="space-y-1">{row.warnings.map(w => <li key={w.text} className={`flex gap-2 rounded-lg border px-2 py-1 text-xs ${TONES[w.level]}`}><AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />{w.text}</li>)}</ul>}
        <div className="mt-auto"><Button onClick={() => setSelected(row.id)} aria-label={`Fiche de ${row.name}`}>Ouvrir la fiche</Button></div>
      </article>)}
      {!rows.length && <p className="text-sm text-slate-500">Aucun collaborateur ne correspond à ces filtres.</p>}
    </div>

    {current && <EmployeeSheet row={current} pending={replanning} taken={data.employees.filter(e => e.id !== current.id).map(e => e.platform_account).filter(Boolean)} skills={data.skills} onClose={() => setSelected(null)} onChanged={message => { setNotice(message); setPolls(0); load(); }} onError={setError} />}
    {onboarding && <OnboardForm skills={data.skills} onClose={() => setOnboarding(false)} onCreated={row => { setOnboarding(false); setNotice(`${row.name} a été ajouté(e) à l’équipe et au planning.`); load().then(() => setSelected(row.id)); }} />}
  </section>;
}

function Dialog({ title, onClose, children }) {
  useEffect(() => { const key = e => { if (e.key === 'Escape') onClose(); }; window.addEventListener('keydown', key); return () => window.removeEventListener('keydown', key); }, [onClose]);
  // Portal: the page-enter animation uses a transform, which would trap position:fixed inside the main area.
  return createPortal(<div className="fixed inset-0 z-50 flex justify-end bg-slate-900/30" onClick={onClose}>
    <div role="dialog" aria-modal="true" aria-label={title} className="h-full w-full max-w-2xl overflow-y-auto bg-white p-5 shadow-2xl sm:p-6" onClick={e => e.stopPropagation()}>
      <div className="mb-4 flex items-center justify-between gap-3"><h2 className="text-lg font-semibold text-slate-900">{title}</h2><button type="button" onClick={onClose} aria-label="Fermer" className="rounded-lg p-2 text-slate-500 hover:bg-slate-100"><X className="h-5 w-5" /></button></div>
      {children}
    </div>
  </div>, document.body);
}

const emptyCert = () => ({ kind: 'CERTIFICATION', title: '', issuer: '', obtained_on: '', expires_on: '', qualification: '' });

function CertificationFields({ value, onChange, skills }) {
  const listId = useId();
  const set = (key, v) => onChange({ ...value, [key]: v });
  return <div className="grid gap-3 sm:grid-cols-2">
    <Field label="Type"><select className={control} value={value.kind} onChange={e => set('kind', e.target.value)}>{CERT_KINDS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
    <Field label="Intitulé"><input className={control} maxLength={160} value={value.title} onChange={e => set('title', e.target.value)} placeholder="ex. BTS Prothèse dentaire" /></Field>
    <Field label="Organisme"><input className={control} maxLength={160} value={value.issuer} onChange={e => set('issuer', e.target.value)} /></Field>
    <Field label="Compétence liée (facultatif)"><input className={control} list={listId} value={value.qualification} onChange={e => set('qualification', e.target.value)} /></Field>
    <Field label="Obtenu le"><input className={control} type="date" value={value.obtained_on} onChange={e => set('obtained_on', e.target.value)} /></Field>
    <Field label="Expire le (vide = sans expiration)"><input className={control} type="date" value={value.expires_on} onChange={e => set('expires_on', e.target.value)} /></Field>
    <datalist id={listId}>{skills.map(skill => <option key={skill} value={skill} />)}</datalist>
  </div>;
}

function EmployeeSheet({ row, pending, taken, skills, onClose, onChanged, onError }) {
  const [cert, setCert] = useState(null);
  const [skill, setSkill] = useState({ qualification: '', proficiency_level: 3, valid_until: '' });
  const [busy, setBusy] = useState(false);
  const run = async (action, message) => { setBusy(true); try { await action(); onChanged(message); } catch (e) { onError(errorText(e)); } finally { setBusy(false); } };
  const saveCert = () => run(async () => { await api.post('personnel/certifications/', { ...cert, employee: row.id, expires_on: cert.expires_on || null }); setCert(null); }, 'Certification enregistrée.');
  const saveSkill = () => run(async () => { await api.post('planning/qualifications/', { employee: row.id, qualification: skill.qualification.trim(), proficiency_level: Number(skill.proficiency_level), valid_until: skill.valid_until || null }); setSkill({ qualification: '', proficiency_level: 3, valid_until: '' }); }, 'Compétence ajoutée. Le planning en tient compte.');
  return <Dialog title={`Fiche de ${row.name}`} onClose={onClose}>
    <div className="space-y-6 text-sm">
      <section className="grid gap-2 sm:grid-cols-2">
        <p><span className="text-slate-500">Poste :</span> {postsLabel(row)}</p>
        <p><span className="text-slate-500">Contrat :</span> {contractLabel(row.contract_type)}</p>
        <p><span className="text-slate-500">Entrée :</span> {dateLabel(row.hire_date)} · {seniorityLabel(row.seniority_months)}</p>
        <p><span className="text-slate-500">Compte de connexion :</span> {row.account || 'Aucun (demander à l’administrateur)'}</p>
        <p className="sm:col-span-2"><span className="text-slate-500">Horaires :</span> {shiftsSummary(row.shifts)}</p>
        <p className="sm:col-span-2"><span className="text-slate-500">Aujourd’hui :</span> {row.presence.label} — {row.presence.detail}</p>
        {row.absences.map(a => <p key={a.id} className="sm:col-span-2 text-amber-900">Absence du {dateTimeLabel(a.starts_at)} au {dateTimeLabel(a.ends_at)}{a.notes ? ` · ${a.notes}` : ''}</p>)}
        <div className="sm:col-span-2"><SecondaryPosts key={(row.secondary_roles || []).join()} row={row} busy={busy} onSave={roles => run(() => api.patch(`employee-profiles/${row.id}/`, { secondary_roles: roles }), roles.length ? `${row.name} couvre aussi : ${roles.map(r => ROLES.find(([k]) => k === r)?.[1] || r).join(', ')}.` : `${row.name} n’a plus de poste secondaire.`)} /></div>
        <div className="sm:col-span-2"><label className="inline-flex items-center gap-2"><input type="checkbox" checked={row.is_available} disabled={busy} onChange={e => run(() => api.patch(`employee-profiles/${row.id}/`, { is_available: e.target.checked }), e.target.checked ? `${row.name} est de nouveau disponible pour le planning.` : `${row.name} est retiré(e) du planning.`)} />Disponible pour le planning</label></div>
      </section>

      {pending ? <p role="status" className="rounded-lg border border-teal-200 bg-teal-50 px-3 py-2 text-sm text-teal-900">Replanification en cours… les tâches se mettent à jour.</p>
        : <Reassign row={row} onChanged={onChanged} onError={onError} />}
      <AccountLink key={row.platform_account || 'none'} row={row} taken={taken} busy={busy} run={run} />
      <AbsenceForm row={row} busy={busy} run={run} />

      <section className="space-y-2">
        <h3 className="font-semibold text-slate-900">Diplômes et certifications</h3>
        <p className="text-xs text-slate-500">Fiche déclarative, sans document joint. Une certification expirée affiche un avertissement mais ne bloque pas le planning.</p>
        <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead className="text-xs text-slate-500"><tr><th className="py-1 pr-3">Intitulé</th><th className="py-1 pr-3">Type</th><th className="py-1 pr-3">Obtenu</th><th className="py-1 pr-3">Expire</th><th className="py-1 pr-3">État</th><th /></tr></thead>
          <tbody>{row.certifications.map(c => <tr key={c.id} className="border-t border-slate-100">
            <td className="py-2 pr-3"><div className="font-medium">{c.title}</div><div className="text-xs text-slate-500">{[c.issuer, c.qualification && `compétence ${c.qualification}`].filter(Boolean).join(' · ')}</div></td>
            <td className="py-2 pr-3">{kindLabel(c.kind)}</td><td className="py-2 pr-3">{dateLabel(c.obtained_on)}</td><td className="py-2 pr-3">{c.expires_on ? dateLabel(c.expires_on) : '—'}</td>
            <td className="py-2 pr-3"><Badge tone={CERT_STATES[c.state][1]}>{CERT_STATES[c.state][0]}</Badge></td>
            <td className="py-2"><button type="button" disabled={busy} aria-label={`Supprimer ${c.title}`} onClick={() => window.confirm(`Supprimer « ${c.title} » ?`) && run(() => api.delete(`personnel/certifications/${c.id}/`), 'Certification supprimée.')} className="rounded-lg p-1.5 text-slate-500 hover:bg-red-50 hover:text-red-700"><Trash2 className="h-4 w-4" /></button></td>
          </tr>)}{!row.certifications.length && <tr><td colSpan={6} className="py-2 text-slate-500">Aucun diplôme enregistré.</td></tr>}</tbody></table></div>
        {cert ? <div className="space-y-3 rounded-xl border border-slate-200 p-3"><CertificationFields value={cert} onChange={setCert} skills={skills} /><div className="flex gap-2"><Button disabled={busy || !cert.title.trim() || !cert.obtained_on} onClick={saveCert}>Enregistrer</Button><Button onClick={() => setCert(null)}>Annuler</Button></div></div>
          : <Button onClick={() => setCert(emptyCert())}><span className="inline-flex items-center gap-1"><Plus className="h-4 w-4" />Ajouter un diplôme ou une certification</span></Button>}
      </section>

      <section className="space-y-2">
        <h3 className="font-semibold text-slate-900">Compétences utilisées par le planning</h3>
        <div className="flex flex-wrap gap-1.5">{row.qualifications.map(q => <Badge key={q.id} tone={q.expired ? 'critical' : 'neutral'}>{q.qualification} · niv. {q.proficiency_level}{q.valid_until ? ` · jusqu’au ${dateLabel(q.valid_until)}` : ''}</Badge>)}</div>
        <div className="grid gap-3 sm:grid-cols-[1fr_110px_160px_auto] sm:items-end">
          <Field label="Compétence"><input className={control} list="personnel-skills-sheet" value={skill.qualification} onChange={e => setSkill({ ...skill, qualification: e.target.value })} placeholder="ex. cad-zircone" /></Field>
          <Field label="Niveau"><select className={control} value={skill.proficiency_level} onChange={e => setSkill({ ...skill, proficiency_level: e.target.value })}>{[1, 2, 3, 4, 5].map(n => <option key={n} value={n}>{n}</option>)}</select></Field>
          <Field label="Valable jusqu’au"><input className={control} type="date" value={skill.valid_until} onChange={e => setSkill({ ...skill, valid_until: e.target.value })} /></Field>
          <Button disabled={busy || !/^[-a-zA-Z0-9_]+$/.test(skill.qualification.trim())} onClick={saveSkill}>Ajouter</Button>
          <datalist id="personnel-skills-sheet">{skills.map(s => <option key={s} value={s} />)}</datalist>
        </div>
        <p className="text-xs text-slate-500">Horaires détaillés, absences et suppression de compétences : Planning → Paramètres et équipe.</p>
      </section>
    </div>
  </Dialog>;
}

function OnboardForm({ skills, onClose, onCreated }) {
  const [form, setForm] = useState(() => ({ first_name: '', last_name: '', role: 'CAO', contract_type: 'CDI', platform_account: '',
    hire_date: new Intl.DateTimeFormat('sv-SE', { timeZone: 'Africa/Casablanca' }).format(new Date()),
    qualifications: [{ qualification: '', proficiency_level: 3, valid_until: '' }], shifts: defaultShifts(), certifications: [], secondary_roles: [] }));
  const [accounts, setAccounts] = useState([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.get('planning/accounts/').then(r => setAccounts(r.data || [])).catch(() => setAccounts([])); }, []);
  const set = (key, value) => setForm(previous => ({ ...previous, [key]: value }));
  const setItem = (key, index, value) => set(key, form[key].map((item, i) => i === index ? value : item));
  const activeDays = new Set(form.shifts.map(s => s.weekday));
  const toggleDay = day => set('shifts', activeDays.has(day) ? form.shifts.filter(s => s.weekday !== day) : [...form.shifts, { weekday: day, start_time: form.shifts[0]?.start_time || '08:00', end_time: form.shifts[0]?.end_time || '17:00' }].sort((a, b) => a.weekday - b.weekday));
  const setHours = (key, value) => set('shifts', form.shifts.map(s => ({ ...s, [key]: value })));
  const ready = form.first_name.trim() && form.last_name.trim() && form.hire_date;
  const submit = async event => {
    event.preventDefault(); setBusy(true); setError('');
    try { const response = await api.post('personnel/onboard/', onboardPayload(form)); onCreated(response.data); }
    catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  };
  return <Dialog title="Nouveau collaborateur" onClose={onClose}>
    <form onSubmit={submit} className="space-y-6 text-sm">
      <p className="text-xs text-slate-500">Une seule étape : identité, contrat, compétences et horaires. La personne apparaît aussitôt dans le planning. Le compte de connexion reste créé par l’administrateur de la plateforme.</p>
      <section className="grid gap-3 sm:grid-cols-2">
        <Field label="Prénom"><input className={control} required maxLength={80} value={form.first_name} onChange={e => set('first_name', e.target.value)} /></Field>
        <Field label="Nom"><input className={control} required maxLength={80} value={form.last_name} onChange={e => set('last_name', e.target.value)} /></Field>
        <Field label="Poste principal"><select className={control} value={form.role} onChange={e => set('role', e.target.value)}>{ROLES.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
        <Field label="Type de contrat"><select className={control} value={form.contract_type} onChange={e => set('contract_type', e.target.value)}>{CONTRACTS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
        <Field label="Date d’entrée"><input className={control} type="date" required value={form.hire_date} onChange={e => set('hire_date', e.target.value)} /></Field>
        <Field label="Compte de connexion (facultatif)"><select className={control} value={form.platform_account} onChange={e => set('platform_account', e.target.value)}><option value="">Aucun pour l’instant</option>{accounts.map(a => <option key={a.id} value={a.id}>{a.name} · {a.workstation_role || a.role}</option>)}</select></Field>
      </section>

      {form.role !== 'COURSIER' && <section className="space-y-2">
        <h3 className="font-semibold text-slate-900">Postes secondaires</h3>
        <p className="text-xs text-slate-500">Postes que cette personne peut aussi tenir. Le planning peut alors lui confier ces tâches, et elle les voit dans son « À faire ».</p>
        <PostChips value={form.secondary_roles.filter(r => r !== form.role)} exclude={form.role} onChange={roles => set('secondary_roles', roles)} />
      </section>}

      <section className="space-y-2">
        <h3 className="font-semibold text-slate-900">Horaires de la semaine</h3>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Jours travaillés">{WEEKDAYS.map((label, day) => <button type="button" key={label} aria-pressed={activeDays.has(day)} onClick={() => toggleDay(day)} className={`rounded-lg border px-3 py-1.5 text-xs font-medium ${activeDays.has(day) ? 'border-teal-600 bg-teal-50 text-teal-800' : 'border-slate-200 text-slate-500'}`}>{label}</button>)}</div>
        <div className="grid max-w-sm grid-cols-2 gap-3"><Field label="Début"><input className={control} type="time" value={form.shifts[0]?.start_time || '08:00'} onChange={e => setHours('start_time', e.target.value)} disabled={!form.shifts.length} /></Field><Field label="Fin"><input className={control} type="time" value={form.shifts[0]?.end_time || '17:00'} onChange={e => setHours('end_time', e.target.value)} disabled={!form.shifts.length} /></Field></div>
        <p className="text-xs text-slate-500">{form.shifts.length ? shiftsSummary(form.shifts) : 'Aucun jour choisi : les horaires du laboratoire s’appliquent.'}</p>
      </section>

      <section className="space-y-2">
        <h3 className="font-semibold text-slate-900">Compétences</h3>
        <p className="text-xs text-slate-500">Le planning n’affecte une tâche qu’à une personne qui a la compétence demandée.</p>
        {form.qualifications.map((q, index) => <div key={index} className="grid gap-2 sm:grid-cols-[1fr_100px_150px_auto] sm:items-end">
          <Field label="Compétence"><input className={control} list="onboard-skills" value={q.qualification} onChange={e => setItem('qualifications', index, { ...q, qualification: e.target.value })} placeholder="ex. cad-zircone" /></Field>
          <Field label="Niveau"><select className={control} value={q.proficiency_level} onChange={e => setItem('qualifications', index, { ...q, proficiency_level: e.target.value })}>{[1, 2, 3, 4, 5].map(n => <option key={n} value={n}>{n}</option>)}</select></Field>
          <Field label="Valable jusqu’au"><input className={control} type="date" value={q.valid_until} onChange={e => setItem('qualifications', index, { ...q, valid_until: e.target.value })} /></Field>
          <button type="button" aria-label="Retirer cette compétence" onClick={() => set('qualifications', form.qualifications.filter((_, i) => i !== index))} className="rounded-lg p-2 text-slate-500 hover:bg-slate-100"><Trash2 className="h-4 w-4" /></button>
        </div>)}
        <datalist id="onboard-skills">{skills.map(s => <option key={s} value={s} />)}</datalist>
        <Button onClick={() => set('qualifications', [...form.qualifications, { qualification: '', proficiency_level: 3, valid_until: '' }])}>Ajouter une compétence</Button>
      </section>

      <section className="space-y-2">
        <h3 className="font-semibold text-slate-900">Diplômes et certifications</h3>
        {form.certifications.map((c, index) => <div key={index} className="space-y-2 rounded-xl border border-slate-200 p-3"><CertificationFields value={c} onChange={value => setItem('certifications', index, value)} skills={skills} /><Button onClick={() => set('certifications', form.certifications.filter((_, i) => i !== index))}>Retirer</Button></div>)}
        <Button onClick={() => set('certifications', [...form.certifications, emptyCert()])}>Ajouter un diplôme ou une certification</Button>
      </section>

      {error && <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-3 text-red-800">{error}</p>}
      <div className="flex gap-2"><button type="submit" disabled={!ready || busy} className="rounded-xl bg-teal-700 px-4 py-2 text-sm font-medium text-white disabled:opacity-40">{busy ? 'Enregistrement…' : 'Ajouter à l’équipe'}</button><Button onClick={onClose}>Annuler</Button></div>
    </form>
  </Dialog>;
}

function PostChips({ value, exclude, onChange, disabled }) {
  return <div className="flex flex-wrap gap-2" role="group" aria-label="Postes secondaires">{PRODUCTION_ROLES.filter(([key]) => key !== exclude).map(([key, label]) => {
    const on = value.includes(key);
    return <button type="button" key={key} disabled={disabled} aria-pressed={on} onClick={() => onChange(on ? value.filter(r => r !== key) : [...value, key])} className={`rounded-lg border px-3 py-1.5 text-xs font-medium ${on ? 'border-teal-600 bg-teal-50 text-teal-800' : 'border-slate-200 text-slate-500'}`}>{label}</button>;
  })}</div>;
}

function SecondaryPosts({ row, busy, onSave }) {
  const [roles, setRoles] = useState(row.secondary_roles || []);
  const changed = [...roles].sort().join() !== [...(row.secondary_roles || [])].sort().join();
  if (row.role === 'COURSIER') return null;
  return <div className="space-y-2 rounded-xl border border-slate-200 p-3">
    <p className="font-medium text-slate-900">Postes secondaires</p>
    <p className="text-xs text-slate-500">Le planning peut confier à {row.name} les tâches de ces postes, et elles apparaissent dans son « À faire ».</p>
    <PostChips value={roles} exclude={row.role} onChange={setRoles} disabled={busy} />
    {changed && <Button disabled={busy} onClick={() => onSave(roles)}>Enregistrer les postes</Button>}
  </div>;
}

function AbsenceForm({ row, busy, run }) {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ start: '', end: '', notes: '' });
  const valid = form.start && form.end && form.start < form.end;
  const save = () => run(async () => {
    await api.post('planning/availability/', { employee: row.id, availability_type: 'ABSENCE', starts_at: labISO(form.start), ends_at: labISO(form.end), notes: form.notes.trim() });
    setOpen(false); setForm({ start: '', end: '', notes: '' });
  }, `Absence enregistrée pour ${row.name}. Le planning replace ses tâches non verrouillées sur les collaborateurs présents.`);
  return <section className="space-y-2">
    <h3 className="font-semibold text-slate-900">Absence</h3>
    {!open ? <Button onClick={() => setOpen(true)}>Déclarer une absence</Button> : <div className="space-y-3 rounded-xl border border-slate-200 p-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Du"><input className={control} type="datetime-local" value={form.start} onChange={e => setForm({ ...form, start: e.target.value })} /></Field>
        <Field label="Au"><input className={control} type="datetime-local" value={form.end} onChange={e => setForm({ ...form, end: e.target.value })} /></Field>
      </div>
      <Field label="Motif (facultatif)"><input className={control} maxLength={500} value={form.notes} onChange={e => setForm({ ...form, notes: e.target.value })} placeholder="ex. Congé, maladie, formation" /></Field>
      <p className="text-xs text-slate-500">Les tâches non commencées et non verrouillées sont replanifiées automatiquement. Les tâches verrouillées apparaissent ci-dessus, avec les remplaçants proposés.</p>
      <div className="flex gap-2"><Button disabled={busy || !valid} onClick={save}>Enregistrer l’absence</Button><Button onClick={() => setOpen(false)}>Annuler</Button></div>
    </div>}
  </section>;
}

function Reassign({ row, onChanged, onError }) {
  const [options, setOptions] = useState({});
  const [busy, setBusy] = useState('');
  const request = useRef(retryableRequest());
  if (!row.to_reassign?.length) return null;
  const load = async task => {
    setBusy(task.id);
    try { const response = await api.get(`planning/tasks/${task.id}/suggestions/`); setOptions(previous => ({ ...previous, [task.id]: response.data })); }
    catch (e) { onError(errorText(e)); } finally { setBusy(''); }
  };
  const assign = async (task, choice) => {
    setBusy(task.id);
    try {
      await request.current(api, `planning/tasks/${task.id}/assign/`, { employee: choice.employee, start: choice.start, end: choice.end, machine: choice.machine, machine_slot: choice.machine_slot, notes: `Réaffectation : ${row.name} absent(e) ou en conflit.` });
      onChanged(`« ${task.title} » (${task.patient_ref}) est réaffectée à ${choice.name}.`);
    } catch (e) { onError(errorText(e)); } finally { setBusy(''); }
  };
  return <section className="space-y-2" aria-label="Tâches à réaffecter">
    <h3 className="font-semibold text-slate-900">Tâches à réaffecter</h3>
    <p className="text-xs text-slate-500">Remplaçants classés par le planning : même poste (ou poste secondaire), compétences, horaires, absences et charge.</p>
    <ul className="space-y-2">{row.to_reassign.map(task => {
      const found = options[task.id];
      return <li key={task.id} className="space-y-2 rounded-xl border border-red-200 bg-red-50/40 p-3">
        <div className="flex flex-wrap items-start justify-between gap-2"><div><p className="font-medium text-slate-900">{task.title} · {task.patient_ref}</p><p className="text-xs text-slate-600">Prévu {labDateTime(task.planned_start)}{task.locked ? ' · verrouillée' : ''} · {task.reason}</p></div>
          {!found && <Button disabled={busy === task.id} onClick={() => load(task)}><span className="inline-flex items-center gap-1"><Repeat className="h-4 w-4" />Voir les remplaçants</span></Button>}</div>
        {found && !found.movable && <p className="text-xs text-amber-900">{found.reason}</p>}
        {found?.movable && !found.results.length && <p className="text-xs text-amber-900">Aucun collaborateur présent ne peut la prendre dans l’horizon du planning. Ajoutez un poste secondaire à quelqu’un, ou intervenez depuis le dossier.</p>}
        {found?.movable && found.results.map(choice => <div key={choice.employee} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm">
          <div><strong>{choice.name}</strong> <span className="text-xs text-slate-500">· début {labDateTime(choice.start)}{choice.via_secondary ? ' · via poste secondaire' : ''}{choice.late ? ' · finirait après l’échéance' : ''}</span></div>
          <Button disabled={busy === task.id} onClick={() => assign(task, choice)} aria-label={`Réaffecter à ${choice.name}`}>Réaffecter</Button>
        </div>)}
      </li>;
    })}</ul>
  </section>;
}

// Links a login (created by the platform administrator) to this person, also after onboarding.
function AccountLink({ row, taken, busy, run }) {
  const [accounts, setAccounts] = useState([]);
  const [value, setValue] = useState(row.platform_account ? String(row.platform_account) : '');
  useEffect(() => { api.get('planning/accounts/').then(r => setAccounts(r.data || [])).catch(() => setAccounts([])); }, []);
  const options = accounts.filter(a => !taken.includes(a.id) && (row.role === 'COURSIER' ? a.role === 'COURIER' : a.role === 'LAB' && a.workstation_role === row.role));
  const changed = value !== (row.platform_account ? String(row.platform_account) : '');
  return <section className="space-y-2">
    <h3 className="font-semibold text-slate-900">Compte de connexion</h3>
    <div className="flex flex-wrap items-end gap-3">
      <div className="min-w-[220px] flex-1"><Field label="Compte utilisé par cette personne"><select className={control} value={value} onChange={e => setValue(e.target.value)}><option value="">Aucun</option>{options.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}</select></Field></div>
      {changed && <Button disabled={busy} onClick={() => run(() => api.patch(`employee-profiles/${row.id}/`, { platform_account: value ? Number(value) : null }), value ? `Compte lié à ${row.name}.` : `Compte retiré de ${row.name}.`)}>Enregistrer le compte</Button>}
    </div>
    <p className="text-xs text-slate-500">Seuls les comptes libres du même poste sont proposés. Les nouveaux comptes sont créés par l’administrateur.</p>
  </section>;
}
