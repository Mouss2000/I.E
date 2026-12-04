import { useEffect, useRef, useState } from 'react';
import { Sparkles, X } from 'lucide-react';
import api from './api/client';
import { errorText, retryableRequest, workstation } from './api/contracts';
import { MAX_CHARS, outgoing, replanResult, suggestionsFor } from './assistantHelpers';

// AI helper: answers from the lab's data through read-only server tools; actions need the user's click.
export default function AssistantPanel() {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState('');
  const [busy, setBusy] = useState(false);
  const [replan, setReplan] = useState({ state: 'idle', text: '' });
  const log = useRef(null);
  const input = useRef(null);
  const polling = useRef(null);
  const request = useRef(retryableRequest());
  const role = workstation();

  useEffect(() => () => clearTimeout(polling.current), []);
  useEffect(() => { if (open) input.current?.focus(); }, [open]);
  useEffect(() => { log.current?.scrollTo?.({ top: log.current.scrollHeight }); }, [messages, busy, replan]);
  useEffect(() => {
    if (!open) return undefined;
    const close = event => { if (event.key === 'Escape') setOpen(false); };
    document.addEventListener('keydown', close);
    return () => document.removeEventListener('keydown', close);
  }, [open]);

  async function ask(text) {
    const value = text.trim();
    if (!value || busy) return;
    const payload = outgoing(messages, value);
    setMessages(rows => [...rows, { role: 'user', text: value }]);
    setQuestion(''); setBusy(true);
    try {
      const { data } = await api.post('assistant/', { messages: payload });
      if (data.proposals?.includes('replan') && replan.state !== 'running') setReplan({ state: 'idle', text: '' });
      setMessages(rows => [...rows, { role: 'assistant', text: data.reply, proposals: data.proposals || [] }]);
    } catch (error) {
      setMessages(rows => [...rows, { role: 'assistant', text: errorText(error), error: true }]);
    } finally { setBusy(false); }
  }

  function follow(event) {
    api.get('planning/recalculate/', { params: { event } }).then(({ data }) => {
      if (['DONE', 'FAILED'].includes(data.status)) { setReplan({ state: 'done', text: replanResult(data) }); return; }
      const p = data.progress;
      setReplan({ state: 'running', text: p?.total ? `Replanification en cours (${p.done}/${p.total})…` : 'Replanification en cours…' });
      polling.current = setTimeout(() => follow(event), 2000);
    }).catch(error => setReplan({ state: 'done', text: errorText(error) }));
  }

  async function confirmReplan() {
    if (replan.state === 'running') return;
    setReplan({ state: 'running', text: 'Replanification en cours…' });
    try {
      const { data } = await request.current(api, 'planning/recalculate/', {});
      if (!data?.event) { setReplan({ state: 'done', text: 'Aucune commande ouverte à planifier.' }); return; }
      follow(data.event);
    } catch (error) { setReplan({ state: 'done', text: errorText(error) }); }
  }

  const lastProposal = messages.findLastIndex(row => row.proposals?.includes('replan'));
  return <div className="relative">
    <button onClick={() => setOpen(value => !value)} aria-expanded={open} aria-controls="assistant-panel"
      className="flex items-center gap-2 rounded-xl border border-slate-200/80 px-3 py-2 text-sm text-slate-600 hover:text-slate-900">
      <Sparkles className="h-4 w-4 text-teal-700" />Assistant IA
    </button>
    {open && <section id="assistant-panel" aria-label="Assistant IA"
      className="fixed bottom-4 right-4 z-40 flex h-[min(36rem,80vh)] w-[26rem] max-w-[calc(100vw-2rem)] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white text-left shadow-2xl">
      <header className="flex items-start justify-between gap-3 border-b border-slate-200/80 p-4">
        <div><h2 className="font-semibold text-slate-900">Assistant IA</h2>
          <p className="mt-1 text-xs text-slate-500">Réponses générées par IA à partir des données du laboratoire. Vérifiez avant d’agir.</p></div>
        <button onClick={() => setOpen(false)} aria-label="Fermer l’assistant" className="rounded-lg p-1 text-slate-500 hover:bg-slate-100"><X className="h-4 w-4" /></button>
      </header>
      <div ref={log} role="log" aria-live="polite" aria-label="Conversation avec l’assistant" className="flex-1 space-y-3 overflow-y-auto p-4 text-sm">
        {!messages.length && <div className="space-y-2"><p className="text-slate-500">Exemples de questions :</p>
          {suggestionsFor(role).map(text => <button key={text} onClick={() => ask(text)} className="block w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-left text-slate-700 hover:bg-slate-100">{text}</button>)}</div>}
        {messages.map((row, index) => <div key={index} className={row.role === 'user' ? 'flex justify-end' : ''}>
          <p className={`whitespace-pre-wrap rounded-2xl px-3 py-2 ${row.role === 'user' ? 'max-w-[85%] bg-teal-600/15 text-teal-900' : row.error ? 'bg-red-50 text-red-800' : 'bg-slate-100 text-slate-800'}`}>{row.text}</p>
          {index === lastProposal && role === 'MANAGER' && <div className="mt-2 space-y-2">
            {replan.state !== 'done' && <button onClick={confirmReplan} disabled={replan.state === 'running'} className="rounded-xl bg-teal-600 px-3 py-2 text-sm text-white disabled:opacity-50">{replan.state === 'running' ? 'Replanification…' : 'Confirmer la replanification'}</button>}
            {replan.text && <p role="status" className="text-xs text-teal-800">{replan.text}</p>}
          </div>}
        </div>)}
        {busy && <p role="status" className="text-slate-500">L’assistant réfléchit…</p>}
      </div>
      <form onSubmit={event => { event.preventDefault(); ask(question); }} className="flex items-end gap-2 border-t border-slate-200/80 p-3">
        <textarea ref={input} aria-label="Votre question" rows={2} maxLength={MAX_CHARS} value={question}
          onChange={event => setQuestion(event.target.value)}
          onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); ask(question); } }}
          placeholder="Posez une question (français, darija, anglais)…" className="min-w-0 flex-1 resize-none rounded-xl border border-slate-200 bg-slate-50 p-2 text-sm" />
        <button type="submit" disabled={busy || !question.trim()} className="rounded-xl bg-teal-600 px-3 py-2 text-sm text-white disabled:opacity-50">Envoyer</button>
      </form>
    </section>}
  </div>;
}
