import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import api from './api/client';
import { allRows, errorText } from './api/contracts';
import CaseWorkspace from './CaseWorkspace';
import { addDays, labDate, labISO, labLongDate, labTime, taskLabels } from './planningTime';

const today = () => new Intl.DateTimeFormat('sv-SE', { timeZone: 'Africa/Casablanca' }).format(new Date());
const TONE = { IN_PROGRESS: 'border-teal-300 bg-teal-50', PAUSED: 'border-amber-300 bg-amber-50', BLOCKED: 'border-red-300 bg-red-50' };

// Step 8.11 "Mon planning": the signed-in technician's own tasks for the next 7 days, nothing else.
export default function MyPlanning({ orders = [], refresh }) {
  const [tasks, setTasks] = useState(null);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState(null);
  const opener = useRef(null);
  const [start] = useState(today);
  const load = useCallback(() => allRows(api, 'planning/tasks/', { employee: 'me', start: labISO(`${start}T00:00`), end: labISO(`${addDays(start, 7)}T00:00`) })
    .then(rows => { setTasks(rows.filter(t => !['COMPLETED', 'CANCELLED'].includes(t.status))); setError(''); })
    .catch(e => setError(errorText(e))), [start]);
  useEffect(() => { load(); }, [load]);

  const days = useMemo(() => {
    const groups = new Map();
    for (const task of [...(tasks || [])].sort((a, b) => Date.parse(a.planned_start || '9999') - Date.parse(b.planned_start || '9999'))) {
      const key = task.planned_start ? labDate(task.planned_start) : 'sans-creneau';
      groups.set(key, [...(groups.get(key) || []), task]);
    }
    return [...groups.entries()];
  }, [tasks]);

  if (error && !tasks) return <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</p>;
  if (!tasks) return <p className="text-sm text-slate-500">Chargement de votre planning…</p>;
  return <section className="space-y-5" aria-label="Mon planning">
    <p className="text-sm text-slate-600">Vos tâches des 7 prochains jours, telles que le planning les a réparties. Pour agir, ouvrez le dossier ou passez par « À faire ».</p>
    {!tasks.length && <p className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-600">Aucune tâche planifiée pour vous sur les 7 prochains jours.</p>}
    {days.map(([day, rows]) => <div key={day} className="space-y-2">
      <h3 className="font-semibold text-slate-900">{day === 'sans-creneau' ? 'Sans créneau' : day === start ? `Aujourd’hui · ${labLongDate(day)}` : labLongDate(day)}</h3>
      <ul className="space-y-2">{rows.map(task => {
        const order = orders.find(o => o.id === task.prescription);
        return <li key={task.id} className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-white p-3 ${TONE[task.status] || 'border-slate-200'}`}>
          <div className="min-w-0">
            <p className="font-medium text-slate-900">{task.planned_start ? `${labTime(task.planned_start)}–${labTime(task.planned_end)}` : 'Non planifiée'} · {task.title}</p>
            <p className="text-xs text-slate-600">{task.patient_ref} · {taskLabels[task.status] || task.status}{task.blocking_reason ? ` · ${task.blocking_reason}` : ''}</p>
          </div>
          {order && <button type="button" className="rounded-xl border border-teal-600/30 bg-teal-600/10 px-3 py-1.5 text-sm text-teal-800" onClick={event => { opener.current = event.currentTarget; setSelected(order); }} aria-label={`Ouvrir le dossier ${task.patient_ref}`}>Ouvrir le dossier</button>}
        </li>;
      })}</ul>
    </div>)}
    {selected && <CaseWorkspace key={selected.id} order={selected} refresh={async () => { await refresh?.(); await load(); }} returnFocus={opener} onClose={() => setSelected(null)} />}
  </section>;
}
