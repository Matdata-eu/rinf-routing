# Shareable links

Everything that shapes the view is in the address after `#`. Old links keep working: a change
here adds keys, it does not rename them. A link carries the journey request and the train's
combined values, **never drivers** (ADR 0007).

The address after `#` is a query string, for example `#screen=plans&env=uat`. Keys with their
default value are left out. Keys this version does not know are kept untouched, so a link from a
newer version survives a round trip through an older one.

| Key | Values | Default | Meaning |
|---|---|---|---|
| `screen` | `plan`, `plans`, `network`, `trains`, `drivers` | `plan` | The screen shown in the side panel. An unknown value opens `plan`. |
| `env` | an environment id from `GET /api/meta` (`prod`, `uat`) | the first one listed | The RINF data every planner request is made against (ADR 0011). An id the planner does not list falls back to the default, and the address is corrected. |

Following RINF Atlas's `docs/urls.md`, later screens add their own keys here.
