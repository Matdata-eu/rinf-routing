# Plan exports

Plan detail can take a plan out of the app in three ways (#144). All three are built in the
browser from the plan the planner returned and the journey's train. They hold no driver data.

## Print or save as PDF

"Print or save as PDF" pictures the map with the whole plan, then opens the browser's print
dialog on a sheet laid out for A4. Choose "Save as PDF" there for a PDF. Ctrl+P also prints the
sheet, without waiting for the map picture.

The sheet has:

- the plan's title, the journey, the level and what it means;
- length, running time, countries, handovers, date, environment and data version;
- the map and a bar of the route by level, to scale;
- the train or trains, with their vehicles;
- every finding by segment, worst first: rule, sentence, what would help, elements, both
  values and the vehicles that set the train's value;
- the segments that pass, the datasets and their publication dates, and the page's link.

It always prints in the light colours, whatever the theme.

## CSV

"Download CSV" writes `plan-<rank>-<title>.csv`: UTF-8 with a byte order mark (so Excel reads
accents), comma separated, CRLF lines. One row per finding; a segment without findings gets
one row with result `pass`, so the file covers the whole route.

| Column | Value |
| --- | --- |
| segment | 1-based segment number |
| from_place, to_place | places at the segment's ends |
| from_km, to_km | kilometres from the start |
| country, infrastructure_manager | |
| network | micro topology, sections of line, border links or connectors |
| segment_level | A to E |
| rule_key, rule | the rule's key and name |
| result | pass, fail, unknown or not_checked |
| finding_level | the level this finding sets on its own |
| category, derogable | technical or operational; yes or no |
| infrastructure_value, train_value | both values, as the planner words them |
| set_by | the vehicles that set the train's value, `; ` between them, or `whole train` |
| message | the finding as a sentence |
| elements | IRIs of the tracks or sections concerned, space separated |

A text cell that starts with `=`, `+`, `-`, `@`, a tab or a carriage return gets a leading `'`,
so a spreadsheet does not run it as a formula. Numbers are written as numbers.

## GeoJSON

"Download GeoJSON" writes `plan-<rank>-<title>.geojson`: a FeatureCollection (RFC 7946, WGS 84
longitude and latitude, 6 decimals) with one LineString per segment. Its properties are `plan`,
`segment`, `name`, `level`, `from_place`, `to_place`, `from_km`, `to_km`, `country`,
`infrastructure_manager`, `network`, `train`, `findings` (the count) and `rules` (the keys of
its findings, space separated). Style it by `level` in QGIS or another GIS.
