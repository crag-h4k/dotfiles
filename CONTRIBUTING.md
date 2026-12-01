# Contributing

This is a personal workstation repo, not a standards committee. The rules are
here so the next change is easy to review and Release Please does not stare at
an unparseable squash commit and quietly wander off.

Read [Principles](docs/principles.md) first. It says what belongs in this repo,
which defaults it imposes, and the checklist a change gets judged against.

## Agent guidance

Start with [AGENTS.md](AGENTS.md) and read the child contracts for the files being
changed. [Agent guidance](docs/agent-guidance.md) maps the maintenance skill,
workflows, and sanitized decisions. Update affected docs and guidance when
behavior changes. A source-only change does not activate installed harness assets.

## Branches and PRs

Pull requests use [the GitHub template](.github/pull_request_template.md) to
record the change, evidence, deployment status, and known limitations. Fill
its sections for the actual diff; local checks and platform CI are separate.

Start from current `main` and use a worktree. Worktrees live together in one
flat directory, `<root>/<repo>-<slug>`, where `<root>` is
`$DOTFILES_WORKTREES_DIR` (default `$HOME/worktrees`; see
[Worktree and agent directories](docs/operation.md#worktree-and-agent-directories)):

With the `git` component deployed, `git wt --fetch feat/short-description`
does the same thing and prints the new path. By hand:

```sh
git fetch origin
git worktree add -b feat/short-description \
  "${DOTFILES_WORKTREES_DIR:-$HOME/worktrees}/dotfiles-short-description" origin/main
cd "${DOTFILES_WORKTREES_DIR:-$HOME/worktrees}/dotfiles-short-description"
```

A worktree is a normal branch with another checkout. `git status`, `git diff`,
`git add`, `git commit`, and `git push -u origin HEAD` behave exactly as they do
anywhere else.

Branch prefixes map to Conventional Commit PR titles:

| Branch | PR title |
| --- | --- |
| `feat/*` | `feat(scope): description` |
| `fix/*`, `hotfix/*` | `fix(scope): description` |
| `deps/*` | `deps(scope): description` |
| `docs/*` | `docs(scope): description` |
| `chore/*` | `chore(scope): description` |
| `ci/*` | `ci(scope): description` |
| `refactor/*` | `refactor(scope): description` |

Scopes are optional. Breaking changes use `!`, for example
`feat(components)!: replace the component schema`.

CI checks the branch/title pair because GitHub uses the PR title for the squash
commit on `main`. Release Please parses that commit; branch names feed the PR
metadata check.

Release Please and dependency-bot branches are exempt from the branch mapping.

## Editing and applying

For ordinary edits in the main chezmoi source:

```sh
chezmoi edit --apply ~/.zshrc
```

That edits the source file and applies the rendered target in one command. It
keeps the source tree in charge, which is the whole point of using chezmoi.

Inside a feature worktree, edit repository files normally and tell chezmoi to
use that checkout:

```sh
cd "${DOTFILES_WORKTREES_DIR:-$HOME/worktrees}/dotfiles-short-description"
$EDITOR home/dot_zshrc
chezmoi --source "$PWD" diff
chezmoi --source "$PWD" apply
```

The repository-level `.chezmoiroot` redirects chezmoi into `home/`. Do not pass
`home/` as the source yourself or chezmoi will miss the project root and its
special files.

Use a throwaway destination or the deployment tests when a change should not
touch the current host.

## Local commit hooks and tests

Install the same prek version used by CI and register the Git hook in the
checkout where you commit:

```sh
uv tool install prek==0.5.4
prek install --overwrite
```

The overwrite option replaces an existing pre-commit launcher. As described in
[prek's migration guide](https://prek.j178.dev/quickstart/#already-using-pre-commit),
the hook set stays in `.pre-commit-config.yaml`. Linked worktrees share the
repository's hook directory.

Run the smallest relevant test while iterating:

```sh
prek run bats-pr-metadata --all-files
prek run bats-tmux-startup --all-files
shellcheck scripts/validate-pr-metadata.sh
```

The Bats hooks install their pinned runner in prek's isolated Node environment.
They do not require a global `bats` executable. Test subjects such as Zsh, tmux,
and chezmoi still need to be installed for the corresponding suites.

Before review, run every applicable hook against the files changed from `main`,
including staged and unstaged changes:

```sh
python3 scripts/prek-changed.py
```

The commit hook continues to check staged files. CI runs the complete
`prek run --all-files` gate plus separate macOS and Trixie deployment checks.

Pull requests also run native macOS and containerized Debian Trixie
deployments. Both are unattended package-mode installs followed by runtime
smoke tests; there is no button for “a human would probably fix this.”

## Merging and releases

`main` uses squash merges and linear history. Keep the PR title conventional,
then merge only after the required CI and deployment checks pass.

An ordinary merge does not publish a release. Release Please updates its
pending release PR, and a release appears only when that PR is deliberately
merged.

See [Release workflow](docs/releases.md) for SemVer rules, commit overrides, and
the one-time `v1.0.0` release instructions.

## Scope

What the repo manages, and what it leaves alone, is listed in
[Principles](docs/principles.md#scope).

Keep managed host state under `home/`. Project tests, scripts, docs, CI, linter
policy, and vendored authoring inputs stay outside the managed source root.

There is intentionally no license attached to this repository.
