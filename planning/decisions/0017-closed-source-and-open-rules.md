# 0017. Closed source, with the rules and vocabulary kept open

- Status: Accepted (option A, Mathias, 2026-12-05)
- Date: 2026-12-05
- Supersedes: the open-source assumptions in `docs/PLAN.md`, ADR 0004 ("rules stay open") and
  ADR 0005 (rules as data), as far as publication is concerned. The technical content of those
  ADRs is unchanged.
- Tracker: #420 (#421 licence, #422 CI, #361 demo, #81 w3id, #440 public rules repository)

## Context
Mathias decided on 2026-12-05 that RINF Routing becomes closed source. The repository goes
private, and a limited public demo stays for evaluation only. Until now the plan assumed an open
repository, and three things depend on that:

1. **RINF Atlas reads our rules.** Since rinf-atlas#176, Atlas vendors a pinned copy of
   `rules/rules.ttl` with `scripts/sync-rules.sh`, which fetches it from this repository. A
   private repository breaks that fetch. Atlas is public and stays public.
2. **IRIs we mint.** The vocabulary (`http://w3id.org/rinf-routing/ns#`), the rule IRIs
   (`…/rules#`) and graph names (`…/graph/…`) live on w3id.org, and #81 would make them resolve.
   An IRI that resolves to nothing public is still valid, but it no longer explains itself.
3. **The rules are domain knowledge, not product code.** They state how RINF and ERATV values
   relate. Since 2026-12-05 they contain nothing from paid standards. The planner, the search,
   the report, the web app and the deployment are the product.

Git history up to the switch was published under MIT. Copies made before the switch keep that
licence, so this decision protects new work only.

## Options

### A. Open rules, closed product (recommended)
- A small **public** repository, `Matdata-eu/rinf-routing-rules`, holds
  `rules.ttl`, `ontology/rr.ttl`, the rule test cases (`rules/cases/`), a README, and a
  licence for data (CC BY 4.0 suggested). It has its own tags.
- RINF Routing (private) and RINF Atlas (public) both vendor a pinned tag of that repository,
  so neither reads the other. The evaluator, the profile writer and the tier generator stay in
  the private planner. Atlas keeps its own SQL compiler.
- Rule changes are made in the public repository by PR, then re-pinned in both apps. CI in the
  public repository only parses and runs the rule cases against a small reference evaluator, or
  just parses if we don't want any evaluator public. Running the cases is the better check.
- **w3id:** `ns#` and `rules#` redirect to the public repository's GitHub Pages (Turtle and
  HTML), as #81 planned. `graph/…` names are internal: they need no redirect and may stay
  unresolved. The namespace keeps `rinf-routing` even if the product gets a new name, because
  IRIs must not change.
- Cost: one more repository, and a two-step change for rule edits.
- Gains: Atlas keeps working and stays fully public. The rules can be cited and reused, which
  suits ERA and the IM audience. The IRIs resolve.

### B. Everything closed
- All of it goes private. Atlas keeps its last vendored copy of `rules.ttl`, frozen at the
  switch, and from then on either evolves its own fork of the rules or receives copies by hand.
- **w3id:** #81 is closed. The existing IRIs stay as plain identifiers. To avoid suggesting a
  public vocabulary, new terms could move to a Matdata namespace, but renaming means migrating
  saved data, so we keep the existing ones.
- Cost: the two apps drift apart, and the parity work (#383) stops paying off. Atlas can't
  follow rule fixes without manual copying, and Atlas's public code then holds a snapshot of
  the closed rules anyway.

## Decision
Option A. The public repository is `Matdata-eu/rinf-routing-rules` (#440), created by Mathias.
Option B is rejected.

## Consequences (A)
- New public repository with rules, vocabulary, cases and a data licence. rinf-routing's
  `rules/` and `ontology/` become a vendored copy, with the same `sync-rules.sh` pattern as
  Atlas.
- rinf-atlas#176's sync script points at the public repository. Nothing else in Atlas changes.
- #81 goes ahead against the public repository once Mathias approves the w3id PR.
- `docs/architecture.md` and ADR 0005 get a note that the rules live in their own repository.
- **TripleTrail issues:** TripleTrail is public. Issues we file there stay generic (they always
  should have) and never describe the planner's internals or the demo's limits.
- **CI minutes:** the nightly staging run uses about 20 hosted minutes per run (around 600 a
  month). Move it to the NUC runner with the rest (#422), or make it weekly.
- **The shared demo TripleTrail (#361):** RINF Routing reuses Atlas's `prod`/`uat` datasets
  (same worker) and adds only `net-prod`, `net-uat` and `routing`. Network rebuilds write only
  to `net-*`, which doesn't affect Atlas's tiles. Check whether TripleTrail's vehicle-filter
  cache drop on write is per dataset or server-wide before sharing.
