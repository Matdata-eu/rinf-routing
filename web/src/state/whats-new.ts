// What's new (#338): which release the person last saw, so the About item in the menu can show a
// dot after an update until About is opened. A first visit counts as seen: nothing is new then.
import releases from 'virtual:whats-new';

const SEEN = 'rr.newsSeen';

export { releases };

/** The newest listed release: its version, or before any release how many changes it lists. */
export function newsKey(): string {
  const r = releases[0];
  if (!r) return '';
  return r.version ?? `${r.items.length + r.more}`; // i18n-ok: a storage key, not shown
}

const read = () => { try { return localStorage.getItem(SEEN); } catch { return ''; } };

/** True when there is a release the person has not seen in About yet. */
export function hasNews(): boolean {
  const key = newsKey();
  const seen = read();
  if (seen === null) { markNewsSeen(); return false; }
  return !!key && seen !== key;
}

export function markNewsSeen() {
  try { localStorage.setItem(SEEN, newsKey()); } catch { /* private mode: no dot either */ }
}
