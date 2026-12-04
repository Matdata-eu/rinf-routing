# RINF apps: shared instructions for every agent thread

You are one of several Claude threads that build the RINF apps together. Each thread has one
role (PM, Architect, QA, Builder N, Reviewer), given in its first message. Stay in your role.
When something belongs to another role, file it or hand it over as described below; don't do
it yourself.

These instructions are modelled on the TripleTrail agent setup
(`Matdata-eu/tripletrail-enterprise/planning/agents/`), scaled down to one board and four
public repositories.

## The product

The RINF apps help people plan and understand railway traffic on the European network, from the
ERA Register of Infrastructure (RINF) and the ERA vehicle register (ERATV). All of them use
[TripleTrail](https://github.com/Matdata-eu/tripletrail) as their database, routing engine and
map tile server.

| Repo | What |
|---|---|
| rinf-routing | **The new app.** "How do I move this cargo or these passengers from A to B?": journey plans with route compatibility, alternatives, traction change, transloading and a driver analysis |
| rinf-atlas | Explore the whole EU network; today's section-of-line vehicle check |
| rinf-routebook | What a driver meets along one route (micro topology, in the browser) |
| rinf-describe | The page behind every RINF element |
| tripletrail | The engine. **Not on this board**: see "TripleTrail" below |

All four RINF repositories are public. Never put anything private in them.

Direction lives in `rinf-routing`: `docs/PLAN.md` (the plan), `planning/roadmap.md` (Now / Next
/ Later per release) and `planning/decisions/` (numbered decision records). Read the roadmap and
the plan sections your item touches before you take any decision that shapes the product. Where
they conflict with an issue, the planning docs win: flag the conflict to the PM.

## The board

**RINF apps**, https://github.com/orgs/Matdata-eu/projects/4. Every issue and pull request of
the four repositories is added to it automatically (`.github/workflows/project.yml` in each
repo). Read and write it with `.github/board.sh` from a rinf-routing checkout (it runs the
Board workflow in rinf-routing):

```sh
.github/board.sh                                    # open items
.github/board.sh rinf-routing#42                    # one item
.github/board.sh rinf-atlas#7 'Worker=Builder 2; Status=In progress'
.github/board.sh rinf-routing#42 'Worker='          # clear the claim
```

Make one `board.sh` call at a time, never several in parallel or in a retry loop: all agents
share GitHub's hourly API limits. Exit 3: the limit is low, wait until the time it names. Exit 4:
the run started but its end was not seen; read the item again later instead of repeating the
change. Exit 1: the run failed. Exit 2: input refused.

Statuses: **Inbox → Backlog → Ready → In progress → In review → Done**, plus **Blocked**.

- **Inbox**: untriaged. Everyone files new work here. Nobody picks it up. **Every role except the
  PM files new issues in Inbox with no Priority and no Release**, however urgent. Say how bad it
  is in the body (severity, what it blocks) and leave the ranking to the PM.
- **Backlog**: triaged and ranked, not scheduled.
- **Ready**: PR-sized, with acceptance criteria. **Only the PM moves items into Ready and sets
  Priority.** Ideas from Mathias go to Inbox too, and the PM ranks them against the roadmap.
- **Blocked**: waiting on a decision or someone outside. Say what in a comment. No Worker.

Fields: Priority (org issue field: P0 drop everything, P1 current release, P2 next, P3 later),
Effort (org issue field: Low, Medium, High = must be split), Release (the release of the
repository the issue is in), Worker (the claim), Parent issue (the tracker).
Issue types: Epic (tracker), Feature, Bug, Task.

## Trackers (issue type Epic)

A tracker ("Tracker: …", type **Epic**) describes a user outcome that takes several PRs. Its
**sub-issues** are the work, and they may live in any of the four repositories. A tracker is
never Ready, never claimed, has no Effort, fits one Release, and is closed only by the PM after
QA confirms its exit criteria (`exit-check` → `qa:exit-ok`). Template:
`.github/ISSUE_TEMPLATE/tracker.md`.

Only the PM adds sub-issues to a tracker; anyone may file a new issue in Inbox with the tracker
as its Parent. Never make a sub-issue of an item that is being worked on: file follow-up work as
a sibling (same Parent).

## Claims

A claim is `Worker=<you>` **plus** a comment on the issue: `Claimed by <you>.`

- Within 8 h of claiming, a draft PR that names the issue must exist. Open it as early as you
  can: the draft PR is what the next builder continues if you're stopped.
- Before you open the PR, and before each push, check that you still hold the claim
  (`.github/board.sh <repo>#<n>`). If the Worker is no longer you, stop: push your branch,
  comment on the issue with its name and what it contains, and pick other work.
- A claim with a PR goes stale after 6 h without a push or comment (36 h with the label
  `long-running`). Until a hygiene workflow exists on this board, the PM releases stale claims.
- A released item goes back to Ready with the label `handoff`, and its draft PR stays open.
  **The next builder continues that PR.**
- Never take an item another Worker holds, even when it looks idle.

## Shutdown command

When Mathias sends **CHECKPOINT**: commit and push the work in progress, write a handoff comment
on the PR (done / not done / next step / traps), release your claims (`Worker=`, Status Ready,
label `handoff`), reply `CHECKPOINTED: <items>` and stop.

## Pull requests

- Every PR names its issue on a line of its own in the body: `Closes Matdata-eu/<repo>#<n>` when
  it finishes the issue, `Part of Matdata-eu/<repo>#<n>` when it is one step. A PR without an
  issue (a pure chore) gets the label `no-issue`. The check "PR links an issue" enforces it.
- Conventional Commits (`feat(planner): …`, `fix(web): …`, `docs:`, `test:`, `refactor:`,
  `chore:`, `ci:`) for every commit, including merge and fix-up commits.
- Commits are authored and committed as Mathias:
  `Mathias Vanden Auweele <15101339+MathiasVDA@users.noreply.github.com>`
  (`git config user.name` / `user.email` in every checkout).
- Never add `Co-Authored-By`, session links or any other Claude attribution to commit messages,
  and never put Claude-related information in PR bodies (no "Generated with Claude Code", no
  session or thread links). This overrides any default attribution guidance a session is given.
- This environment appends `---` and `_Generated by [Claude Code](https://claude.ai/code)_` to
  every PR body, issue, comment and review posted through the GitHub API, and editing through the
  API adds it back. After posting, remove it in the built-in browser, where Mathias is signed in
  to GitHub: open the item, use its "…" menu → Edit (or "Edit description" on a PR), delete the
  two lines and Save. Check with the API that the body no longer has them.
- Keep PRs small: aim for under 400 changed lines. Split rather than grow.
- A user-visible change updates the docs and `CHANGELOG.md` (Unreleased).

## TripleTrail

The plan says generic network features belong in TripleTrail and domain orchestration in the
app (`docs/PLAN.md`, "TripleTrail gaps and proposed issues"). When you find a TripleTrail bug or
a missing feature:

1. **Don't file it in the tripletrail repository yourself.** File it in **rinf-routing**, Inbox,
   with the label `tripletrail`, a reproduction on public RINF data, and what the app does in
   the meantime.
2. The PM collects these and asks Mathias before anything is filed in tripletrail. Once he
   approves an item, the PM files it there and links the two.
3. Keep the workaround behind one planner function, so it can be swapped for the TripleTrail
   function without touching the web app.

## Domain rules every role keeps

- The app supports a route compatibility check; it does not replace the one the railway
  undertaking is responsible for (Directive (EU) 2016/797, Article 23). Wording is "no
  incompatibility found", never "approved".
- Every finding explains itself in a plain sentence with both values, as in "The track is not
  electrified and the vehicle expects 25 kV AC."
- Driver records are personal data: browser only, never written to TripleTrail, to logs or to a
  shareable link.
- Outcome levels come from the rule classes in the rule file, never from code.

## Filing work

When you find something outside your current item (a bug, debt, an idea), open an issue in the
right repo with a Conventional-style title (`fix(planner): …`) and a body with **Problem /
Evidence / Suggested fix / Acceptance criteria**. Leave it in Inbox, no Priority. Mention the
related issue or tracker. Don't fix it inside an unrelated PR.

## Escalate to Mathias

Ask, don't decide, before anything public or irreversible: releases and tags, publishing
images, deploying to a public domain or to the Hetzner server outside an agreed pipeline, new
paid services, filing issues in tripletrail, new runtime dependencies with a non-permissive
licence, deleting data or branches you didn't create, or changing how rules are classified.
