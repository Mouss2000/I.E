// Side-by-side layout for a calendar column. Tasks only share width with the tasks they
// overlap (directly or through a chain); a task alone at its hour keeps the full width.
export function calendarLayout(tasks) {
  const layout = new Map();
  const sorted = [...tasks].sort((a, b) => Date.parse(a.planned_start) - Date.parse(b.planned_start) || String(a.id).localeCompare(String(b.id)));
  let group = [], tracks = [], groupEnd = -Infinity;
  const close = () => { for (const id of group) layout.get(id).columns = tracks.length; group = []; tracks = []; };
  for (const task of sorted) {
    const start = Date.parse(task.planned_start), end = Date.parse(task.planned_end);
    if (start >= groupEnd) { close(); groupEnd = -Infinity; }
    let track = tracks.findIndex(trackEnd => trackEnd <= start);
    if (track < 0) { track = tracks.length; tracks.push(end); } else tracks[track] = end;
    layout.set(task.id, { track, columns: 1 });
    group.push(task.id);
    groupEnd = Math.max(groupEnd, end);
  }
  close();
  return layout;
}
