# Writing rules

A compatibility rule compares one characteristic of the train with one parameter of the
infrastructure, and says what it means when they don't match. Every rule lives in
[`rules/rules.ttl`](../rules/rules.ttl) (RINF Routing's ADR 0005).
A new rule, or a changed class, needs no code: the outcome levels follow from the data.

The vocabulary is [`ontology/rr.ttl`](../ontology/rr.ttl). What a rule must carry is checked by
[`ontology/rr-shapes.ttl`](../ontology/rr-shapes.ttl), and this repository's tests validate the rule
file against it (`pytest`).

## What one rule returns

Applied to one infrastructure element and one train, a rule returns one result
(RINF Routing's ADR 0004):

| Result | When |
|---|---|
| `pass` | Both sides have a value and the constraint holds |
| `fail` | Both sides have a value and the constraint does not hold. A track that declares the rule's `compat:noneValue` (for example "not electrified") has a value |
| `unknown` | The infrastructure has no value |
| `not_checked` | The train has no value |
| `not_applicable` | The rule's scope selects no vehicle of the train, or the train's values include the `compat:noneValue` (own traction: a diesel or bi-mode train needs no power supply, whatever the track says). Never lowers a level |

## What a rule carries

A rule is a `compat:Rule` (TripleTrail's vocabulary: `compat:vehiclePath`, `compat:edgePath`,
`compat:constraint`, `compat:noneValue`) with these `rr:` annotations:

| Property | Required | Values |
|---|---|---|
| `rr:key` | exactly one | lowerCamelCase, stable: used in vehicle JSON, the API and links. Never rename one |
| `rr:category` | exactly one | `rr:Technical` (the train physically or electrically fits the track) or `rr:Operational` (the train fits the rules under which traffic runs) |
| `rr:derogable` | technical rules | `true` when an infrastructure manager can lift a failure through an exceptional transport authorisation. An operational rule has none, or `false` |
| `rr:scope` | exactly one | Which vehicles set the train's value, see below |
| `rr:mitigation` | one or more | What can be done when it fails, see below |
| `rr:combineBy` | optional | How the vehicles' values make the train's, see below |
| `rr:vehicleDefault`, `rr:lengthFrom` | optional | Inputs to the combination, see below |
| `rr:group` | exactly one | Band of the plan strip: `gauge`, `energy`, `signalling`, `load`, `length`, `speed` |
| `sh:message` | English, one per language | Sentence when both values exist |
| `rr:valueAlias` | optional | `[ rr:value <vehicle value> ; rr:sameAs <track value> ]`: a vehicle value that stands for a track value (ERATV's axle counters, RINF's wheel detector); the evaluator and the TripleTrail profile compare both |
| `rr:unknownValue` | optional | A track value that says nothing (a curve radius of 0): dropped, so the track is unknown; left out of TripleTrail's rule data |
| `rr:order` | optional | Position in the vehicle editor, lowest first; `GET /api/meta` and RINF Atlas list the rules in this order |
| `rr:messageWhenMissing` | English, one per language | Sentence when the infrastructure has no value |

### Scopes

| Scope | The value is set by | Typical hint on failure |
|---|---|---|
| `rr:AllVehicles` | every vehicle | transloading, when wagons set it |
| `rr:TractionUnits` | traction units only | traction change |
| `rr:LeadingCab` | the leading cab only | pilot or another locomotive |
| `rr:RaisedPantographs` | vehicles running with a raised pantograph; none raised makes the rule not applicable | traction change |
| `rr:TailVehicle` | the last vehicle (red tail lights) | replan the train |
| `rr:WholeTrain` | a value entered for the whole train, not per vehicle (braking, deceleration) | replan the train |

### Combining a train's vehicles

`rr:combineBy` (optional) says how the values of the vehicles in scope make the train's:
`rr:Sum` (current, length; identical vehicles count once each), `rr:Max`, `rr:Min`,
`rr:Intersection` (values all have), `rr:Union` (most demanding choice), `rr:All` (yes only when
all have it) or `rr:PantographSpacing` (needs `rr:lengthFrom`, the key of the length
characteristic). Without it the most demanding vehicle counts: the highest value for
`sh:minInclusive`, the lowest for `sh:maxInclusive`, the values in common for `sh:hasValue` and
`sh:in`. `rr:vehicleDefault` stands in for a vehicle in scope without a value (one raised
pantograph per unit), also when it is the only one (#154). A characteristic
is not checked when a vehicle that counts has no value.

`rr:alsoFits [ rr:value v ; rr:fits w ]` says that a vehicle with value `v` also has `w`, and
whatever `w` fits in turn: a vehicle built to gauging profile GA also fits GB and GC (#229).
The planner adds these values to each vehicle's own before combining, so a GC locomotive with
GA wagons makes a GC train instead of one with no common profile. The train profile TripleTrail
filters on is written from the combined values, so the filter sees the same values. The
gauging rule nests G1 ⊂ GA ⊂ GB ⊂ GC (UIC 506, EN 15273; ERA's `gaugings` scheme states no
containment); G2, GB1, GB2 and the national profiles match only themselves until an entry cites
a source.

### Mitigations

Shown in this order (`rr:rank` in the vocabulary), whatever order a rule lists them in:
`rr:OtherRoute`, `rr:SpecialPermission`, `rr:ReplanTrain`, `rr:TractionChange`, `rr:Transloading`,
`rr:ExceptionalTransport`, `rr:CompleteData`.

A finding's mitigations also say where the fail comes from (#212, ADR 0015). When the train
value that fails was set only by vehicles in traction groups, `traction_change` comes first,
even if the rule does not list it, so a staged search can change the locomotive there. When it
was set only by vehicles in load groups, `transloading` comes first. A value set by both kinds
of group, by a vehicle in both, or entered for the whole train keeps the rule's own order.

### Message templates

Templates are plain sentences with placeholders in braces. Only these are allowed:

| Placeholder | Filled with |
|---|---|
| `{edge}` | the infrastructure value, with its label |
| `{vehicle}` | the train's value |
| `{setBy}` | the vehicle or vehicles that set the train's value |
| `{element}` | the infrastructure element (track, section of line) |

Every template has an English version (`@en`); a translation is another literal with its own
language tag, one per language. Write the sentence a dispatcher would say: "The track supplies
{edge} and the vehicle expects {vehicle}."

## The five outcome levels

Evaluated top down; the first that applies wins. RINF Routing's planner (`levels.py`) is the only
code that computes a level. The wording below is also in `rr.ttl` (`rr:OutcomeLevel`), so the
web and the docs say the same thing.

| Level | Shown as | Applies when | Typical next step |
|---|---|---|---|
| E | Not compatible | A technical rule that is not derogable fails | Other route, traction change or transloading |
| D | Not technically compatible, exceptional transport may be possible | No E failure, and a derogable technical rule fails | Request an exceptional transport path, or avoid the segment |
| C | Technically compatible, operational rules not respected | No technical failure, and an operational rule fails | Change how the train is planned: shorter, slower, other stop |
| B | No incompatibility found, data missing | No failure, and at least one result is unknown or not checked | Ask the infrastructure manager or complete the vehicle |
| A | Compatible | Every applicable rule passes | Request the path |

Aggregation: a route takes the worst level of its segments, a journey the worst of its legs, and
a section of line the best of its running tracks (the route picks no track there). A level never
hides the others: a plan lists every finding, not only those that set its level.

## Classification

The class of a rule is a domain judgement and can differ per infrastructure manager, so it is
data in `rules.ttl`, never code. The starting point is the plan's first proposal, still open for
review with Mathias:

| Class | Rules |
|---|---|
| Technical, not derogable | Track gauge, energy supply system, pantograph head, contact strip material, contact wire heights, minimum wheel diameter, train detection system, ETCS level, class B system |
| Technical, derogable | Gauging profile, line category, axle load, mass per metre, tunnel fire category |
| Operational | Freight train length without special permission, maximum speed, braking distance, maximum deceleration, raised pantographs and their spacing, maximum train current and current limitation, magnetic, eddy current and regenerative brakes, train integrity, safe consist length, red tail lights, quiet route |

To reclassify a rule, change its `rr:category` and `rr:derogable` and adjust the tests that
expect its level.

## The rules

The rule file holds these rules, each with its four cases in `rules/tests/<key>.yaml`. The RINF
Atlas characteristics that need more than `compat:` can say follow: maximum speed and mass per metre (#74), braking distance and raised pantographs
(#75), the tunnels' fire category, the ETCS "no ETCS" choice and ETCS or class B as
alternatives (#76).

| Group | Key | Rule | Class | Scope | Combined by |
|---|---|---|---|---|---|
| gauge | `gaugingProfile` | Gauging profile | Technical, derogable | AllVehicles | default |
| gauge | `minWheelDiameter` | Minimum wheel diameter | Technical | AllVehicles | default |
| gauge | `wheelSetGauge` | Track gauge | Technical | AllVehicles | default |
| energy | `energySupplySystem` | Power supply | Technical | RaisedPantographs | default |
| energy | `contactLineSystemType` | Contact line type | Technical | RaisedPantographs | default |
| energy | `maxTrainCurrent` | Maximum current drawn from the contact line | Operational | RaisedPantographs | Sum |
| energy | `maximumContactWireHeight` | Maximum contact wire height reached | Technical | RaisedPantographs | default |
| energy | `minimumContactWireHeight` | Minimum contact wire height reached | Technical | RaisedPantographs | default |
| energy | `pantographHead` | Pantograph head | Technical | RaisedPantographs | default |
| energy | `contactStripMaterial` | Contact strip material | Technical | RaisedPantographs | default |
| energy | `raisedPantographs` | Raised pantographs | Operational | RaisedPantographs | Sum (1 per unit) |
| signalling | `etcsLevel` | ETCS level on board | Technical | LeadingCab | default |
| signalling | `protectionLegacySystem` | Class B train protection | Technical | LeadingCab | default |
| signalling | `trainDetectionSystemType` | Train detection systems | Technical | AllVehicles | default |
| load | `axleLoad` | Axle load | Technical, derogable | AllVehicles | default |
| load | `lineCategory` | Load capability line categories | Technical, derogable | AllVehicles | default |
| load | `massPerMetre` | Mass per metre | Technical, derogable | AllVehicles | default |
| length | `trainLength` | Freight train length without special permission | Operational | AllVehicles | Sum |
| speed | `brakingDeceleration` | Braking distance | Operational | WholeTrain | Min |
| speed | `maxDeceleration` | Maximum deceleration | Operational | WholeTrain | default |
| equipment | `currentLimitation` | Current or power limitation on board | Operational | RaisedPantographs | default (all) |
| equipment | `quiet` | Quiet vehicle (TSI NOI) | Operational | AllVehicles | default (all) |
| equipment | `redTailLights` | Steady red tail lights | Operational | TailVehicle | default (all) |
| equipment | `trainIntegrity` | Train integrity confirmed on board | Operational | LeadingCab | default (all) |
| equipment | `fireCategory` | Fire safety category (tunnels) | Technical, derogable | AllVehicles | Union (options) |
| equipment | `safeConsistLength` | Safe consist length information on board | Operational | LeadingCab | Union (options) |
| brakes | `eddyCurrentBrake` | Eddy current brake | Operational | AllVehicles | Union (options) |
| brakes | `magneticBrake` | Magnetic track brake | Operational | AllVehicles | Union (options) |
| brakes | `regenerativeBrake` | Regenerative brake | Operational | RaisedPantographs | Union (options) |

### Equipment the track may require

A rule with `rr:requires true` compares a piece of equipment: the train says `true` or `false`,
the track `true` where it requires it. It is written as `compat:constraint sh:in`, and the
train's `true` stands for the values `(true false)`, its `false` for `(false)`: a track that
requires the equipment fails a train without it, a train with it passes everywhere (even where
RINF says nothing), and TripleTrail's filter agrees once the vehicle profile writes those
values. A train combines to `true` only when every vehicle in scope has the equipment.

`rr:impliedValue [ rr:path era:notApplicable ; rr:when era:redLightsRequired ; rr:value false ]`
says a track value another way: a track that declares the parameter not applicable does not
require red tail lights. Only the planner's evaluator reads it; TripleTrail lets such a track
pass as if it had no value, which gives the same route.

Train integrity and safe consist length have one per ETCS level that cannot require them
(rinf-atlas#158): only ETCS level 2 or 3 without trackside train detection can. A track whose
ETCS is level N, 0, 1 or NTC, or that declares ETCS not applicable, requires neither. A track
with ETCS level 2 or 3 and no value, or with no ETCS data at all, stays unknown.

### Options the vehicle picks

Some track values say how the track allows a piece of equipment ("magnetic brake allowed only
for the emergency brake"), and a vehicle cannot carry them as such. A rule with `rr:option`
lists the vehicle's choices instead:

```turtle
rr:option [ rr:choice rr:BrakeNotFitted ; rdfs:label "Not fitted"@en ; sh:order 1 ; rr:anyTrack true ] ,
    [ rr:choice rr:BrakeEmergencyOnly ; rdfs:label "Emergency brake only"@en ; sh:order 2 ;
        rr:matches mb:10, mb:40 ; rr:maybe mb:20, mb:30 ] ;
```

The train carries the `rr:choice` of each vehicle in scope (`rr:combineBy rr:Union`), and every
choice must suit the track: a track passes when its values are among the `rr:matches` of each,
is unknown when some are only among the `rr:maybe` values ("allowed under conditions"), and
fails otherwise. `rr:anyTrack true` accepts every track. For TripleTrail the train profile writes
the matches and maybe values at the rule's `compat:vehiclePath` (`era:hasMagneticBrake`, ...) and
nothing for an any-track choice, so `compat:constraint sh:in` filters the same tracks out; a
maybe passes there, as unknown does. Findings show a choice by its label. The vehicle paths are
ERA's vehicle type properties where ERA has one, and `rr:pathValue` on each option gives the
value a vehicle type states there (`era:hasMagneticBrake true`), so that RINF Atlas, which stores
that value, maps it to the option. The fire category options are ERATV's own concepts
(`rolling-stock-fire/eratv/20` for B).

The three brake rules are operational: a train whose vehicles can switch the brake off where the
track does not allow it runs there under that condition (TSI OPE Appendix D1). Each has a boolean
`rr:Input` for it, `magneticBrakePrevention`, `eddyCurrentBrakePrevention` and
`regenerativeBrakePrevention` (ERATV 4.7.4.x.2, `era:has...BrakePrevention`), named by the rule's
`rr:technicalUnless`. Only the vehicles fitted with the brake (a choice other than "Not fitted")
count for it. When one of them says false, the rule's failure is technical and not derogable
(level E), set by that vehicle; with true it stays operational (level C); without a value it stays
operational and the finding says that brake isolation is not stated (rinf-atlas#156). TripleTrail's
tier filters keep the declared category, so tiers 3 and 4 let these tracks through and the
Reporter gives the exact level.

A vehicle without the system at all picks the rule's `rr:withoutValue`, labelled by
`rr:withoutLabel` ("No ETCS installed", `etcs-levels/10`, level N). The evaluator and the train
profile then compare it as if it also had the `rr:withoutMatches` values, the track values a
vehicle without the system runs on (levels N, 0 and NTC): a track that only has other values
requires the system and fails. `/api/meta` lists the choice first, with `without: true`. On the
same rule `rr:impliedValue [ rr:path era:notApplicable ; rr:when era:etcs ; rr:value etcsl:10 ]`
makes a track that declares ETCS not applicable a level N track. The evaluator then fails a
level 2 only train there; TripleTrail still routes it, as a track without a value, until the
network build writes implied values.

`rr:anyOf "trainProtection"` on the ETCS level and the class B rule makes them alternatives:
a train is compatible where the track has one of the systems it carries. The evaluator takes the
best result of the group's rules that the train has a value for (pass, then unknown, then fail)
for each of them, and says which rule gave it ("Not needed: compatible through class B train
protection"). A rule whose `rr:withoutValue` the train picked ("No ETCS installed") carries no
system (architect, #110): it is no alternative for the class B rule, and it passes only when the
class B rule passes. A train without ETCS therefore runs on its class B system under an ETCS
level 2 overlay, and fails where the track lists only ETCS, another class B system, or
`train-protection-legacy-systems/00` ("None", the class B rule's `compat:noneValue`).

`rr:allOf` joins rules of a group into one alternative, which counts as the worst of them (#175,
as in RINF Atlas): the ETCS level and the ETCS system compatibility (`rr:allOf "etcs"`), so ETCS
is an alternative to class B only when both match; GSM-R voice and data (`rr:allOf "gsmr"`)
against class B radio (`rr:anyOf "radio"`). A rule the train has no value for is left out of its
alternative. In TripleTrail the group's rule passes on any member, which is more lenient: the
Reporter gives the exact level.

TripleTrail cannot take the best of two rules, so the network build adds one rule per group to
every rules graph (`network/tiers.py`), with `sh:hasValue` over `sh:alternativePath` of the
group's paths, and the train profile writes the values of all the group's rules at
`rr:<group>`, a train without ETCS its levels N, 0 and NTC too. Two cases differ from the
evaluator:
- A track with another ETCS level and no class B value is unknown to the evaluator but left out
  by TripleTrail (no value of the train on either path).
- A track with level 0 and another class B system fails a train without ETCS in the evaluator,
  but TripleTrail routes it (level 0 is among the train's values).

`rr:noneFrom rule:energySupplySystem` (contact line type, regenerative brake, pantograph head, contact wire heights, maximum train current) names the rule whose
`compat:noneValue` says the system is absent: a track without a value that states that none value
on that rule's path ("not electrified") makes the rule not applicable, with the reason in
`rr:missingReason` ("No contact line, so the rule does not apply"), whatever the train
(#142). A track that says nothing there is unknown, as missing data is. Only the planner's
evaluator reads it.

A track states "not electrified" in one of four ways, each read as the power supply's none
value through `rr:impliedValue` (rinf-atlas#155): the contact line type "Not electrified"
(`contact-line-systems/40`), `era:notApplicable era:energySupplySystem` or
`era:notApplicable era:contactLineSystem` on the track, or `era:notApplicable
era:contactLineSystemType` on its contact line. A contact line of another type without a
voltage, and `era:notYetAvailable`, stay unknown. The contact line type rule leaves "Not
electrified" to the power supply (`rr:unknownValue`), so one track does not fail twice.

### Estimates

`rr:estimateWithout rule:massPerMetre` on the axle load rule names a rule whose vehicle value the
rule needs to be more than an estimate. EN 15528 places a vehicle in a line category by its axle
load, its mass per metre and its axle spacing, and does not apply to axle load alone
(rinf-atlas#166). When the train has an axle load and no mass per metre, a pass or a failure of
the axle load rule ends with `rr:estimateNote`. `/api/meta` gives both as `estimate_without` and
`estimate_note`, so the vehicle editor can warn while the values are entered. Only the planner
reads them; the network build does not change.

### Linked features

`rule:fireCategory` compares the train with the track's tunnels, not with the track itself.
`rr:linked [ rr:path ; rr:featureClass era:Tunnel ; rr:valuePath era:rollingStockFireCategory ]`
names the features (the track's parts, `era:isPartOf` or `era:hasPart`, of class
`era:Tunnel`) and the value read on each, or its `rr:impliedValue` (a tunnel that declares the
parameter not applicable counts as `rsf:30`, no category required). A track without a tunnel
passes. `compat:edgePath` is the same path followed by the value path, so TripleTrail compares
the same values; it cannot tell a tunnel from another part of the track, which matters only if
another part ever carries a fire category.

### Inputs

`rule:maxSpeed a rr:Input` is a train characteristic that is not checked on its own: the train's
maximum speed (km/h), the lowest of its vehicles' (`rr:combineBy rr:Min`) or entered for the
train. The `compat:selectBy` sub-rules of `lineCategory`, `axleLoad` and `massPerMetre` name it
with `rr:key "maxSpeed"`, so only the load capabilities at a speed of at least the train's
apply (a capability without a speed applies at any speed). Without a maximum speed every load
capability applies. These sub-rules, and that of `raisedPantographs`, carry `rr:capPath
era:maximumPermittedSpeed`: the speed they select by is the lower of the train's and the
track's, since a train never runs faster than the track allows (as RINF Atlas does). Only the
planner's evaluator caps; the TripleTrail rule graphs leave capped `compat:selectBy` sub-rules
out, so the filter compares every record and lets a track pass that the evaluator then checks.
When no record applies at that speed but a record at a lower speed allows the train, RINF permits
the load up to that speed: the rule fails as Operational (level C), with the message "Compatible
up to X km/h.", `passes_with` `speed_at_most` X and the mitigation `replan_train` (architect,
#383). With no record that allows the train at any speed it fails as the rule's category says.
A record at the train's speed that does not allow it stays a fail of the rule's own category.
An input is not a `compat:Rule`, so TripleTrail does not compile it; the vehicle profile writes
its value under its `compat:vehiclePath` for the sub-rules to read. `rule:pantographSpacing` is an input too: the shortest distance between raised
pantographs (m), within a unit or between the centres of units with one raised each
(`rr:combineBy rr:PantographSpacing`).

A rule over records has one `compat:field` without an `rr:key`: it reads the rule's own train
value. Other fields name an input with `rr:key`. `raisedPantographs` compares the number of
raised pantographs with each row of the track's table (`era:raisedPantographsNumber`, at least
the train's) and the spacing input with its distance (`era:raisedPantographsDistance`, at most
the train's), for the rows at the train's speed or above (`era:raisedPantographsSpeed`). One row
must allow the train. Without the train's speed every row applies, as TripleTrail does; RINF
Atlas then needs every row to allow it. An input is not a `compat:Rule`, so TripleTrail does not compile it; the
vehicle profile writes its value under its `compat:vehiclePath` for the sub-rules to read.

### Freight train length and the service input

`era:maxPermittedTrainLength` is the TEN-T limit for freight trains without special permission
(Regulation (EU) 2024/1679), a planning limit that RINF requires on the TEN-T freight network
only (rinf-atlas#161, architect). `rule:trainLength` therefore says three things more than a
plain comparison:

- `rr:notApplicableWhen [ rr:key "service" ; rr:value rr:PassengerService ]`: the input
  `rule:service` (passenger or freight, entered for the whole train) makes the rule not
  applicable to a passenger train, for the reason `rr:notApplicableReason`. The vehicle profile
  then writes nothing for the rule, so TripleTrail does not filter on it either. An empty
  service keeps the rule: the conservative side. The planner infers nothing; the web may
  pre-fill freight for a train with load groups.
- `rr:notApplicableWhen [ rr:rule rule:lineCategory ]` (axle load, rinf-atlas#166): on a track
  where the line category rule gives pass or fail, axle load is not applicable ("The train's line
  category is checked instead"), since RINF's line category encodes axle load and mass per metre
  together. Where the line category gives unknown or is not checked, axle load applies. The
  profile writes nothing for axle load when the train has a line category, so the filter stays
  permissive and the Reporter gives the exact result.
- `rr:whenMissing rr:NotApplicable`: a track without the value publishes no limit, so the rule
  is not applicable there for the reason `rr:missingReason`, not unknown (ADR 0004). Every other
  rule keeps unknown.
- A failure is operational (level C) and suggests `rr:SpecialPermission`: the train needs a
  special permission from the infrastructure manager.

The usable length of platforms and sidings, TSI OPE Appendix D1's own check, is #105.

### Braking distance

`rule:brakingDeceleration` takes the train's mean braking deceleration *a* (m/s², entered for
the whole train) and estimates its braking distance v·t + v²/2a′ (v in m/s). *v* is the lower of
the track's line speed (`rr:speedPath era:maximumPermittedSpeed`, its highest value) and the
train's maximum speed (`rr:speedFrom rule:maxSpeed`), or whichever of the two is known. *t* is
the brake response time, during which the train keeps its speed: the input `brakeResponseTime`
(`rr:responseFrom`, entered for the whole train), else 2 s (`rr:responseDefault`), the low end
for passenger brakes. *a′* is *a* less g·i/1000 for *i* the steepest gradient in the track's
gradient profile (`rr:gradientPath era:gradientProfile`, RINF 1.1.1.1.3.6, mm/m). A track does
not say which way a train runs over it, so the steepest gradient of either sign counts. The
distance must not exceed the track's `era:maximumBrakingDistance`. The result is unknown when the
track has no maximum braking distance or when neither speed is known. A pass where the
infrastructure manager publishes more braking requirements is unknown too, as a specific check
(below).

It stays an estimate (rinf-atlas#164). A pass reads "compatible on this estimate" with the
computed distance. A failure names the speed at which the train would meet the distance, since
the usual answer is a lower speed.

**Declared stopping distance (#316).** When the train has a declared emergency stopping distance
*D* (the input `emergencyStoppingDistance`, `rr:declaredFrom`) and a maximum speed *V*, the rule
uses it instead of the mean deceleration. ERATV 4.7.5 declares *D* per load condition from the
vehicle type's maximum design speed (TSI LOC&PAS 4.2.4.5.2): one point, not a curve. The train
runs at *v* (the lower of line speed and *V*), so the architect's rule (PR 347) is to compare at
matching speeds and never to claim a fail that is not proven:

- No gradient, *v* = *V*: *D* decides, pass or fail ("Declared emergency stopping distance from
  *V* km/h: *D* m").
- No gradient, *v* < *V*: the train stops sooner than *D*, so *D* within the track's distance
  passes. Over it, the result is unknown, and the finding says that no distance is declared for
  that speed.
- On a gradient *D* (declared on the level) says nothing directly. The deceleration that gives
  *D* after the response time (*D* = *V*·t + *V*²/2a), less g·i/1000, gives an estimate that can
  pass ("compatible on this estimate"); otherwise unknown.
- Without *V* the declared distance says nothing, so the mean deceleration counts. With neither,
  the rule is not checked.

RINF's maximum braking distance goes with the emergency brake, as the TSIs assess it. The
maximum service brake's distance (4.7.7) is not used (architect).

Combining: each unit brakes itself, so a train counts the longest declared distance of its
vehicles (`rr:combineBy rr:Max`). It counts only when every vehicle declares one (`rr:scope
rr:AllVehicles`). Units in general operation (locomotives, wagons) declare none, so a train with
one of them keeps the estimate from the deceleration, and its finding says "at a mean
deceleration of …". Without a deceleration it is not checked. Wagons rarely declare one, so this
is the usual case for a mixed freight train: it can enter its own stopping distance (below). A
unit with several load conditions should give its longest distance.

**Entered stopping distance (#349).** The operator can enter the train's stopping distance *D*
from their own brake calculation, with the speed *S* it is from (the inputs `stoppingDistance`
and `stoppingDistanceSpeed`, entered for the whole train, `rr:stoppingDistanceFrom` and
`rr:stoppingSpeedFrom`). It comes before the declared distance and the mean deceleration, with
the declared distance's conditions (*S* in place of *V*). It is used only where the train runs at
*S* or slower: where it runs faster the result is unknown. Both values are needed; one alone is a
422. A fail is operational, as the rule is. The finding shows "*D* m from *S* km/h" as the train's
value. The web prefills it from the declared distance when every vehicle has one. Routing names
no standard or formula for the calculation (Mathias: nothing from paid standards in the code), so
there is no braked-weight percentage and no brake position.

`compat:` cannot compute a distance, so only the planner's evaluator reads `rr:brakingDistance`:
the train profile writes nothing for the rule and TripleTrail does not filter on it. A route
can therefore run over a track whose braking distance is too short; the plan then shows the
failure as a finding.

### Specific checks

`rr:checkPath` names track values that ask for a specific check even when the train fits
(rinf-atlas#162, architect). Where the track has a value there that is not an `rr:checkIgnore`,
a pass becomes unknown (level B) with the mitigation `specific_check` and the rule's
`rr:checkMessage` ("Specific check needed: …", `{check}` the values found). A failure stays a
failure. Only the evaluator reads it: TripleTrail lets such tracks pass. The mitigation tells the
web that this unknown is not missing data.

| Rule | Check paths | Ignored | PROD (2026-12-05) |
|---|---|---|---|
| `gaugingProfile` | `era:gaugingCheckLocation`, `era:gaugingTransversalDocument` | | ~11.5k running tracks |
| `trainDetectionSystemType` | `era:trainDetectionSystem` / `era:trainDetectionSystemSpecificCheck`, `era:tdsFrenchTrainDetectionSystemLimitation` | specific-checks `NotApplicable`, French limitation `N` | 2.4k + 1.8k train detection systems |
| `lineCategory`, `axleLoad`, `massPerMetre` | `era:structureCheckLocation` | | 4.7k running tracks |
| `brakingDeceleration` | `era:hasAdditionalBrakingInformation` | `false` | |

It replaces `rr:caveatPath`, which only the braking distance had. With it a braking failure on a
track with more braking requirements now stays a failure; before, it was unknown. Left out:
`era:nationalRollingStockFireCategory` (free text), `era:nationalLoadCapability` and
`era:highSpeedLoadModelCompliance`.

### Parity with RINF Atlas

RINF Atlas generates its rules from `rules/rules.ttl` and must give the same result per track,
train and rule (#383). A run on 30 sections of every PROD graph with nine trains (Atlas's
vehicle check against the planner's evaluator) agreed on 50,364 results. The differences that
remain, and why:

| Rule | Atlas | Planner | Why |
|---|---|---|---|
| `lineCategory`, `axleLoad`, `massPerMetre` | not compatible | pass (on one of them) | Atlas needs one line category to allow every filled load rule together; the planner checks each on its own. The track's result is the same, since one of the three fails in both. Accepted as a labelling difference. |
| load rules with no record at the train's speed | "compatible up to X" | Operational fail, `speed_at_most` X | The same result: Atlas shows level C this way. |
| `raisedPantographs` | not checked | checked | Atlas has no facet for the raised pantograph table yet. |

Atlas follows the planner at the 1.0.0 re-pin on: `maxTrainCurrent` on a track without a
contact line (not applicable, because `energySupplySystem` decides), the ETCS class B
alternative (`rr:anyOf`), the specific checks (`rr:checkPath`), and a national gauging
(fails, because it matches only itself, #166). A train detection system
`.../train-detection/N` (not in ERA's list) says nothing in both (`rr:unknownValue`).

### Test cases

`rules/tests/<key>.yaml` lists, per rule, a Turtle track about `<urn:track>` (prefixes `era:`,
`lclc:` and `xsd:` are declared by the loader) and the train's values in `Vehicle.values` units
for each result: `pass`, `fail`, `unknown` (the track has no value) and `not_checked` (the
train has none). `tests/test_cases.py` here, and the planner's evaluator tests, check every rule has the four and that its
messages render; the evaluator (#22) runs them.

## Example

```turtle
rule:energySupplySystem a compat:Rule ;
    rdfs:label "Power supply"@en ;
    rr:key "energySupplySystem" ;
    rr:group "energy" ;
    compat:vehiclePath era:energySupplySystem ;
    compat:edgePath ( era:contactLineSystem era:energySupplySystem ) ;
    compat:constraint sh:hasValue ;
    compat:noneValue <http://data.europa.eu/949/concepts/contact-line-systems/40> ;
    rr:category rr:Technical ; rr:derogable false ;
    rr:scope rr:RaisedPantographs ;
    rr:mitigation rr:TractionChange, rr:OtherRoute ;
    sh:message "The track supplies {edge} and the vehicle expects {vehicle}."@en ;
    rr:messageWhenMissing "RINF has no power supply system for this track."@en .
```

## Checklist for a new or changed rule

1. Add or change it in `rules/rules.ttl` with every annotation above.
2. Run `pytest` (the shapes check the annotations), then vendor the new version into RINF Routing and RINF Atlas.
3. Add its four cases in `rules/tests/<key>.yaml`. RINF Routing's tests run them and add a
   Fixtureland track when it vendors the new version.
4. Note it in `CHANGELOG.md` when users see a different result.
