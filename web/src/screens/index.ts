// One module per screen (docs/architecture.md). Until a screen is built it shows a placeholder
// that says what it will do, so the navigation is complete from the start.
import type { RRMap } from '../map';
import type { LinkStore, Screen } from '../state/url';
import { planScreen } from './plan';
import { plansScreen } from './plans';
import { helpScreen } from './help';
import { t } from '../i18n';
import { h } from '../ui/dom';

export interface ScreenContext {
  store: LinkStore;
  map: RRMap;
}

export interface ScreenDef {
  id: Screen;
  /** A sub-screen: left out of the navigation, which marks this screen as current instead. */
  navAs?: Screen;
  /** Renders into the side panel; returns a cleanup function or nothing. */
  render(panel: HTMLElement, ctx: ScreenContext): void | (() => void);
}


/** A screen whose code loads when it is first shown (#279): the first page needs only Plan, Plans
 *  and Help. Until it is there the panel says so; the heading takes the focus the shell gives it. */
function lazy(id: Screen, load: () => Promise<ScreenDef>, navAs?: Screen): ScreenDef {
  let real: ScreenDef | null = null;
  return {
    id,
    ...(navAs ? { navAs } : {}),
    render(panel, ctx) {
      if (real) return real.render(panel, ctx);
      let gone = false;
      let clean: void | (() => void);
      const waiting = h('p', { id: 'screen-title', class: 'loading', role: 'status', tabindex: '-1' }, t('app.loading'));
      panel.replaceChildren(waiting);
      load().then((def) => {
        real = def;
        if (gone) return;
        const focused = document.activeElement === waiting;
        clean = def.render(panel, ctx);
        if (focused) document.getElementById('screen-title')?.focus();
      }, () => {
        if (gone) return;
        const again = h('button', { type: 'button', class: 'btn' }, t('app.reload'));
        again.addEventListener('click', () => location.reload());
        panel.replaceChildren(h('div', { class: 'err-summary', role: 'alert' }, h('p', {}, t('app.screenFailed')), again));
      });
      return () => { gone = true; if (typeof clean === 'function') clean(); };
    },
  };
}

export const SCREEN_DEFS: ScreenDef[] = [
  planScreen,
  plansScreen,
  lazy('detail', () => import('./detail').then((m) => m.detailScreen), 'plans'),
  lazy('compare', () => import('./compare').then((m) => m.compareScreen), 'plans'),
  lazy('network', () => import('./network').then((m) => m.networkScreen)),
  lazy('trains', () => import('./trains').then((m) => m.trainsScreen)),
  lazy('drivers', () => import('./drivers').then((m) => m.driversScreen)),
  helpScreen,
  lazy('about', () => import('./about').then((m) => m.aboutScreen)),
];
