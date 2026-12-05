# Vehicles and trains as files

Trains and vehicles stay in the browser (ADR 0007). To move them to another browser, or share
them with a colleague, the Trains screen exports and imports files (**Files**). A link shares a
journey with its train ([urls.md](urls.md)), not your other trains and vehicles.

| | JSON | Turtle |
|---|---|---|
| What | Your trains and your vehicles | Your vehicles |
| Export | **Export as JSON** | **Export vehicles as Turtle** |
| Import | Files from RINF Routing; vehicles from RINF Atlas | `era:VehicleType` instances |

Imports are added to what the browser has. An entry identical to one already there is not
doubled; one whose id is taken by a different entry gets a new id. Files over 5 MB are refused.

## JSON

```json
{
  "format": "rinf-routing-trains",
  "version": 1,
  "exported": "2026-12-04T23:00:00.000Z",
  "vehicles": [{ "id": "v1", "label": "Loco", "eratv": "…", "note": "…", "values": { "wheelSetGauge": 1435 } }],
  "trains": [{ "id": "t1", "label": "Loco and 2 wagons", "vehicles": [ … ], "groups": [{ "vehicle": "v1", "count": 1, "kind": "traction", "roles": ["leading_cab"] }] }]
}
```

`vehicles` and `trains` have the planner's `Vehicle` and `Train` shapes (`docs/api.md`); a train
holds its own vehicles. Import also reads a single train, a list of trains or a list of vehicles,
and RINF Atlas's export (`rinf-atlas-vehicle-profiles`): its profiles become vehicles, and its
trains, which use another composition, are left out and said so.

## Turtle

Each vehicle is an `era:VehicleType`, as RINF Atlas writes them:

```turtle
<urn:rinf-routing:vehicle:v1>
    a era:VehicleType ;
    rdfs:label "Loco" ;
    rdfs:comment "…" ;
    era:wheelSetGauge "1435"^^xsd:integer ;
    era:energySupplySystem <http://data.europa.eu/949/concepts/energy-supply-systems/…> .
```

Each value is written with the ERA vehicle property its rule reads (`RuleInfo.vehicle[].path` in
`/api/meta`); numbers are typed `xsd:integer` or `xsd:decimal` after the parameter's datatype.
Numbers are in the ERA property's unit, as ERATV publishes them: where the rule uses another
unit, `era_factor` converts (axle load: ERA kg, rule t, factor 0.001). Export divides by it,
import and the ERATV fill multiply by it.
A value with no known property is left out, and the export says which. Until the planner lists
the properties (#90), Turtle export says so and JSON is the way.

On import, a value is read from the type itself or from one blank node below it
(`era:configDependentParameter [ … ]`, as in ERA's vehicle types). The id comes back from
`urn:rinf-routing:vehicle:` subjects; other subjects get a new id. The parser reads prefixes,
IRIs, literals, numbers, booleans, `;`, `,` and blank node property lists, not collections.

The code is `web/src/state/transfer.ts` and `web/src/ui/files.ts`.

## Drivers

The Drivers screen exports and imports its drivers as one JSON list in the `Driver` shape of
ADR 0016: `id`, `code`, `name`, `category` (`A` or `B`), `pool`, `vehicles`, `routes`,
`systems` and `languages`. The file holds personal data. It is the only way drivers leave the
browser, apart from the cover analysis request, and they are never put in a link
(docs/urls.md). An import also reads `{"drivers": [...]}`. A driver without a code is skipped,
and a driver with the code of one already kept replaces it. Unknown fields are dropped, and so
are rows that miss what their kind needs, such as a line without a number.
