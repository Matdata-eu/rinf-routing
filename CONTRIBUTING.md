# Contributing

1. Pick an item in **Ready** on the [RINF apps board](https://github.com/orgs/Matdata-eu/projects/4)
   that has no Worker, and claim it (`.github/board.sh <repo>#<n> 'Worker=<you>; Status=In progress'`
   and a comment `Claimed by <you>.`).
2. Branch, and open a draft pull request early. Its body names the issue on a line of its own:
   `Closes Matdata-eu/<repo>#<n>`, or `Part of Matdata-eu/<repo>#<n>` for one step.
3. Conventional Commits: `feat(planner): …`, `fix(web): …`, `docs: …`, `test: …`, `chore: …`.
   Agents commit as Mathias and add no Co-Authored-By or other attribution (see
   `planning/agents/00-project-instructions.md`).
4. Keep pull requests under about 400 changed lines.
5. A user-visible change updates the docs and `CHANGELOG.md` (Unreleased).

## Checks

The repository scaffold (the first tracker of release 0.1.0) adds the commands to run before a
pull request is marked ready. Until then there is no code to check.

## TripleTrail

Found a TripleTrail bug or a missing feature? File it here with the label `tripletrail` and a
reproduction on public RINF data. It is filed in the TripleTrail repository after review.
