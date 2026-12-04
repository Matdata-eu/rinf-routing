// Vehicles and trains as files (docs/files.md): export to JSON or Turtle, import either.
import { lastMeta } from '../api/client';
import { savedTrains, savedVehicles } from '../state/storage';
import { keep, MAX_FILE_BYTES, parseFile, toJson, toTurtle, type ParamPath } from '../state/transfer';
import { h } from './dom';

/** The ERA vehicle property of each value, from /api/meta (RuleInfo.vehicle, #90). */
const params = (): ParamPath[] => (lastMeta()?.rules ?? []).flatMap((r) => (r as { vehicle?: ParamPath[] }).vehicle ?? []);

function download(name: string, type: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = h('a', { href: url, download: name, hidden: true });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const today = () => new Date().toISOString().slice(0, 10);
const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`;

export function filesBox(onImported: () => void): HTMLElement {
  const box = h('section', { class: 'files', 'aria-labelledby': 'files-title' });
  const said = h('p', { class: 'small', role: 'status' });
  const err = h('p', { class: 'err', role: 'alert' });
  const tell = (text: string, error = false) => { said.textContent = error ? '' : text; err.textContent = error ? text : ''; };

  const json = h('button', { type: 'button', class: 'btn small' }, 'Export as JSON');
  json.addEventListener('click', () => {
    const vs = savedVehicles();
    const ts = savedTrains();
    if (!vs.length && !ts.length) return tell('There is nothing to export yet: save a train or add a vehicle first.', true);
    download(`rinf-routing-trains-${today()}.json`, 'application/json', toJson(vs, ts));
    tell(`Exported ${plural(ts.length, 'train')} and ${plural(vs.length, 'vehicle')}.`);
  });

  const ttl = h('button', { type: 'button', class: 'btn small' }, 'Export vehicles as Turtle');
  ttl.addEventListener('click', () => {
    const vs = savedVehicles();
    const ps = params();
    if (!vs.length) return tell('There are no vehicles to export yet.', true);
    if (!ps.length) return tell('Turtle needs the ERA property of each value, which the planner does not list yet. Export as JSON instead.', true);
    const { text, skipped } = toTurtle(vs, ps);
    download(`rinf-routing-vehicles-${today()}.ttl`, 'text/turtle', text);
    tell(`Exported ${plural(vs.length, 'vehicle')} as era:VehicleType.${skipped.length ? ` Left out, no ERA property known: ${skipped.join(', ')}.` : ''}`);
  });

  const input = h('input', { type: 'file', id: 'import-file', class: 'fld', accept: '.json,.ttl,application/json,text/turtle', 'aria-describedby': 'import-help' }) as HTMLInputElement;
  input.addEventListener('change', async () => {
    const f = input.files?.[0];
    input.value = '';
    if (!f) return;
    if (f.size > MAX_FILE_BYTES) return tell(`“${f.name}” is larger than 5 MB; that is not a file of vehicles or trains.`, true);
    try {
      const imp = parseFile(await f.text(), params());
      const r = keep(imp);
      if (!r.ok) return tell('This browser refused to store them (storage full or blocked).', true);
      const parts = [r.trains ? plural(r.trains, 'train') : '', r.vehicles ? plural(r.vehicles, 'vehicle') : ''].filter(Boolean);
      tell(`${parts.length ? `Imported ${parts.join(' and ')} from “${f.name}”.` : `Nothing new in “${f.name}”.`}${r.same ? ` ${r.same === 1 ? '1 entry you already had was' : `${r.same} entries you already had were`} left as is.` : ''}${imp.skipped.length ? ` Not imported: ${imp.skipped.join('; ')}.` : ''}`);
      onImported();
    } catch (e) {
      const why = e instanceof SyntaxError ? 'it is not valid JSON' : e instanceof Error ? e.message : 'it could not be read';
      tell(`“${f.name}” could not be imported: ${why}.`, true);
    }
  });

  box.append(
    h('h3', { id: 'files-title', class: 'lbl' }, 'Files'),
    h('p', { class: 'muted small' }, 'Move your trains and vehicles to another browser, or share them with a colleague. A link shares a journey with its train, not your other trains and vehicles.'),
    h('div', { class: 'row' }, json, ttl),
    h('label', { class: 'lbl', for: 'import-file' }, 'Import a file'),
    input,
    h('div', { id: 'import-help', class: 'help' }, 'JSON from RINF Routing (trains and vehicles) or RINF Atlas (vehicles), or Turtle with era:VehicleType.'),
    said, err,
  );
  return box;
}
