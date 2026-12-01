import { useId } from 'react';
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, LabelList, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { CHART } from './chartData';

const reducedMotion = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
const axisTick = { fill: CHART.axis, fontSize: 12 };

// One tooltip style everywhere: values lead (strong), labels follow, text ink only.
function TooltipBox({ title, lines }) {
  return <div className="chart-tooltip" role="presentation"><p className="chart-tooltip-title">{title}</p>
    {lines.map(([value, label]) => <p key={label}><strong>{value}</strong> {label}</p>)}</div>;
}
function chartTooltip(render) {
  return function ChartTooltipContent({ active, payload }) {
    if (!active || !payload?.length) return null;
    const content = render(payload[0].payload);
    return content ? <TooltipBox {...content} /> : null;
  };
}

export function KpiCard({ label, value, detail, delta, spark, onClick, tone = 'neutral' }) {
  const body = <>
    <p className="kpi-label">{label}</p>
    <p className="kpi-value">{value}</p>
    {delta && <p className={`kpi-delta ${delta.change > 0 ? 'up' : delta.change < 0 ? 'down' : ''} ${tone}`}>
      <span aria-hidden="true">{delta.change > 0 ? '▲' : delta.change < 0 ? '▼' : '■'}</span> {delta.text}</p>}
    {detail && <p className="kpi-detail">{detail}</p>}
    {spark?.length > 1 && <div className="kpi-spark" aria-hidden="true"><ResponsiveContainer width="100%" height={36}>
      <AreaChart data={spark} margin={{ top: 4, right: 0, bottom: 0, left: 0 }}>
        <Area type="monotone" dataKey="value" stroke={CHART.series} strokeWidth={2} fill={CHART.seriesSoft} isAnimationActive={!reducedMotion()} dot={false} />
      </AreaChart></ResponsiveContainer></div>}
  </>;
  return onClick ? <button type="button" className="kpi-card kpi-card-action" onClick={onClick}>{body}</button> : <div className="kpi-card">{body}</div>;
}

export function ChartCard({ title, subtitle, actions, columns, rows, rowAction, empty, children }) {
  const id = useId();
  return <section className="chart-card" aria-labelledby={`${id}-title`}>
    <div className="chart-card-head"><div><h2 id={`${id}-title`} className="chart-card-title">{title}</h2>{subtitle && <p className="chart-card-subtitle">{subtitle}</p>}</div>{actions}</div>
    {empty ? <p className="chart-empty">{empty}</p> : <div className="chart-body">{children}</div>}
    {!empty && rows?.length > 0 && <details className="chart-data"><summary>Voir les données</summary><div className="overflow-x-auto"><table className="chart-table">
      <caption className="sr-only">{title}</caption>
      <thead><tr>{columns.map(([, label]) => <th key={label} scope="col">{label}</th>)}{rowAction && <th scope="col"><span className="sr-only">Action</span></th>}</tr></thead>
      <tbody>{rows.map((row, index) => <tr key={row.key ?? row.id ?? index}>{columns.map(([key, label]) => <td key={label}>{typeof key === 'function' ? key(row) : row[key]}</td>)}
        {rowAction && <td><button type="button" className="chart-row-action" onClick={() => rowAction.onClick(row)}>{rowAction.label(row)}</button></td>}</tr>)}</tbody>
    </table></div></details>}
  </section>;
}

export function PeriodSelect({ value, onChange, options = [[7, '7 jours'], [30, '30 jours'], [90, '90 jours']] }) {
  return <div className="chart-period" role="group" aria-label="Période">{options.map(([key, label]) =>
    <button key={key} type="button" aria-pressed={value === key} className={value === key ? 'active' : ''} onClick={() => onChange(key)}>{label}</button>)}</div>;
}

export function VerticalBars({ data, dataKey, labelKey = 'label', tooltip, onSelect, height = 260, ariaLabel, valueFormatter }) {
  return <div role="img" aria-label={ariaLabel}><ResponsiveContainer width="100%" height={height}>
    <BarChart data={data} margin={{ top: 8, right: 8, bottom: 4, left: 0 }} accessibilityLayer>
      <CartesianGrid vertical={false} stroke={CHART.grid} />
      <XAxis dataKey={labelKey} tick={axisTick} tickLine={false} axisLine={{ stroke: CHART.grid }} interval={data.length > 7 ? 0 : 'preserveStartEnd'} minTickGap={6} angle={data.length > 7 ? -30 : 0} textAnchor={data.length > 7 ? 'end' : 'middle'} height={data.length > 7 ? 64 : 30} />
      <YAxis tick={axisTick} tickLine={false} axisLine={false} allowDecimals={false} width={valueFormatter ? 72 : 36} tickFormatter={valueFormatter} />
      <Tooltip cursor={{ fill: CHART.track }} content={chartTooltip(tooltip)} />
      <Bar dataKey={dataKey} fill={CHART.series} radius={[4, 4, 0, 0]} maxBarSize={36} isAnimationActive={!reducedMotion()}
        cursor={onSelect ? 'pointer' : undefined} onClick={onSelect ? entry => onSelect(entry?.payload ?? entry) : undefined} />
    </BarChart></ResponsiveContainer></div>;
}

export function TrendArea({ data, dataKey, tooltip, height = 260, ariaLabel }) {
  const gradient = useId().replaceAll(':', '');
  return <div role="img" aria-label={ariaLabel}><ResponsiveContainer width="100%" height={height}>
    <AreaChart data={data} margin={{ top: 8, right: 12, bottom: 4, left: 0 }} accessibilityLayer>
      <defs><linearGradient id={gradient} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={CHART.series} stopOpacity={0.28} /><stop offset="100%" stopColor={CHART.series} stopOpacity={0.02} /></linearGradient></defs>
      <CartesianGrid vertical={false} stroke={CHART.grid} />
      <XAxis dataKey="label" tick={axisTick} tickLine={false} axisLine={{ stroke: CHART.grid }} minTickGap={24} />
      <YAxis tick={axisTick} tickLine={false} axisLine={false} allowDecimals={false} width={36} />
      <Tooltip cursor={{ stroke: CHART.axis, strokeWidth: 1 }} content={chartTooltip(tooltip)} />
      <Area type="monotone" dataKey={dataKey} stroke={CHART.series} strokeWidth={2} fill={`url(#${gradient})`} activeDot={{ r: 5, stroke: '#fff', strokeWidth: 2 }} isAnimationActive={!reducedMotion()} />
    </AreaChart></ResponsiveContainer></div>;
}

export function HorizontalBars({ data, dataKey, labelKey = 'name', tooltip, onSelect, ariaLabel, domainMax = 100, unit = ' %', labelWidth = 130 }) {
  const height = Math.max(160, data.length * 34 + 40);
  return <div role="img" aria-label={ariaLabel}><ResponsiveContainer width="100%" height={height}>
    <BarChart data={data} layout="vertical" margin={{ top: 4, right: 44, bottom: 4, left: 8 }} accessibilityLayer>
      <CartesianGrid horizontal={false} stroke={CHART.grid} />
      <XAxis type="number" domain={[0, Math.max(domainMax, ...data.map(row => row[dataKey]))]} tick={axisTick} tickLine={false} axisLine={false} unit={unit} />
      <YAxis type="category" dataKey={labelKey} tick={axisTick} tickLine={false} axisLine={false} width={labelWidth} />
      <Tooltip cursor={{ fill: CHART.track }} content={chartTooltip(tooltip)} />
      <Bar dataKey={dataKey} fill={CHART.series} radius={[0, 4, 4, 0]} maxBarSize={18} minPointSize={3} background={{ fill: CHART.track, radius: 4 }} isAnimationActive={!reducedMotion()}
        cursor={onSelect ? 'pointer' : undefined} onClick={onSelect ? entry => onSelect(entry?.payload ?? entry) : undefined}>
        {/* Direct value labels (≤ ~12 bars): readable even at 0, where no bar is drawn. */}
        <LabelList dataKey={dataKey} position="right" fill={CHART.text} fontSize={12} formatter={value => `${value}${unit}`} />
      </Bar>
    </BarChart></ResponsiveContainer></div>;
}

export function Donut({ data, tooltip, onSelect, ariaLabel, center }) {
  const shown = data.filter(row => row.amount > 0);
  return <div className="donut-wrap"><div role="img" aria-label={ariaLabel} className="donut-chart"><ResponsiveContainer width="100%" height={220}>
    <PieChart accessibilityLayer>
      <Tooltip content={chartTooltip(tooltip)} />
      <Pie data={shown} dataKey="amount" nameKey="label" innerRadius="62%" outerRadius="92%" paddingAngle={shown.length > 1 ? 2 : 0} stroke="#fff" strokeWidth={2}
        isAnimationActive={!reducedMotion()} cursor={onSelect ? 'pointer' : undefined} onClick={onSelect ? entry => onSelect(entry?.payload ?? entry) : undefined}>
        {shown.map(row => <Cell key={row.key} fill={row.color} />)}
      </Pie>
    </PieChart></ResponsiveContainer>{center && <div className="donut-center">{center}</div>}</div>
    <ul className="donut-legend">{data.map(row => <li key={row.key}><span className="legend-swatch" style={{ background: row.color }} aria-hidden="true" />{onSelect ? <button type="button" onClick={() => onSelect(row)}>{row.label}</button> : <span>{row.label}</span>}<strong>{row.display}</strong></li>)}</ul>
  </div>;
}
