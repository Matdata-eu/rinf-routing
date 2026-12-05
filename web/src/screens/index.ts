// One module per screen (docs/architecture.md). Until a screen is built it shows a placeholder
// that says what it will do, so the navigation is complete from the start.
import type { RRMap } from '../map';
import type { LinkStore, Screen } from '../state/url';
import { planScreen } from './plan';
import { plansScreen } from './plans';
import { trainsScreen } from './trains';
import { detailScreen } from './detail';
import { compareScreen } from './compare';
import { h } from '../ui/dom';

export interface ScreenContext {
  store: LinkStore;
  map: RRMap;
}

export interface ScreenDef {
  id: Screen;
  label: string;
  /** A sub-screen: left out of the navigation, which marks this screen as current instead. */
  navAs?: Screen;
  /** Renders into the side panel; returns a cleanup function or nothing. */
  render(panel: HTMLElement, ctx: ScreenContext): void | (() => void);
}

function placeholder(id: Screen, label: string, purpose: string): ScreenDef {
  return {
    id,
    label,
    render(panel) {
      panel.replaceChildren(
        h('h2', { id: 'screen-title', tabindex: '-1' }, label),
        h('p', {}, purpose),
        h('p', { class: 'muted' }, 'Not built yet.'),
      );
    },
  };
}

export const SCREEN_DEFS: ScreenDef[] = [
  planScreen,
  plansScreen,
  detailScreen,
  compareScreen,
  placeholder('network', 'Network', 'Every section of line coloured by what it means for your train.'),
  trainsScreen,
  placeholder('drivers', 'Drivers', 'Your drivers with their routes and vehicle types, kept in this browser.'),
];
