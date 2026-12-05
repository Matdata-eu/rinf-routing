# Screen states

What each screen of the web app says while it waits, when it has nothing to show, and when the
planner fails (#258), and what the user can do then. The wording of planner problems comes from
one place, `web/src/ui/problem.ts`, so every screen says the same thing for the same cause. The
tests are `web/e2e/states.spec.ts` plus each screen's own spec.

## Planner problems, on every screen

| Cause | What the screen says | Action |
| --- | --- | --- |
| Offline (the browser says so) | "You are offline, so the planner cannot *do this*. Try again when your connection is back." The top of the page also says that saved trains, vehicles and drivers still work. | Try again; the top note goes when the connection is back |
| Planner not reachable (network error) | "The planner cannot be reached, so it cannot *do this*. Check your connection, then try again." | Try again |
| 429, too many requests | "The planner is getting more requests than it can take. Try again in *N seconds*." | Try again, disabled with a countdown while `Retry-After` runs |
| 503, busy or being updated | "The planner is busy or being updated, so it cannot *do this* right now. Try again in *N seconds* / a minute." | Try again, after `Retry-After` |
| 501, not built yet | Per screen, "The planner cannot *do this* yet." (journeys show example plans instead) | None |
| 504, too slow | "The planner took too long to *do this*. Try again, or ask for less at once." | Try again |
| Other 5xx, or an unreadable answer | "The planner failed to *do this* (error N). Try again; if it keeps failing, the problem is on the planner's side." | Try again |
| 4xx | The screen's own message where the status means something there (below), else "The planner did not accept this request (error N)." | Change the request |
| Cancelled by the user | "*Request* cancelled." | Ask again |

Messages never show the planner's error text, a stack trace, a URL or the request: a request can
hold the user's drivers (ADR 0016).

## Per screen

| Screen | Loading | Empty | Partial | Own messages |
| --- | --- | --- | --- | --- |
| Plan | Place search: "Searching…" in the list | "No operational point matches …" | – | Place search down: "Places cannot be searched right now. Try again, or click the map." |
| Plans | "Finding routes…", with seconds after 3 s and **Cancel** | No journey: points to the Plan screen. No plan: "No plan found" with why (diagnosis) | Example plans while the planner answers 501, said so | 404: a place is not on the RINF network; 422: the journey was not accepted. Neither offers a retry |
| Plan detail | "Loading the plan…" | Plan not in the answer: link back to all plans | Example plans, said so | Same as Plans, with a link back to all plans |
| Plan detail, Drivers tab | Button disabled while checking | No drivers: link to the Drivers screen | Gaps listed per leg | 501/404: "cannot check drivers yet"; 422: the drivers were not accepted |
| Compare | "Comparing N trains…", with **Cancel** | Fewer than two trains chosen: says so | – | 501/404: "cannot compare trains yet"; 422: these trains were not accepted |
| Network | "Checking the network in view…", with **Cancel** | No train: points to the Trains screen. "No sections in view." | More sections than the map can show: "Zoom in to see them all." | 501/404: "cannot colour the network yet". A section: 404 means the network was rebuilt, move the map |
| Trains | ERATV lookup: "Waiting in the ERATV queue…", then "ERATV is answering…" | "No vehicles yet. Look one up in ERATV, or start a new one." | – | ERATV down: offers the XML upload |
| Train builder | Combined values computing | No vehicles: nothing combined | – | 422: a value has the wrong shape |
| Drivers | – (in the browser) | "No drivers yet." | – | Import: what is wrong with the file |
| Datasets dialog | "Loading datasets…" | – | – | Planner problems as above, with Try again |
| Start | "Loading…" in the environment switch | No environments: "Load PROD or UAT data first." | – | Planner down: banner with Try again |
