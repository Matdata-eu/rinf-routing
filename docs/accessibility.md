# Accessibility

The app shows this statement as the Help topic "Accessibility" (`#screen=help&topic=accessibility`, linked from About), since the repository is private (#421). Change both together.

RINF Routing aims at [WCAG 2.1](https://www.w3.org/TR/WCAG21/) level AA on every screen.

## What is checked

The 1.0.0 audit (#395) covered every screen, in light and dark mode: Plan, Plans (also staged journeys), plan detail (findings, data, who can drive it, what differs on another date), Compare, Network, Trains (train builder, vehicle editor), Drivers, Help, About, the first-run guide and the disclaimer, the Datasets dialog, and the print sheet.

The checks are automated in `web/e2e/a11y.spec.ts`, so CI fails when a change breaks one:

- **axe** (WCAG 2.0/2.1 A and AA rules: names and roles, contrast, structure) on each screen and dialog in both themes, map controls included.
- **Keyboard** (2.1.1, 2.4.3, 2.4.7): every Tab stop on every screen shows a focus ring, has a name and is visible. A screen opened from inside the side panel (Find routes, a plan, Back) moves focus to that screen's title, as the links in the top bar do. A skip link leads past the top bar.
- **Reflow** (1.4.10): at 320 px wide (400 % zoom) and at 720 × 450 (200 %), no screen scrolls sideways.
- **Touch** (2.5.5, as a target): on a phone every control is at least 44 px (`web/e2e/phone.spec.ts`).
- **Language**: every text comes from the message catalogue. Data from RINF and the planner (place names, rule labels, findings) is marked `translate="no"`, and the page language follows the chosen language (`docs/i18n.md`).

## Known limits

- **The map.** The map is a picture of the route. Everything it shows is also in the side panel as text: plans, segments, findings and handover places, each with "Show on the map". Points can be typed instead of clicked. The map itself can be moved and zoomed with the keyboard, but a screen reader cannot read its lines.
- **Network screen.** "Sections in view" lists the sections on the map as buttons, one per track, lowest level first, ten at a time. Each opens the same findings as a click on the map, and focus returns to it when the findings close (#397). Picking a journey's start and end still needs the map; type the places on the Plan screen instead.
- **Translations.** Machine translations of the interface may read awkwardly in a screen reader until a native speaker has reviewed them.

## Reporting a problem

Tell Matdata, with the screen, what you tried to do, and your browser and assistive technology (for example NVDA with Firefox, VoiceOver with Safari). Accessibility problems are fixed with the same priority as other bugs.
