import { useEffect, useRef, useState } from 'react';
import api from './api/client';
import { errorText, money } from './api/contracts';
import { Button, Feedback, Paged, Panel } from './IntegrationUI';
import CaseWorkspace from './CaseWorkspace';
import { labDateTime } from './planningTime';
import { ChartCard, Donut, HorizontalBars, KpiCard, PeriodSelect, TrendArea, VerticalBars } from './charts/ChartKit';
import { agingRows, deliverySeries, hoursLabel, loadRows, longMonthLabel, percent, revenueRows, stageRows, sumDaily, weekDelta } from './charts/chartData';

const compactMad = value => value >= 1000 ? `${(value / 1000).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} k` : value.toLocaleString('fr-FR');
const deltaText = (delta, unit) => delta ? `${delta.change > 0 ? '+' : ''}${delta.change} ${unit} sur 7 jours vs 7 précédents` : null;

export default function Dashboard({ refreshOrders, onNavigate }) {
  const [data, setData] = useState(null); const [series, setSeries] = useState(null); const [days, setDays] = useState(30);
  const [error, setError] = useState(''); const [notice, setNotice] = useState('');
  const [loading, setLoading] = useState(true); const [selected, setSelected] = useState(null); const [opening, setOpening] = useState(false);
  const opener = useRef(null); const sequence = useRef(0); const mounted = useRef(true);
  async function fetchAll(period, signal) {
    const [summary, timeSeries] = await Promise.all([api.get('dashboard/summary/', { signal }), api.get('dashboard/series/', { params: { days: period }, signal })]);
    return [summary.data, timeSeries.data];
  }
  async function load(period = days) {
    const current = ++sequence.current;
    try { const [summary, timeSeries] = await fetchAll(period); if (current === sequence.current) { setData(summary); setSeries(timeSeries); setError(''); return true; } }
    catch (cause) { if (current === sequence.current) setError(errorText(cause)); }
    finally { if (current === sequence.current) setLoading(false); }
    return false;
  }
  useEffect(() => {
    mounted.current = true;
    const current = ++sequence.current; const controller = new AbortController();
    fetchAll(days, controller.signal)
      .then(([summary, timeSeries]) => { if (current === sequence.current) { setData(summary); setSeries(timeSeries); setError(''); } })
      .catch(cause => { if (current === sequence.current && !controller.signal.aborted) setError(errorText(cause)); })
      .finally(() => { if (current === sequence.current) setLoading(false); });
    return () => { mounted.current = false; sequence.current += 1; controller.abort(); };
  }, [days]);
  async function open(row, button) {
    opener.current = button; setOpening(true); setError('');
    try { const response = await api.get(`prescriptions/${row.id}/`); if (mounted.current) setSelected(response.data); }
    catch (cause) { if (mounted.current) setError(errorText(cause)); }
    finally { if (mounted.current) setOpening(false); }
  }
  async function refresh() {
    setLoading(true);
    await Promise.all([load(), refreshOrders()]);
    if (selected) { const response = await api.get(`prescriptions/${selected.id}/`); if (mounted.current) setSelected(response.data); }
  }
  const go = (section, focus) => onNavigate?.(section, focus);
  const operations = data?.operations; const finance = data?.finance;
  const daily = series?.daily || [];
  const deliveries = deliverySeries(daily);
  const delivered = sumDaily(daily, 'orders_delivered'); const onTime = sumDaily(daily, 'delivered_on_time');
  const stages = stageRows(series?.stages || operations?.stages || []);
  const load7 = loadRows(series?.team_load || []);
  const revenue = revenueRows(series?.monthly_revenue || []);
  const aging = agingRows(series?.aging).map(row => ({ ...row, display: money(row.raw) }));
  const agingTotal = aging.reduce((total, row) => total + row.amount, 0);
  const periodLabel = `${days} derniers jours`;
  return <section aria-label="Indicateurs du laboratoire" className="space-y-5">
    <div className="flex flex-wrap items-center justify-between gap-3"><p className="text-sm text-slate-600">Production et finances du laboratoire · cliquez un graphique pour ouvrir le détail.</p>
      <div className="flex flex-wrap items-center gap-3"><PeriodSelect value={days} onChange={value => { setLoading(true); setDays(value); }} /><Button disabled={loading} onClick={async () => { setLoading(true); setNotice(''); if (await load()) setNotice('Tableau de bord actualisé.'); }}>Actualiser le tableau de bord</Button></div></div>
    <Feedback error={error} notice={notice} />{loading && <p role="status">Actualisation des indicateurs…</p>}
    {data && <><p className="text-xs text-slate-500">Situation au {labDateTime(data.as_of)} · Africa/Casablanca · période : {periodLabel}</p>
      <div className="kpi-grid">
        {operations && <>
          <KpiCard label="Dossiers actifs" value={operations.active_cases} detail="Ouvrir les commandes" onClick={() => go('orders')} />
          <KpiCard label={`Livraisons · ${periodLabel}`} value={delivered} spark={deliveries.map(row => ({ value: row.delivered }))}
            delta={weekDelta(daily, 'orders_delivered') && { change: weekDelta(daily, 'orders_delivered').change, text: deltaText(weekDelta(daily, 'orders_delivered'), 'livraison(s)') }} tone="good" />
          <KpiCard label="Livrées à temps" value={percent(onTime, delivered) == null ? '—' : `${percent(onTime, delivered).toLocaleString('fr-FR')} %`} detail={`${onTime} sur ${delivered} livraison(s)`} />
          <KpiCard label="En retard ou à risque" value={operations.late.length + operations.at_risk.length} detail={`${operations.late.length} en retard · ${operations.at_risk.length} à risque`} onClick={() => go('planning')} />
          <KpiCard label="Reprises sur 30 jours" value={operations.rework_30_days.rate_percent == null ? '—' : `${operations.rework_30_days.rate_percent.toLocaleString('fr-FR')} %`} detail={`${operations.rework_30_days.reworks} reprise(s) / ${operations.rework_30_days.delivered} livré(s)`} />
        </>}
        {finance && <>
          <KpiCard label="Facturé ce mois (émission)" value={money(finance.billed_this_month)} detail={`Factures émises en ${longMonthLabel(finance.month.slice(0, 7))}`} onClick={() => go('billing')} />
          <KpiCard label="Créances à encaisser" value={money(finance.total_receivables)} detail={`dont plus de 60 jours : ${money(finance.over_60_days)}`} onClick={() => go('billing', { panel: 'aging' })} />
        </>}
      </div>
      <div className="chart-grid">
        {operations && <ChartCard title="Dossiers par étape" subtitle="Dossiers actifs · cliquez une barre pour voir les dossiers de l’étape"
          columns={[['label', 'Étape'], ['count', 'Dossiers']]} rows={stages} rowAction={{ label: row => `Voir les dossiers « ${row.label} »`, onClick: row => go('orders', { stage: row.key, stageLabel: row.label }) }}
          empty={!stages.some(row => row.count) && 'Aucun dossier actif.'}>
          <HorizontalBars data={stages} dataKey="count" labelKey="label" unit="" labelWidth={170} domainMax={1} ariaLabel="Dossiers actifs par étape" onSelect={row => go('orders', { stage: row.key, stageLabel: row.label })}
            tooltip={row => ({ title: row.label, lines: [[row.count, row.count > 1 ? 'dossiers' : 'dossier']] })} />
        </ChartCard>}
        {operations && <ChartCard title="Livraisons et ponctualité" subtitle={`${deliveries[0]?.weekly ? 'Par semaine' : 'Par jour'} · ${periodLabel}`}
          columns={[['label', deliveries[0]?.weekly ? 'Semaine du' : 'Jour'], ['delivered', 'Livrées'], ['onTime', 'À temps'], [row => row.onTimeRate == null ? '—' : `${row.onTimeRate} %`, 'Ponctualité'], ['created', 'Nouvelles commandes']]}
          rows={deliveries} empty={!delivered && !sumDaily(daily, 'orders_created') && 'Aucune livraison sur la période.'}>
          <TrendArea data={deliveries} dataKey="delivered" ariaLabel={`Livraisons ${deliveries[0]?.weekly ? 'par semaine' : 'par jour'}`}
            tooltip={row => ({ title: deliveries[0]?.weekly ? `Semaine du ${row.label}` : row.label, lines: [[row.delivered, 'livrée(s)'], [row.onTimeRate == null ? '—' : `${row.onTimeRate} %`, 'à temps'], [row.created, 'nouvelle(s) commande(s)']] })} />
        </ChartCard>}
        {operations && <ChartCard title="Charge de l’équipe" subtitle={`Temps planifié / disponible · ${series?.load_days || 7} prochains jours · cliquez une personne pour son planning`}
          columns={[['name', 'Personne'], ['role', 'Poste'], [row => hoursLabel(row.planned), 'Planifié'], [row => hoursLabel(row.available), 'Disponible'], [row => `${row.utilization} %`, 'Charge']]}
          rows={load7} rowAction={{ label: row => `Planning de ${row.name}`, onClick: row => go('planning', { employee: row.id }) }} empty={!load7.length && 'Aucun horaire d’équipe sur la période.'}>
          <HorizontalBars data={load7} dataKey="utilization" ariaLabel="Charge de l’équipe en pourcentage de sa disponibilité" onSelect={row => go('planning', { employee: row.id })}
            tooltip={row => ({ title: `${row.name} · ${row.role}`, lines: [[`${row.utilization} %`, 'de charge'], [hoursLabel(row.planned), 'planifiées'], [hoursLabel(row.available), 'disponibles']] })} />
        </ChartCard>}
        <ChartCard title="Chiffre d’affaires par mois" subtitle="Montant des livraisons du mois (lignes exclues non comptées) · cliquez un mois pour la facturation"
          columns={[['label', 'Mois'], [row => money(row.raw.billed), 'Livré'], [row => money(row.raw.invoiced), 'Facturé'], [row => money(row.raw.net_invoiced), 'Net après avoirs']]}
          rows={revenue} rowAction={{ label: row => `Facturation ${row.label}`, onClick: row => go('billing', { month: row.month }) }} empty={!revenue.some(row => row.billed) && 'Aucune livraison facturable sur six mois.'}>
          <VerticalBars data={revenue} dataKey="billed" ariaLabel="Chiffre d’affaires livré par mois" valueFormatter={compactMad} onSelect={row => go('billing', { month: row.month })}
            tooltip={row => ({ title: longMonthLabel(row.month), lines: [[money(row.raw.billed), 'livré'], [money(row.raw.invoiced), 'facturé'], [money(row.raw.net_invoiced), 'net après avoirs']] })} />
        </ChartCard>
        <ChartCard title="Impayés par ancienneté" subtitle="Montants échus, depuis l’échéance · cliquez un segment pour les impayés"
          columns={[['label', 'Ancienneté'], ['display', 'Montant']]} rows={aging} empty={!agingTotal && 'Aucun impayé échu.'}>
          <Donut data={aging} ariaLabel="Répartition des impayés par ancienneté" onSelect={() => go('billing', { panel: 'aging' })}
            center={<span>Total échu<strong>{money(agingTotal.toFixed(2))}</strong></span>}
            tooltip={row => ({ title: row.label, lines: [[money(row.raw), 'à encaisser']] })} />
        </ChartCard>
      </div>
      {operations && [['En retard', operations.late], ['À risque', operations.at_risk]].map(([title, rows]) => <Panel key={title} title={title}><Paged rows={rows}>{items => <ul className="space-y-3">{items.map(row => <li key={row.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 p-3"><div className="min-w-0"><p className="break-words font-medium">{row.patient_ref}</p><p className="text-xs text-slate-600">{row.stage_label} · Échéance : {labDateTime(row.deadline_at)}</p></div><Button disabled={opening} onClick={event => void open(row, event.currentTarget)}>Ouvrir le dossier {row.patient_ref}</Button></li>)}{!items.length && <li>Aucun dossier.</li>}</ul>}</Paged></Panel>)}
      {finance && <p className="text-xs text-slate-500">Facturation : {finance.analytics.last_refreshed_at ? `catalogue actualisé le ${labDateTime(finance.analytics.last_refreshed_at)}` : 'catalogue en attente d’actualisation'}. Créances, contestations ({finance.open_disputes}) et trop-perçus ({money(finance.overpaid_amount)}) calculés en direct.{finance.analytics.stale ? ' Le catalogue de facturation est ancien : les montants facturés peuvent ne pas refléter les dernières opérations.' : ''}</p>}
    </>}
    {selected && <CaseWorkspace key={selected.id} order={selected} refresh={refresh} returnFocus={opener} onClose={() => setSelected(null)} />}
  </section>;
}
