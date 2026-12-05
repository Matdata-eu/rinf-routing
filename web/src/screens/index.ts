// One module per screen (docs/architecture.md). Until a screen is built it shows a placeholder
// that says what it will do, so the navigation is complete from the start.
import type { RRMap } from '../map';
import type { LinkStore, Screen } from '../state/url';
import { planScreen } from './plan';
import { plansScreen } from './plans';
import { trainsScreen } from './trains';
import { detailScreen } from './detail';
import { driversScreen } from './drivers';
import { compareScreen } from './compare';
import { networkScreen } from './network';
import { helpScreen } from './help';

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


export const SCREEN_DEFS: ScreenDef[] = [
  planScreen,
  plansScreen,
  detailScreen,
  compareScreen,
  networkScreen,
  trainsScreen,
  driversScreen,
  helpScreen,
];
