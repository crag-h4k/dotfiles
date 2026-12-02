---
name: dotfiles-compat
description: Check whether a new upstream release, OpenCode V2 first, breaks or changes anything in this dotfiles repository or its live install, then fix what needs fixing. Use for "will version X break my setup", "what changed since X", post-upgrade audits, SDK or plugin peer bumps, and stale-doc sweeps after an upstream change. Reports findings first; every change needs its own approval.
---

# Compatibility updates

A child of `chezmoi-dotfiles`. Load that skill first for the checkout, worktree,
validation gate, and approval rules. This one adds the upstream-facing work: what
to look up, what to query, what to run, and what counts as verified.

Read `references/opencode.md` for OpenCode V2 (source name
`references/readonly_opencode.md`) and `references/upstreams.md` (source
`references/readonly_upstreams.md`) for the other pinned upstreams. The commands
live there; this file holds the rules and the order.

## Rules

- Diagnose first. The deliverable is a report with a verdict per surface, each
  labeled VERIFIED (you ran or read it this session) or UNVERIFIED (inferred, or
  out of reach). Say "nothing breaks" only about surfaces you list as checked, and
  list the ones you skipped.
- Read every version from its own source. The installed CLI, the running
  background service, the plugin runtime, each package plugin, and the dotfiles
  pins can all differ. After an in-place upgrade the service keeps its old
  version until it restarts.
- A hook that can skip is not proof. A "Passed" from a test that needs an
  optional module may mean it skipped. Confirm the real check ran.
- Reading, probing, and scratch runs need no approval. Installing packages,
  restarting the shared service, editing live config, Git writes, pushes, and PRs
  each need their own approval through the host's blocking question tool.
  Approval for one does not cover the next. In a YOLO session the global
  instructions drop only the Git and Terraform confirmations; installs, service
  restarts, and live config edits still need an explicit go-ahead, and a mode
  switch does not widen the task.
- Keep two kinds of change apart: a machine-local fix (live config, after a dated
  backup) and a repository fix (source, tests, docs, in a worktree from current
  `main`). Do not bundle them into one approval.
- Do not print or edit `.npmrc`, authentication or service files, or the values
  in private overlays. A host may deny reads of them; report that you could not
  inspect them and name the line or setting the user has to check.
- Keep scratch work and installed test tools in the agent workspace
  (`$DOTFILES_AGENTS_DIR`, under `scratch/` and `tools/`), not a system temp
  directory. Check `PATH` before proposing an install, and ask first.

## Pick the mode

- Post-upgrade audit: the release is installed. Establish what is actually
  running, then check each surface.
- Pre-upgrade lookahead: the release is published but not installed. Read the
  notes and the diff, then trial it in isolation: a scratch npm prefix and scratch
  `XDG_DATA_HOME`, `XDG_CACHE_HOME`, and `XDG_STATE_HOME`, so it cannot touch the
  live database, caches, or service.
- Regression report: reproduce on an isolated standalone run before blaming the
  release. Some "upgrade regressions" were plugin logic that only showed with many
  open tabs.

## Procedure

1. Baseline: versions, running service, runtime tree, plugin list, dotfiles
   revision, log position, backups.
2. Release intelligence: changelog, release notes, compare between tags, docs
   pages, live schemas, peer ranges, the upstream issues the repo already tracks,
   package plugin metadata.
3. Surface inventory: map each upstream change to the dotfiles surface it can
   touch, or mark it irrelevant with a reason.
4. Static checks: schema validation, strict type-check, presence of the imports,
   events, and slots the plugins use, removed or renamed names.
5. Repository tests: the focused hooks for what changed, the real-module theme
   test, the wrapper tests, then the full gate.
6. Runtime checks: service and plugin load, log scan since the baseline, isolated
   TUI smoke test, notifier.
7. Dependencies: runtime tree audit, plugin auto-update exposure, orphaned
   package files.
8. Adoption review: which new features replace custom code here, and which
   documented decisions the release contradicts. Recommend; do not implement
   unasked.
9. Change: classify findings, fix machine-local and repository issues separately,
   and update the docs and the decisions reference in the same change.
10. Report and record.

## Report

Lead with the verdict. Then, in order: what changed upstream that touches this
stack; checked and fine; affects you; not checked, with the reason; changes made
versus changes proposed; one recommended next action. Record the outcome (release,
dotfiles revision, what was verified) in the user's memory store when one is
connected, so the next check can compare against it.
