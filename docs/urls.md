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
| `plan` | a plan id from the journey answer | empty | The plan the detail screen shows, of the journey in the link. |
| `from`, `to` | a [place](#places) | empty | Where the journey starts and ends. Both are needed for a journey. |
| `via` | places, `,` separated, in order | none | Points the route passes. |
| `avoid` | places, `,` separated | none | Points the route keeps away from. |
| `date` | `YYYY-MM-DD` | today | The day the journey runs, past or future (ADR 0011). |
| `acc` | levels, `,` separated (`B,C,D`); `-` for none | `B,C` | Plans shown besides level A: B missing data, C operational, D exceptional transport. |
| `trn` | text | empty | The train's name. |
| `veh` | [values](#the-train) | none | The train's combined value per rule. |

Following RINF Atlas's `docs/urls.md`, later screens add their own keys here.

## Example

```
#env=uat&screen=plans&from=op:BE00ANR&to=op:IT00MIS&acc=B,C,D&trn=Container+train+600+m+(example)
&veh=wheelSetGauge:1435,;energySupplySystem:erac:energy-supply-systems/AC25,;trainLength:610.6;hasEtcs:!t
```

(One line in practice; broken here for reading.) The keys `from` to `veh` are set when a journey
is asked on the Plan screen, and stay while the user moves between screens. **Copy link** on the
Plans screen copies the address.

## The journey

A link carries the journey request, so it opens the same plans in another browser: places,
options, date and the train. It never carries drivers (ADR 0007), saved trains or vehicles, or
the train's composition.

### The train

`veh` holds the train's **combined values**, what the check uses (`POST /api/trains/combine`),
as `key:value,value;key:number`. Keys are the rules' keys (`rr:key`, `/api/meta`). Values that
name one of the train's vehicles (the leading cab) and rules that could not be combined (no
value, or none in common) are left out.

When the link is opened:
- With `veh`, the journey runs with a **shared train**: one vehicle carrying these values, with
  the leading cab and a raised pantograph. The Plan screen shows it as "Shared: name (not saved)",
  with **Save it to my trains**.
- Without `veh` (the planner could not combine the train when the link was made), the train is
  the recipient's own train or example with the name in `trn`. If there is none, the Plans screen
  asks to choose one.

To share the composition itself, export the train as a file ([files.md](files.md)).

### Places

A place is an operational point IRI, shortened (`op:BE00ANR`), or a map position as `lon/lat`
with at most 5 decimals (`4.35213/50.84501`).

## Encoding

As in RINF Atlas. Values are percent-encoded, except `/ : , ; @ ! ( )`, which are safe after `#`
and are left as they are to keep links readable. A space is written `+`.

Lists use `,` between items; the train's values use `;` between entries. Inside an item, `%`,
`,` and `;` are written `%25`, `%2C` and `%3B`; inside a key, also `:` (`%3A`).

Values are typed:
- `!t` and `!f` are the booleans true and false.
- A bare number (`1435`, `-2.5`, `1e3`) is a number.
- A text that would read as one of these starts with `'` (`'12` is the text 12).
- Anything else is text, or an IRI when it is a shortened or full IRI.
- A list of one value ends with `,` (`wheelSetGauge:1435,`), so it stays a list.

IRIs in these namespaces are shortened to `prefix:local`; the longest matching namespace wins. A
mapping is never changed or removed, because old links depend on it. A new one can be added.
Full IRIs are always accepted too.

| Prefix | Namespace |
|---|---|
| `op` | `http://data.europa.eu/949/functionalInfrastructure/operationalPoints/` |
| `erac` | `http://data.europa.eu/949/concepts/` |
| `era` | `http://data.europa.eu/949/` |
| `cty` | `http://publications.europa.eu/resource/authority/country/` |
| `eu` | `http://publications.europa.eu/resource/authority/` |
| `rr` | `http://w3id.org/rinf-routing/` |

The code is `web/src/state/url.ts`, `link-codec.ts` and `journey-link.ts`.
