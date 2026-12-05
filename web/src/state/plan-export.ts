// Plan exports (#144): the segments and findings as CSV for a spreadsheet, and the route as GeoJSON
// for a GIS, one feature per segment with its level. Built from the plan and the request only: no
// driver data is read here. The print view is in ui/print-sheet.ts.
// Both files are data for other tools: column names, property names and values are stable codes
// in English, whatever the language of the screens (#278, docs/exports.md).
import type { Finding, JourneyRequest, Plan, RuleInfo } from '../api/types';
import { lines, sliceLine } from '../map/routes';
import { findingLevel } from '../ui/plan-text';

export const CSV_COLUMNS = [
  'segment', 'from_place', 'to_place', 'from_km', 'to_km', 'country', 'infrastructure_manager', 'network', 'segment_level',
  'rule_key', 'rule', 'result', 'finding_level', 'category', 'derogable', 'infrastructure_value', 'train_value', 'set_by', 'message', 'elements',
] as const;

/** One CSV cell. Text that a spreadsheet would read as a formula (=, +, -, @, tab, CR) gets a leading
 *  apostrophe, so a value from RINF cannot run in the planner's spreadsheet (OWASP CSV injection). */
export function csvCell(v: string | number | boolean | null | undefined): string {
  if (v === null || v === undefined) return '';
  if (typeof v === 'number') return Number.isFinite(v) ? String(Math.round(v * 1000) / 1000) : '';
  let s = String(v);
  if (/^[=+\-@\t\r]/.test(s) && !/^-?\d+(\.\d+)?$/.test(s)) s = `'${s}`;
  return /[",\r\n]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s;
}

type Rules = Pick<RuleInfo, 'key' | 'iri' | 'label'>[];
const ruleName = (f: Finding, rules: Rules) => rules.find((r) => r.key === f.key || r.iri === f.rule)?.label ?? f.key;

/** Segments and findings, one row per finding. A segment without findings gets one row with result
 *  "pass", so the file covers the whole route. UTF-8 with a byte order mark (Excel), CRLF lines. */
export function planCsv(plan: Plan, req: JourneyRequest, rules: Rules = []): string {
  const rows: string[][] = [[...CSV_COLUMNS]];
  for (const leg of plan.legs) {
    const train = req.trains.find((x) => x.id === leg.train) ?? req.trains[0];
    const vehicle = (id: string) => train?.vehicles.find((v) => v.id === id)?.label ?? id;
    for (const s of leg.segments) {
      const seg = [s.index + 1, s.from_place, s.to_place, s.from_km, s.to_km, s.country, s.infrastructure_manager, s.network_level, s.level].map(csvCell);
      const fs = s.findings ?? [];
      if (!fs.length) rows.push([...seg, ...['', '', 'pass', 'A', '', '', '', '', '', '', (s.elements ?? []).join(' ')].map(csvCell)]);
      for (const f of fs) {
        rows.push([...seg, ...[f.key, ruleName(f, rules), f.result, findingLevel(f), f.category, f.derogable ? 'yes' : 'no', f.infra_value, f.train_value,
          f.set_by?.length ? f.set_by.map(vehicle).join('; ') : 'whole train', f.message, // i18n-ok: a stable value in the file
          (f.elements?.length ? f.elements : s.elements ?? []).join(' ')].map(csvCell)]);
      }
    }
  }
  return `﻿${rows.map((r) => r.join(',')).join('\r\n')}\r\n`;
}

/** The route as a GeoJSON FeatureCollection (RFC 7946, WGS 84 lon/lat): one LineString per segment
 *  with its level, places, kilometres and the keys of its findings. */
export function planGeoJson(plan: Plan, req: JourneyRequest, title: string): GeoJSON.FeatureCollection<GeoJSON.LineString> & { name: string } {
  const features: GeoJSON.Feature<GeoJSON.LineString>[] = [];
  for (const leg of plan.legs) {
    const train = req.trains.find((x) => x.id === leg.train) ?? req.trains[0];
    const coords = lines(leg.geometry);
    const start = leg.segments[0]?.from_km ?? 0;
    if (coords.length < 2 || !leg.length_km) continue;
    for (const s of leg.segments) {
      const coordinates = sliceLine(coords, (s.from_km - start) / leg.length_km, (s.to_km - start) / leg.length_km).map(([x, y]) => [Math.round(x * 1e6) / 1e6, Math.round(y * 1e6) / 1e6]);
      if (coordinates.length < 2) continue;
      const fs = s.findings ?? [];
      features.push({
        type: 'Feature',
        geometry: { type: 'LineString', coordinates },
        properties: {
          plan: plan.rank, segment: s.index + 1, name: s.from_place && s.to_place ? `${s.from_place} – ${s.to_place}` : `segment ${s.index + 1}`, level: s.level, // i18n-ok: a stable value in the file
          from_place: s.from_place ?? null, to_place: s.to_place ?? null, from_km: s.from_km, to_km: s.to_km,
          country: s.country ?? null, infrastructure_manager: s.infrastructure_manager ?? null, network: s.network_level,
          train: train?.label ?? null, findings: fs.length, rules: [...new Set(fs.map((f) => f.key))].join(' '),
        },
      });
    }
  }
  return { type: 'FeatureCollection', name: title, features };
}

/** A file name from the plan's title: "plan-2-via-brig-and-domodossola.csv". */
export function exportName(plan: Plan, title: string, ext: string): string {
  const slug = title.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60);
  return `plan-${plan.rank}${slug ? `-${slug}` : ''}.${ext}`; // i18n-ok: a file name
}

/** Hands a file to the browser's downloads. */
export function download(name: string, text: string, type: string): void {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
