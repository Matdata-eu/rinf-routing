# Plan exports

Plan detail can take a plan out of the app in three ways (#144). All three are built in the
browser from the plan the planner returned and the journey's train. They hold no driver data.

CSV and GeoJSON are data for other tools, so they do not follow the language of the screens
(#278): column names, property names and values are stable codes in English, the same in every
language. Text that comes from the planner or RINF (rule names, messages, values, place names)
is written as the planner sent it. Only the print view is in the language of the screens.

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
| network | `micro` (micro topology), `sol` (sections of line), `border` or `connector` |
| segment_level | A to E |
| rule_key, rule | the rule's key and name |
| result | pass, fail, unknown or not_checked |
| finding_level | the level this finding sets on its own |
| category, derogable | technical or operational; yes or no |
| infrastructure_value, train_value | both values, as the planner words them |
| set_by | the vehicles that set the train's value, `; ` between them, or `whole train` |
| message | the finding as a sentence, as the planner words it; empty on a `pass` row |
| elements | IRIs of the tracks or sections concerned, space separated |

A text cell that starts with `=`, `+`, `-`, `@`, a tab or a carriage return gets a leading `'`,
so a spreadsheet does not run it as a formula. Numbers are written as numbers.

## GeoJSON

"Download GeoJSON" writes `plan-<rank>-<title>.geojson`: a FeatureCollection (RFC 7946, WGS 84
longitude and latitude, 6 decimals) with one LineString per segment. Its properties are `plan`,
`segment`, `name` (`From – To`, or `segment N`), `level`, `from_place`, `to_place`, `from_km`, `to_km`, `country`,
`infrastructure_manager`, `network` (the same codes as the CSV), `train`, `findings` (the count) and `rules` (the keys of
its findings, space separated). Style it by `level` in QGIS or another GIS.

## Compare trains CSV

"Download CSV" on Compare trains writes `train-comparison.csv` in the same format: a column per
train (headed by the train's name), a row per rule that differs (`rule_key`, `rule`, then each
train's result: `pass`, `fail`, `unknown`, `not_checked` or `not_applicable`). Two rows come
first: `best_plan_level` (A to E, empty when there is no route) and `best_plan_length_km`.
