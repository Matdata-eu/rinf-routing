# Shareable links

Everything that shapes the view is in the address after `#`. Old links keep working: a change
here adds keys, it does not rename them. A link carries the journey request and its
train, **never drivers** (ADR 0007).

The address after `#` is a query string, for example `#screen=plans&env=uat`. Keys with their
default value are left out. Keys this version does not know are kept untouched, so a link from a
newer version survives a round trip through an older one.

| Key | Values | Default | Meaning |
|---|---|---|---|
| `screen` | `plan`, `plans`, `detail`, `compare`, `network`, `trains`, `drivers`, `help`, `about` | `plan` | The screen shown in the side panel. `help` and `about` open as dialogs over the screen that was shown (`plan` when the link opens them directly); closing them goes back to it. An unknown value opens `plan`. `detail` is the Plan detail of the plan in `plan`; `compare` compares the trains in `cmp` on the journey. |
| `topic` | `levels`, `search`, `staged`, `drivers`, `data`, `privacy`, `accessibility` | empty | The Help section shown (#257). Other screens link to it with the "?" at the top. |
| `env` | an environment id from `GET /api/meta` (`prod`, `uat`) | the first one listed | The RINF data every planner request is made against (ADR 0011). An id the planner does not list falls back to the default, and the address is corrected. |
| `plan` | a plan id from the journey answer | empty | The plan the detail screen shows, of the journey in the link. |
| `from`, `to` | a [place](#places) | empty | Where the journey starts and ends. Both are needed for a journey. |
| `via` | places, `,` separated, in order | none | Points the route passes. |
| `avoid` | places, `,` separated | none | Points the route keeps away from. |
| `date` | `YYYY-MM-DD` | today | The day the journey runs, past or future (ADR 0011). |
| `cmp` | compressed trains | none | The trains compared on the journey (#181): up to five, as for `train` but a list, version byte 2, at most 12000 characters. |
| `acc` | levels, `,` separated (`B,C,D`); `-` for none | `B,C` | Plans shown besides level A: B missing data, C operational, D exceptional transport. |
| `trn` | text | empty | The train's name. |
| `train` | [the train](#the-train), compressed | none | The train: vehicles, groups and train-level values. |
| `alt` | train names, `,` separated | none | Other trains the journey may change to (ADR 0015). Only the names travel: the recipient's own trains with those names are used, others are left out. |
| `hnd` | `tc`, `tl`, `ns`, `m0`…`m4`, `,` separated | none | Handovers the planner may use: `tc` traction change, `tl` transloading, `ns` traction change only at known facilities (not at any station), `mN` at most N handovers (2 when absent). |

Following RINF Atlas's `docs/urls.md`, later screens add their own keys here.

## Example

```
#env=uat&screen=plans&from=op:BE00ANR&to=op:IT00MIS&acc=B,C,D&trn=Container+train+600+m+(example)
&train=AX2PsW6DMBRFf8W6Sxc3wiUQ1VtEq3ZHyhKhyIUngzA2Mg6BIv69Iu3QLh3PHY7OXTBCnhcYSLwaKoNvSmZc6ToX…
```

(One line in practice; broken here for reading.) The keys `from` to `train` are set when a journey
is asked on the Plan screen, and stay while the user moves between screens. **Copy link** on the
Plans screen copies the address.

## The journey

A link carries the journey request, so it opens the same plans in another browser: places,
options, date and the train. It never carries drivers (ADR 0007) or the user's other saved
trains and vehicles.

### The train

`train` holds the whole train as the planner takes it (`Train` in `docs/api.md`): its vehicles
with their values, its groups front to back with count, kind and roles, and train-level values.
The planner then combines and checks it exactly as it would the sender's train: scoped rules
find their vehicles by role and kind, and findings name the vehicle that set a value. (Sending
only the combined values, as RINF Atlas does, was rejected for that reason: architect, #32.)

The format:

1. Compact JSON: `{"v": [{"l": label, "e": eratv, "x": values}], "g": [{"v": vehicle index, "n": count, "k": kind, "r": roles}], "x": train values}`.
   Ids are left out: vehicles are named by their position (`v1`, `v2`, … when read back).
   Defaults are left out (count 1, empty values).
2. Deflated (raw deflate, `CompressionStream('deflate-raw')`).
3. One version byte in front, now `1`. A link with another version is not read.
4. base64url, without padding.

It sits in the fragment (`#`), so it is never sent to a server or written to its logs. Longer
than 6,000 characters, the ERATV ids are dropped; still longer, the link carries `trn` only.

When the link is opened, the train is read before the screen shows. The journey runs with it as
a **shared train**, shown on the Plan screen as "Shared: name (not saved)" with **Save it to my
trains**. Without a readable `train` (none, too long, or another version), the train is the
recipient's own train or example with the name in `trn`; if there is none, the Plans screen asks
to choose one.

### Places

A place is an operational point IRI, shortened (`op:BE00ANR`), or a map position as `lon/lat`
with at most 5 decimals (`4.35213/50.84501`).

## Encoding

As in RINF Atlas. Values are percent-encoded, except `/ : , ; @ ! ( )`, which are safe after `#`
and are left as they are to keep links readable. A space is written `+`.

Lists use `,` between items. Inside an item, `%`, `,` and `;` are written `%25`, `%2C` and `%3B`.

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

The code is `web/src/state/url.ts`, `link-codec.ts`, `journey-link.ts` and `train-link.ts`.

## Outgoing links

### Open in RINF Routebook

The plan detail links the plan's route to RINF Routebook (rinf-routebook#55), which shows it as a
driver's route book:

```
<routebook_url>?env=prod&from=NO00OSL&to=NO00BRG&via=NO00DRM,NO00HFS,NO00MYR
```

- `from` and `to` are the UOPIDs of the plan's first and last operational point; `via` lists, in
  order, the UOPIDs where one segment ends and the next begins and the handover places between legs,
  each once, at most 25 (thinned evenly, first and last kept). Routebook routes leg by leg through
  them, so it follows this plan rather than its own shortest path. Points RINF gives no UOPID for
  are left out.
- Only the route and the environment travel: never the train, vehicles or drivers.
- The link is shown only when `/api/meta` gives the environment a `routebook_url` (`RR_ROUTEBOOK_URL`,
  or `RR_ROUTEBOOK_URL_<ENV>` for one environment; http(s) only) and both ends have a UOPID.

The code is `web/src/state/routebook-link.ts`.
