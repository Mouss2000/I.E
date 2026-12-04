"""Shared resource phases; equipment stays occupied until a human confirms unloading.

Durations are planning estimates, never device events or clinical approvals.
Database exclusion functions in migration 0025 mirror these booking intervals.
"""
from bisect import bisect_right
from datetime import datetime, timedelta, timezone as utc

from django.core.exceptions import ValidationError
from django.utils import timezone

from .planning_models import ACTIVE_BOOKINGS, EQUIPMENT_PHASES

UNATTENDED_TYPES = {'USINEUSE_CNC', 'FOUR_FRITTAGE', 'IMPRESSION_3D'}
FOREVER = datetime.max.replace(tzinfo=utc.utc)


def attended_intervals(task, start=None, end=None):
    start, end = start or task.planned_start, end or task.planned_end
    if not start or not end:
        return []
    if task.resource_phase == 'MANUAL':
        return [(start, end)]
    if task.resource_phase == 'PLANNED':
        return [(start, start + timedelta(minutes=task.setup_minutes)),
                (end - timedelta(minutes=task.unload_minutes), end)]
    if task.resource_phase in {'SETUP', 'UNLOADING'}:
        return [(task.phase_started_at or start, FOREVER)]
    return []


class BookingIndex(list):
    """The booking tuples (employee, machine, slot, start, end, task) plus per-resource indexes.

    It is still a list of the same tuples, so every existing check reads it unchanged. The
    planner's hot paths ask `busy()` for one technician or one machine slot instead of
    scanning and sorting every booking of the laboratory for each candidate window
    (load test, 4 Dec 2026: that scan made one replan grow ~3.5x when tasks doubled).
    Each resource keeps its intervals sorted by (start, end) with a running maximum of the
    ends, so a binary search skips every interval that ends before the searched instant.
    """

    def __init__(self, rows=()):
        super().__init__()
        self._resources = {}
        self._load = {}
        self.windows = {}
        self.extend(rows)

    def append(self, row):
        super().append(row)
        employee, machine, slot, start, end, pk = row
        if employee is not None:
            self._insert(('E', employee), start, end, pk)
            self._load[employee] = self._load.get(employee, 0) + (end - start).total_seconds() / 60
        if machine is not None:
            self._insert(('M', machine, slot), start, end, pk)

    def extend(self, rows):
        for row in rows:
            self.append(row)

    def __iadd__(self, rows):
        self.extend(rows)
        return self

    def _insert(self, key, start, end, pk):
        keys, pks, running = self._resources.setdefault(key, ([], [], []))
        i = bisect_right(keys, (start, end))
        keys.insert(i, (start, end))
        pks.insert(i, pk)
        running.insert(i, end if i == 0 else max(running[i - 1], end))
        k = i + 1
        while k < len(running) and running[k] < running[k - 1]:
            running[k] = running[k - 1]
            k += 1

    def busy(self, key, after):
        """(start, end, task) of one resource, sorted, skipping intervals that end at or before `after`."""
        keys, pks, running = self._resources.get(key, ((), (), ()))
        for i in range(bisect_right(running, after), len(keys)):
            yield keys[i][0], keys[i][1], pks[i]

    def load(self, employee):
        return self._load.get(employee, 0)


def booking_index(bookings):
    return bookings if isinstance(bookings, BookingIndex) else BookingIndex(bookings)


def phase_bookings(tasks, now):
    result = BookingIndex()
    for task in tasks:
        if not task.planned_start or not task.planned_end:
            continue
        if task.status not in ACTIVE_BOOKINGS and task.resource_phase not in EQUIPMENT_PHASES:
            continue
        intervals = attended_intervals(task)
        if task.resource_phase == 'MANUAL' and task.status in {'IN_PROGRESS', 'PAUSED'}:
            intervals = [(task.planned_start, max(task.planned_end, now + timedelta(
                minutes=max(15, task.estimated_duration_minutes - task.actual_duration_minutes))))]
        for start, end in intervals:
            result.append((task.assigned_employee_id, None, 1, start, end, task.pk))
        if task.machine_id:
            end = FOREVER if task.resource_phase in EQUIPMENT_PHASES else task.planned_end
            if task.resource_phase == 'MANUAL' and intervals:
                end = intervals[0][1]
            result.append((None, task.machine_id, task.machine_slot, task.planned_start, end, task.pk))
    return result


def equipment_slot(employee, task, machine, slot, earliest, settings, bookings):
    """Find attended windows around a continuous unattended machine interval."""
    from .planning import TZ, cached_windows, overlap, qualified
    bookings = booking_index(bookings)
    setup = timedelta(minutes=task.setup_minutes)
    unload = timedelta(minutes=task.unload_minutes)
    cycle = timedelta(minutes=task.estimated_duration_minutes-task.setup_minutes-task.unload_minutes)
    if cycle <= timedelta(0):
        return None
    first_day = earliest.astimezone(TZ).date()
    horizon = timezone.localdate(timezone.now(),TZ) + timedelta(days=settings.horizon_days)
    windows = []
    day = first_day
    while day < horizon:
        windows.extend(cached_windows(employee, day, settings, bookings))
        day += timedelta(days=1)
    # Every searched instant is >= earliest, so intervals ending before it never matter.
    employee_busy = [(a,b) for a,b,pk in bookings.busy(('E', employee.pk), earliest) if pk != task.pk]
    machine_busy = [(a,b) for a,b,pk in bookings.busy(('M', machine.pk, slot), earliest) if pk != task.pk]

    def attended(ready, duration):
        for a,b in windows:
            start = max(a,ready)
            for x,y in employee_busy:
                if start > b-duration:
                    break
                if start+duration <= x:
                    break
                if overlap(start,start+duration,x,y):
                    start = y
            if start <= b-duration:
                return start
        return None

    ready = earliest
    # Each retry advances beyond a conflicting equipment reservation.
    for _ in range(len(machine_busy)+1):
        start = attended(ready,setup)
        if start is None:
            return None
        unload_start = attended(start+setup+cycle,unload)
        if unload_start is None:
            return None
        end = unload_start+unload
        conflicts = [b for a,b in machine_busy if overlap(start,end,a,b)]
        if conflicts:
            ready = max(conflicts)
            if ready == FOREVER:
                return None
            continue
        if qualified(employee,task,end):
            return start,end
        return None
    return None


def validate_attended(task, employee, start, end, settings, bookings, *, duration=None):
    from .planning import TZ, employee_windows, overlap, qualified
    intervals = [(start,end)] if duration is not None else attended_intervals(task,start,end)
    for a,b in intervals:
        if not qualified(employee,task,b):
            raise ValidationError('Employé indisponible ou qualification expirée.')
        if not any(x <= a and b <= y for x,y in employee_windows(employee,a.astimezone(TZ).date(),settings)):
            raise ValidationError('Chargement ou déchargement hors horaire / absence / pause.')
        if any(pk != task.pk and emp == employee.pk and overlap(a,b,x,y)
               for emp,_,_,x,y,pk in bookings):
            raise ValidationError('Conflit de réservation du technicien pendant une phase manuelle.')
