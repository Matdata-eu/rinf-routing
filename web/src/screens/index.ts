// One module per screen (docs/architecture.md). Until a screen is built it shows a placeholder
// that says what it will do, so the navigation is complete from the start.
import type { Screen } from '../state/url';
import { h } from '../ui/dom';

export interface ScreenDef {
  id: Screen;
  label: string;
  /** Renders into the side panel; returns a cleanup function or nothing. */
  render(panel: HTMLElement): void | (() => void);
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
  placeholder('plan', 'Plan', 'Where from, where to, with what: origin, destination, via points, the train and the options.'),
  placeholder('plans', 'Plans', 'The ranked ways to make the journey, each with its route, legs and outcome level.'),
  placeholder('network', 'Network', 'Every section of line coloured by what it means for your train.'),
  placeholder('trains', 'Trains', 'Your vehicles and trains, looked up in ERATV and kept in this browser.'),
  placeholder('drivers', 'Drivers', 'Your drivers with their routes and vehicle types, kept in this browser.'),
];
