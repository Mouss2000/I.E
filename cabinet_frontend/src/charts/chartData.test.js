import test from 'node:test';
import assert from 'node:assert/strict';
import { agingRows, deliverySeries, hoursLabel, loadRows, percent, revenueRows, weekDelta } from './chartData.js';

const day = (date, delivered = 0, onTime = 0, created = 0) => ({ date, orders_delivered: delivered, delivered_on_time: onTime, orders_created: created, reworks: 0 });

test('deliveries stay daily up to 31 days and become weekly buckets beyond', () => {
  const thirty = Array.from({ length: 30 }, (_, i) => day(`2026-11-${String(i + 1).padStart(2, '0')}`, 1, 1));
  assert.equal(deliverySeries(thirty).length, 30);
  const ninety = Array.from({ length: 90 }, (_, i) => day(new Date(Date.UTC(2026, 8, 1 + i)).toISOString().slice(0, 10), 2, 1));
  const weeks = deliverySeries(ninety);
  assert.equal(weeks.length, 13);
  assert.deepEqual([weeks[0].delivered, weeks[0].onTime, weeks[0].onTimeRate, weeks[0].weekly], [14, 7, 50, true]);
  assert.equal(weeks[12].delivered, 12); // last partial week (6 days)
});

test('percentages, week deltas and hour labels', () => {
  assert.equal(percent(1, 3), 33.3); assert.equal(percent(0, 0), null);
  const rows = Array.from({ length: 14 }, (_, i) => day(`2026-11-${String(i + 1).padStart(2, '0')}`, i < 7 ? 1 : 2));
  assert.deepEqual(weekDelta(rows, 'orders_delivered'), { last: 14, previous: 7, change: 7 });
  assert.equal(weekDelta(rows.slice(0, 7), 'orders_delivered'), null);
  assert.equal(hoursLabel(90), '1 h 30'); assert.equal(hoursLabel(120), '2 h');
});

test('team load drops people without capacity and orders by role then load', () => {
  const rows = loadRows([
    { employee: 1, name: 'A', role: 'FAO', planned_minutes: 120, available_minutes: 480 },
    { employee: 2, name: 'B', role: 'FAO', planned_minutes: 360, available_minutes: 480 },
    { employee: 3, name: 'C', role: 'CAO', planned_minutes: 0, available_minutes: 0 },
    { employee: 4, name: 'D', role: 'CAO', planned_minutes: 60, available_minutes: 480 },
  ]);
  assert.deepEqual(rows.map(r => [r.name, r.utilization]), [['D', 13], ['B', 75], ['A', 25]]);
});

test('revenue keeps exact raw strings and aging follows the fixed ordinal order', () => {
  assert.deepEqual(revenueRows([{ month: '2026-10', billed: '1500.00', invoiced: '1500.00', net_invoiced: '1200.50' }]).map(r => [r.month, r.billed, r.net]), [['2026-10', 1500, 1200.5]]);
  const aging = agingRows({ '0_30': '10.00', '31_60': '0.00', '61_90': '5.50', '90_plus': '1.00' });
  assert.deepEqual(aging.map(r => r.key), ['0_30', '31_60', '61_90', '90_plus']);
  assert.equal(aging[2].raw, '5.50');
  assert.deepEqual(aging.map(r => r.color), ['#7fc4b6', '#46a191', '#2d8076', '#1b5a52']);
});
