# Shareable links

Everything that shapes the view is in the address after `#`. Old links keep working: a change
here adds keys, it does not rename them. A link carries the journey request and the train's
combined values, **never drivers** (ADR 0007).

The address after `#` is a query string, for example `#screen=plans&env=uat`. Keys with their
default value are left out. Keys this version does not know are kept untouched, so a link from a
newer version survives a round trip through an older one.

| Key | Values | Default | Meaning |
|---|---|---|---|
| `screen` | `plan`, `plans`, `detail`, `network`, `trains`, `drivers` | `plan` | The screen shown in the side panel. An unknown value opens `plan`. `detail` is the Plan detail of the plan in `plan`. |
| `env` | an environment id from `GET /api/meta` (`prod`, `uat`) | the first one listed | The RINF data every planner request is made against (ADR 0011). An id the planner does not list falls back to the default, and the address is corrected. |
| `plan` | a plan id from the journey answer | empty | The plan the detail screen shows. The journey itself is not in the link yet, so a detail link opened in another browser asks to plan the journey first. |

Following RINF Atlas's `docs/urls.md`, later screens add their own keys here.
