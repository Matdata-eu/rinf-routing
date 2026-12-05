# Performance budget

The web app has a budget for what it downloads and for how fast its main screens load on a
phone (#279). CI checks it on every pull request, after the browser tests:
`npm run perf` in `web/`, on the build in `web/dist/`. The table goes to the job summary, and
the job fails when a number is over budget. The budget is in `web/perf/budget.json`, a little
above the numbers measured when it was set.

## What is measured

- **Bundle**, gzipped, from Vite's manifest:
  - the JavaScript the first page loads (the entry and its static imports);
  - each screen loaded on demand;
  - the CSS;
  - MapLibre's worker.
- **Lighthouse** (mobile: Moto G Power, slow 4G, 4× CPU slowdown, simulated throttling) on
  Plan, Plans, Plan detail and the Network view. It records the performance score, Largest
  Contentful Paint, Total Blocking Time, Cumulative Layout Shift, and the **first load**: everything a
  first-time visitor downloads for that screen, compressed (Lighthouse's total byte weight; base map
  tiles are left out, #396). Each screen runs up to three
  times (`PERF_RUNS`) and the best value of each metric counts: a busy runner only adds time,
  so the best run is the steadiest measure (#329; with the median, Plan detail once scored 50 and
  failed unrelated PRs). A screen stops after the first run that is within budget.

`web/perf/server.mjs` serves the build gzipped, as nginx does, with a stand-in planner: the
environments, place search and the Fixtureland network levels. Journeys answer 501, so Plans and
Plan detail show the example plans. Base map tiles from the internet are blocked, so the numbers
measure the app, not OpenStreetMap.

A run only counts when the app ran: Lighthouse reports no error and the page asked for
`/api/meta`, which the app does first. Otherwise the step fails with "Lighthouse did not
measure the app", because the numbers would time an empty page.

## Numbers in CI

The GitHub runner (HeadlessChrome 159, benchmark index about 2000), median of three runs, when
the budget was set:

| Screen | Score | LCP | TBT | CLS |
| --- | ---: | ---: | ---: | ---: |
| Plan | 86 | 0.9 s | 437 ms | 0.030 |
| Plans | 77 | 0.9 s | 1053 ms | 0.028 |
| Plan detail | 58 | 5.5 s | 908 ms | 0.045 |
| Network | 80 | 2.6 s | 532 ms | 0.027 |

The budget allows score ≥ 45, LCP ≤ 7 s, TBT ≤ 2000 ms, CLS ≤ 0.1 (Google's "good"
threshold) and a first load of at most 680 kB. The first load measured 618 kB on Plan, Plans and
Network and 630 kB on Plan detail (December 2026, locally): about 350 kB of JavaScript (of which
MapLibre is about 300 kB), MapLibre's worker 148 kB, two fonts 126 kB and the CSS 18 kB. TBT gets the most room, about twice the worst screen: simulated throttling scales
what the host measured, so a slower runner reads higher (a local run at benchmark index 1650 had
Plans at 1817 ms). LCP depends on which element Lighthouse picks: on Plan and Plans in CI it is the
panel text, on Plan detail the map. Locally (Chrome 158) the LCP is 5.2 to 5.5 s on every screen.
CLS is higher in CI than locally (0.001) because the IBM Plex fonts arrive after the first
paint there.

The map needs WebGL. Without a GPU, Chrome 159 only falls back to SwiftShader with
`--enable-unsafe-swiftshader`, which the script passes (Playwright does the same for the e2e
tests). Without it MapLibre fails, the app never asks for `/api/meta`, and Lighthouse scores an
empty page 100.

## Running it

```sh
cd web
npm run build
npm run perf                                     # Chrome from Playwright
CHROME_PATH=/path/to/chrome PERF_RUNS=1 npm run perf
```

## Changing the budget

Raise a number only with a reason in the pull request, for example a new feature that needs
the bytes. Lower it when an improvement lands, so the gain is kept.

## What keeps it small

- Compare, Network, Trains, Drivers and Plan detail load when they are first shown
  (`src/screens/index.ts`). The first page needs only Plan, Plans and Help.
- On a phone, nothing jumps while the page loads. The side panel has a fixed height above the
  map. The PROD/UAT switch and the data version have their room before `/api/meta` answers. A
  link to UAT shows its notice from the first paint.
- nginx caches the hashed files in `/assets/` for a year (`immutable`), and serves `index.html`
  with `no-cache`, so a browser revalidates it on each visit and picks up a new release at once.
- The two fonts the first screen draws with (IBM Plex Sans Regular and SemiBold) are preloaded
  (`plugins/preload-fonts.ts`), so text does not first paint in the fallback font and shift.

## Known costs

- MapLibre is about two thirds of the first load. It is needed on every screen, so the panel
  waits for it. Loading the map after the panel would bring LCP down. It is the next step if the
  budget gets tight.
