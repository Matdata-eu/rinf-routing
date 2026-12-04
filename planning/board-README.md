# RINF apps

One board for all work on the RINF apps: tools that help people plan and understand railway
traffic on the European network, built on the ERA registers RINF and ERATV, with
[TripleTrail](https://github.com/Matdata-eu/tripletrail) as database, routing engine and map
tile server.

## What is tracked here

| Repo | What |
| --- | --- |
| rinf-routing | Journey planning from A to B with route compatibility, alternatives, traction change, transloading and driver analysis (the current focus) |
| rinf-atlas | Explore the whole EU network; the section-of-line vehicle check |
| rinf-routebook | What a driver meets along one route |
| rinf-describe | The page behind every RINF element |

New issues and pull requests in these repos are added automatically and start in **Inbox**.
TripleTrail's own work is on the TripleTrail board; gaps found here are filed in rinf-routing
with the label `tripletrail` first.

Plan and direction: [docs/PLAN.md](https://github.com/Matdata-eu/rinf-routing/blob/main/docs/PLAN.md),
[planning/roadmap.md](https://github.com/Matdata-eu/rinf-routing/blob/main/planning/roadmap.md).

## How an item moves

Inbox -> Backlog -> Ready -> In progress -> In review -> Done   (and Blocked)

- **Inbox**: new, not triaged. Anyone (people, builders, QA) files here. Never pick these up.
- **Backlog**: triaged by the PM: has Priority, Effort and Release, but not scheduled yet.
- **Ready**: PR-sized (Effort Low/Medium), acceptance criteria written, free to pick up.
  Only the PM moves items into Ready.
- **In progress**: claimed: `Worker` set and a claim comment on the issue. A claim is released
  after 8 h without a draft PR or 6 h without activity (36 h with `long-running`).
- **In review**: a PR that says `Closes Matdata-eu/<repo>#<n>` (or `Part of …`) is open.
- **Done**: merged or closed (automatic).
- **Blocked**: waiting on a decision or someone outside; say what in a comment. Blocked items
  have no Worker.

## Fields
- **Priority** (issue field): P0 drop everything (at most 2), P1 current release, P2 next
  release, P3 later.
- **Effort** (issue field): Low (< half a day of agent work), Medium (one PR), High (needs
  splitting; never Ready).
- **Release**: the release of the item's repository it ships in (0.1.0 … 1.3.0).
- **Worker**: who has claimed it (Mathias, Builder 1–5, Reviewer). This is the claim, not
  Assignees.
- **Parent issue**: the tracker it belongs to.

## Trackers
A tracker (issue type **Epic**, title "Tracker: …") is a user outcome that takes several pull
requests. Its sub-issues are the work, in any of the four repos. A tracker is never Ready and
never has a Worker; it fits one Release. When all its sub-issues are closed, it gets
`exit-check`, QA checks its exit criteria, and the PM closes it.

## Rules

- Pick the highest Priority item in Ready that has no Worker.
- Every pull request names its issue (`Closes …` or `Part of …`), or carries `no-issue`.
- All four repos are public: never name customers or post data under NDA.
- Agent roles and rules: [planning/agents/](https://github.com/Matdata-eu/rinf-routing/tree/main/planning/agents).
