// Vehicles and trains as files (docs/files.md): export to JSON or Turtle, import either.
import { lastMeta } from '../api/client';
import { savedTrains, savedVehicles } from '../state/storage';
import { keep, MAX_FILE_BYTES, parseFile, toJson, toTurtle, type ParamPath } from '../state/transfer';
import { h } from './dom';
import { list, t } from '../i18n';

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

export function filesBox(onImported: () => void): HTMLElement {
  const box = h('section', { class: 'files', 'aria-labelledby': 'files-title' });
  const said = h('p', { class: 'small', role: 'status' });
  const err = h('p', { class: 'err', role: 'alert' });
  const tell = (text: string, error = false) => { said.textContent = error ? '' : text; err.textContent = error ? text : ''; };

  const json = h('button', { type: 'button', class: 'btn small' }, t('files.json'));
  json.addEventListener('click', () => {
    const vs = savedVehicles();
    const ts = savedTrains();
    if (!vs.length && !ts.length) return tell(t('files.nothing'), true);
    download(`rinf-routing-trains-${today()}.json`, // i18n-ok: a file name
       'application/json', toJson(vs, ts));
    tell(t('files.exported', { trains: t('files.trains', { n: ts.length }), vehicles: t('files.vehicles', { n: vs.length }) }));
  });

  const ttl = h('button', { type: 'button', class: 'btn small' }, t('files.ttl'));
  ttl.addEventListener('click', () => {
    const vs = savedVehicles();
    const ps = params();
    if (!vs.length) return tell(t('files.noVehicles'), true);
    if (!ps.length) return tell(t('files.noParams'), true);
    const { text, skipped } = toTurtle(vs, ps);
    download(`rinf-routing-vehicles-${today()}.ttl`, // i18n-ok: a file name
       'text/turtle', text);
    tell(`${t('files.exportedTtl', { vehicles: t('files.vehicles', { n: vs.length }) })}${skipped.length ? ` ${t('files.leftOut', { keys: skipped.join(', ') })}` : ''}`);
  });

  const input = h('input', { type: 'file', id: 'import-file', class: 'fld', accept: '.json,.ttl,application/json,text/turtle', 'aria-describedby': 'import-help' }) as HTMLInputElement;
  input.addEventListener('change', async () => {
    const f = input.files?.[0];
    input.value = '';
    if (!f) return;
    if (f.size > MAX_FILE_BYTES) return tell(t('files.tooBig', { name: f.name }), true);
    try {
      const imp = parseFile(await f.text(), params());
      const r = keep(imp);
      if (!r.ok) return tell(t('files.refused'), true);
      const parts = [r.trains ? t('files.trains', { n: r.trains }) : '', r.vehicles ? t('files.vehicles', { n: r.vehicles }) : ''].filter(Boolean);
      tell(`${parts.length ? t('files.imported', { what: list(parts), name: f.name }) : t('files.nothingNew', { name: f.name })}${r.same ? ` ${t('files.same', { n: r.same })}` : ''}${imp.skipped.length ? ` ${t('files.notImported', { list: imp.skipped.join('; ') })}` : ''}`);
      onImported();
    } catch (e) {
      const why = e instanceof SyntaxError ? t('files.notJson') : e instanceof Error ? e.message : t('files.unreadable');
      tell(t('files.failed', { name: f.name, why }), true);
    }
  });

  box.append(
    h('h3', { id: 'files-title', class: 'lbl' }, t('files.title')),
    h('p', { class: 'muted small' }, t('files.intro')),
    h('div', { class: 'row' }, json, ttl),
    h('label', { class: 'lbl', for: 'import-file' }, t('files.import')),
    input,
    h('div', { id: 'import-help', class: 'help' }, t('files.importHelp')),
    said, err,
  );
  return box;
}
