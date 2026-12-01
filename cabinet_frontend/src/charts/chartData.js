// Pure data shaping for the dashboard/billing/planning charts (unit-tested, no React).
export const CHART = {
  series: '#2d8076',            // brand teal, single-series marks (validated, ~4.9:1 on white)
  seriesSoft: '#2d807633',      // area fill
  ordinal: ['#7fc4b6', '#46a191', '#2d8076', '#1b5a52'], // validated ordinal ramp (light→dark)
  track: '#e6eeeb', grid: '#e8eeec', axis: '#5b6b66', text: '#1f2d2a', muted: '#6b7a76',
};

const dayFormat = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short', timeZone: 'UTC' });
const monthFormat = new Intl.DateTimeFormat('fr-FR', { month: 'short', year: '2-digit', timeZone: 'UTC' });
const longMonthFormat = new Intl.DateTimeFormat('fr-FR', { month: 'long', year: 'numeric', timeZone: 'UTC' });
export const dayLabel = iso => dayFormat.format(new Date(`${iso}T12:00:00Z`));
export const monthLabel = ym => monthFormat.format(new Date(`${ym}-15T12:00:00Z`));
export const longMonthLabel = ym => longMonthFormat.format(new Date(`${ym}-15T12:00:00Z`));
export const percent = (part, whole) => whole ? Math.round(part * 1000 / whole) / 10 : null;
export const toNumber = value => Number(value) || 0;

// Daily rows for ≤30 days; ISO-week buckets (labelled by their first day) for longer periods.
export function deliverySeries(daily = []) {
  const weekly = daily.length > 31;
  const buckets = [];
  for (const [index, row] of daily.entries()) {
    if (!weekly || index % 7 === 0) buckets.push({ date: row.date, label: dayLabel(row.date), delivered: 0, onTime: 0, created: 0, reworks: 0 });
    const bucket = buckets[buckets.length - 1];
    bucket.delivered += row.orders_delivered; bucket.onTime += row.delivered_on_time;
    bucket.created += row.orders_created; bucket.reworks += row.reworks;
  }
  return buckets.map(bucket => ({ ...bucket, onTimeRate: percent(bucket.onTime, bucket.delivered), weekly }));
}

export function sumDaily(daily = [], key) { return daily.reduce((total, row) => total + (row[key] || 0), 0); }

// Last 7 days vs the 7 before (needs ≥14 days); null when not comparable.
export function weekDelta(daily = [], key) {
  if (daily.length < 14) return null;
  const last = sumDaily(daily.slice(-7), key); const previous = sumDaily(daily.slice(-14, -7), key);
  return { last, previous, change: last - previous };
}

export function stageRows(stages = []) {
  return stages.map(stage => ({ key: stage.key, label: stage.label, count: stage.count }));
}

export function loadRows(teamLoad = []) {
  const roles = { RECEPTION: 'Réception', CAO: 'CAO', FAO: 'FAO', QUALITE: 'Qualité' };
  return teamLoad.filter(row => row.available_minutes > 0)
    .map(row => ({ id: row.employee, name: row.name, role: roles[row.role] || row.role,
      planned: Math.round(row.planned_minutes), available: Math.round(row.available_minutes),
      utilization: Math.round(row.planned_minutes * 100 / row.available_minutes) }))
    .sort((a, b) => a.role.localeCompare(b.role) || b.utilization - a.utilization || a.name.localeCompare(b.name));
}

export function revenueRows(monthly = []) {
  return monthly.map(row => ({ month: row.month, label: monthLabel(row.month), billed: toNumber(row.billed),
    invoiced: toNumber(row.invoiced), net: toNumber(row.net_invoiced), raw: row }));
}

export const AGING_BUCKETS = [['0_30', '0–30 jours'], ['31_60', '31–60 jours'], ['61_90', '61–90 jours'], ['90_plus', 'Plus de 90 jours']];
export function agingRows(aging = {}) {
  return AGING_BUCKETS.map(([key, label], index) => ({ key, label, amount: toNumber(aging[key]), raw: aging[key] || '0.00', color: CHART.ordinal[index] }));
}

export function hoursLabel(minutes) {
  const hours = Math.floor(minutes / 60); const rest = minutes % 60;
  return rest ? `${hours} h ${String(rest).padStart(2, '0')}` : `${hours} h`;
}
