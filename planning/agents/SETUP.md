# RINF apps agent setup

What exists, what Mathias does once, and how each thread starts.

## Board

[RINF apps](https://github.com/orgs/Matdata-eu/projects/4) (project 4). Statuses Inbox → Backlog
→ Ready → In progress → In review → Done, plus Blocked. Fields: Priority and Effort (org issue
fields, shared with TripleTrail), Release (0.1.0 … 1.3.0), Worker (Mathias, Builder 1–5).
The board README is `planning/board-README.md`.

## Once, by Mathias

1. **`PROJECT_TOKEN`** as a repository secret in rinf-routing, rinf-atlas, rinf-routebook and
   rinf-describe: a fine-grained token, resource owner Matdata-eu, organisation permission
   "Projects: Read and write", repository permissions "Issues: Read" and "Pull requests: Read"
   on the four repos. The TripleTrail token works if its repository list includes these four.
   Then run Actions → Project → Run workflow once per repo to add existing issues.
2. **Worker options:** add `Reviewer`, `QA` and `Architect` to the Worker field (Reviewer
   claims a PR while reviewing).
3. **Unused fields:** Size, Estimate and Iteration are not used by the process; delete or hide
   them.
4. **Built-in workflows:** turn on *Item closed* and *Pull request merged* → Done, and *Item
   added* → Inbox (already on for Status).
5. **Ruleset on main** in rinf-routing with the required check `PR links an issue` (and the
   CI checks once the scaffold adds them).

## Threads

| Role | File | Runs |
|---|---|---|
| Shared rules | `00-project-instructions.md` | Read by every thread |
| PM | `01-pm.md` | Persistent thread; morning and evening runs |
| Builder 1–3 | `02-builder.md` | Persistent threads |
| Reviewer | `03-reviewer.md` | Persistent thread, takes all PRs |
| QA | `04-qa.md` | Nightly once there is a running build |
| Architect | `05-architect.md` | Phase 0 now; then daily design check and weekly sweep |

First message of a thread: `You are <role>. Read planning/agents/00-project-instructions.md and
planning/agents/<file> in Matdata-eu/rinf-routing and follow them.`

## Labels (in all four repos)

`handoff`, `long-running`, `review:changes`, `review:approved`, `no-issue`, `needs-pm`,
`needs-design`, `qa:failed`, `exit-check`, `qa:exit-ok`, `tripletrail`.
