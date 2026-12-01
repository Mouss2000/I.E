import assert from 'node:assert/strict';
import test from 'node:test';
import { calendarLayout } from './calendarLayout.js';

const task = (id, start, end) => ({ id, planned_start: `2026-11-27T${start}:00Z`, planned_end: `2026-11-27T${end}:00Z` });

test('a lone task keeps the full width even when another hour is crowded', () => {
  const crowd = Array.from({ length: 20 }, (_, i) => task(`c${i}`, '16:00', '16:45'));
  const layout = calendarLayout([task('alone', '06:00', '07:00'), ...crowd]);
  assert.deepEqual(layout.get('alone'), { track: 0, columns: 1 });
  assert.equal(layout.get('c0').columns, 20);
  assert.equal(new Set(crowd.map(t => layout.get(t.id).track)).size, 20);
});

test('chained overlaps share one group and free tracks are reused', () => {
  const layout = calendarLayout([task('a', '08:00', '09:00'), task('b', '08:30', '10:00'), task('c', '09:00', '09:30'), task('d', '11:00', '12:00')]);
  assert.deepEqual([layout.get('a'), layout.get('b'), layout.get('c')], [{ track: 0, columns: 2 }, { track: 1, columns: 2 }, { track: 0, columns: 2 }]);
  assert.deepEqual(layout.get('d'), { track: 0, columns: 1 });
});

test('back-to-back tasks do not overlap', () => {
  const layout = calendarLayout([task('a', '08:00', '09:00'), task('b', '09:00', '10:00')]);
  assert.equal(layout.get('a').columns, 1);
  assert.equal(layout.get('b').columns, 1);
});
