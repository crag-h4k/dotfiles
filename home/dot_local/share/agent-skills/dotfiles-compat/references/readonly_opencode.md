# OpenCode V2 compatibility checklist

Distilled from compatibility checks of OpenCode V2 2.2.5 (2026-11-04), 2.3.0
(2026-11-16), and 2.4.1 (2026-11-24). Resolve the checkout through
`chezmoi-dotfiles` first. Commands run from its root unless a `cd` says
otherwise. `<old>` is the version last checked, `<new>` the one under test.

Commands marked "needs approval" install, restart, or write. Everything else is
read-only.

## 1. Baseline

Record these before changing anything, so the report can say what moved.

```sh
opencode2 --version                       # the client binary
opencode2 api get /api/info               # the running service: version, pid
opencode2 debug paths                     # data, config, cache, state, log
npm view @opencode/cli dist-tags --json
npm view @opencode/cli time --json | rg '"<major>\.<minor>\.'
```

The client and the service can differ. An in-place upgrade replaces the binary,
but the background service keeps running the old release until it restarts, and
the service is what loads config and plugins. A mismatch is a finding. Restarting
it needs approval (see Gotchas).

The plugin runtime lives beside the config. `sync-runtime.sh` aligns it with the
CLI at launch, so a mismatch means the launch sync did not run or failed.

```sh
cd ~/.config/opencode
for p in @opencode/plugin @opentui/core @opentui/solid solid-js; do
  printf '%s ' "$p"; node -p "require('./node_modules/$p/package.json').version"
done
```

Then the plugin set, the dotfiles state, and a log position:

```sh
cd ~ && opencode2 plugin list && opencode2 plugin check
git -C <checkout> status --short --branch && git -C <checkout> log --oneline -1
tail -n 1 ~/.local/share/opencode/log/opencode.log      # note the timestamp
```

Run `plugin list` from `$HOME`. It asks the running service, and earlier builds
listed nothing from a project directory. Before any live edit, copy each file
about to change to `<name>.bak-<date>` beside it with `cp -p`.

## 2. Release intelligence

Load the built-in `opencode` skill first. It names the canonical docs pages and
the V2 version policy. Then read primary sources, not memory:

- Changelog: `https://opencode.ai/changelog` (fetch with `Accept: text/markdown`).
  Read every entry after `<old>` up to `<new>`. Keep terminal and core items,
  and skip the desktop-app ones.
- Docs for each surface you use: `https://opencode.ai/docs/llms.txt` indexes
  them. The ones that mattered: `docs/cli/config` (cli.json settings),
  `docs/cli/keybinds`, `docs/config`, `docs/mcp-servers`, `docs/permissions`,
  `docs/build/plugins`, `docs/build/plugins/cli`, `docs/migrate-v1`.
- Live schemas: `https://opencode.ai/v2/cli.json` for `cli.json` and
  `https://opencode.ai/v2/config.json` for `opencode.jsonc` (the root
  `config.json` serves the same V2 document; a root `cli.json` does not exist).
- OpenTUI release notes: `https://opentui.com/docs/releases`. A new SDK can raise
  or lower the OpenTUI floor (2.4.0 raised it to 0.9.4, 2.4.1 relaxed it to
  0.8.0).

GitHub queries, read-only, any authenticated account works on the public repo:

```sh
gh release list -R anomalyco/opencode --limit 20
gh release view v<new> -R anomalyco/opencode --json body --jq .body
gh api --paginate 'repos/anomalyco/opencode/compare/v<old>...v<new>?per_page=100' \
  --jq '.commits[].commit.message | split("\n")[0]' \
  | rg '\((tui|cli|plugin|core|config|sdk)\)|!:'
```

The compare call caps a page at 250 commits, so keep `--paginate` for ranges
that span several releases. The filter keeps scoped and breaking commits; read
the unfiltered list too when the release notes are thin.

Re-check every upstream issue or PR the repo docs, a decision row, or an open
draft cites. States change within weeks: one item cited as open on 2026-11-04 was
closed by 2026-11-19.

```sh
gh issue view <n> -R anomalyco/opencode --json number,title,state,stateReason,updatedAt
gh search issues --repo anomalyco/opencode "<terms>" --json number,title,state,updatedAt
```

Package plugins and peers:

```sh
for p in opencode-pillbox-statusline opencode-sidequest @openviking/opencode-plugin; do
  npm view "$p" version dist-tags maintainers peerDependencies time.modified --json
done
npm view @opencode/plugin@<new> peerDependencies --json
```

The plugin list is a convenience. The registrations are between the
`dotfiles:plugins` markers in `home/dot_config/opencode/modify_opencode.jsonc.tmpl`;
read them rather than trusting this list.

## 3. Surface inventory

For each upstream change, name the surface it can touch or say why none.

| Surface | Source | Breaks when | Probe |
| --- | --- | --- | --- |
| Install and wrapper | `scripts/install-opencode2.sh`, `home/dot_local/bin/executable_opencode2` | updater path, `--version` and `--help` probes, `TMPDIR` or npm environment | `bats-notify` hook (holds `tests/test_opencode2_wrapper.bats`) |
| Plugin runtime | `home/dot_config/opencode/executable_sync-runtime.sh`, `npm-candidate.sh` | SDK peer ranges, OpenTUI or Solid floors, how the host injects runtime modules | section 1 versions; `dist/runtime-modules.js` in `@opencode/plugin` |
| Server config | `modify_opencode.jsonc.tmpl` | removed, renamed, or deprecated keys; permission or MCP shape | section 4.1; `opencode2 debug config` |
| CLI config | `modify_private_cli.json.tmpl` | keybind ids, `tabs.*`, `attention.*`, `leader` | section 4.1 and 4.3 |
| Local plugins | `home/dot_config/opencode/{plugin,plugins,v2-plugins}` | SDK types, events, footer slots, command fields, tool schemas | sections 4.2 and 4.3, then 5 |
| Package plugins | pins in the server config | auto-update, compiled `dist`, peers | `plugin check`; load lines in the log |
| Agents and modes | `home/dot_config/opencode/agents`, `plugins/session-workflow` | frontmatter fields added, removed, or renamed (2.4.3 added an optional `name`); primary-agent permission shape; mode-switch events | `opencode2 debug agents`; `test-opencode-session-workflow` |
| Notifier | `home/dot_config/notify`, attention-tabs (`alerts.mjs`, sink, ownership) | event names, process-group reaping, tint races, cross-TUI event delivery | event presence (4.3); `bats-notify`; isolated tmux |
| Skills and instructions | `~/.agents/skills`, `AGENTS.md` files | discovery order, `CLAUDE.md` fallback | `rg --files` for `CLAUDE.md` without a sibling `AGENTS.md` in the user's project roots |
| MCP | `mcp` entries in the server config and overlays | protocol negotiation, transport errors | `opencode2 mcp list`; log scan |
| Themes | `home/dot_config/opencode/themes`, `.chezmoidata/opencode-theme.yaml` | token set changes | real-module theme test (section 5) |
| Terminal chain | Ghostty, tmux, iTerm2, Termius | key delivery, glyph width, new default TUI design | only when the notes touch TUI input or rendering; isolated tmux |

## 4. Static checks

### 4.1 Schema

```sh
check-jsonschema --schemafile https://opencode.ai/v2/cli.json ~/.config/opencode/cli.json
```

`cli.json` is plain JSON, so this works as is. `opencode.jsonc` and overlays
carry comments, and `check-jsonschema` parses them only with its JSON5 extra, so
use a JSONC-aware validator or strip comments with a string-aware stripper (a
naive `//` strip breaks URLs). If none is on `PATH`, ask before installing one
under the agent workspace's `tools/`.

Always run a negative control (a copy with an unknown key and a wrong enum value)
to prove the validator can fail. `opencode2 debug config` lists the config
sources it loaded; it does not validate them. Pair the schema run with a log scan
for `unknown`, `invalid`, and `deprecat` after a fresh start.

### 4.2 Strict type-check of the local plugins

Needs approval to install. Use `--ignore-scripts --save-exact`, put it under
`$DOTFILES_AGENTS_DIR/tools/opencode-plugin-check`, and record it in the tools
README.

```sh
npm install --ignore-scripts --save-exact typescript @types/node @opencode/theme@<new>
```

Copy `home/dot_config/opencode/{plugin,plugins,v2-plugins}` into a scratch `src/`,
link `node_modules` to `~/.config/opencode/node_modules`, and use this
`tsconfig.json` (set `typeRoots` to the tools folder's `node_modules/@types`):

```json
{
  "compilerOptions": {
    "target": "esnext", "module": "esnext", "moduleResolution": "bundler",
    "lib": ["esnext"], "types": ["node"], "jsx": "preserve",
    "jsxImportSource": "@opentui/solid", "strict": true, "noEmit": true,
    "skipLibCheck": true, "allowJs": true, "checkJs": false
  },
  "include": ["src/**/*.ts", "src/**/*.tsx"]
}
```

Run `tsc -p tsconfig.json`. Sort errors into type-only (a field typed narrower
than the code uses) and runtime-affecting (a name that no longer exists). The
2.3.0 run found six, all type-only: `palette` and `slash.arguments` typed as a
single literal, event-union narrowing, and an implicit `any`.

### 4.3 Names that must still exist

Imports the plugins use must be in the SDK `exports` map and in the host's
injected runtime modules. Since 2.3.0 the host injects `@opencode/plugin`,
`effect`, `@opentui/core`, `@opentui/solid`, and `solid-js` into plugins at load,
including plugins loaded from `node_modules`, so the peers an npm plugin caches
for itself never run.

```sh
rg -n -o 'from "(@opencode|@opentui|solid-js|effect)[^"]*"' home/dot_config/opencode
node -p "Object.keys(require('$HOME/.config/opencode/node_modules/@opencode/plugin/package.json').exports).join(' ')"
head -c 2500 ~/.config/opencode/node_modules/@opencode/plugin/dist/runtime-modules.js
```

Events and footer slots the notifier, tab sorting, and footer depend on:

```sh
rg -o -N --no-filename '"(form|permission|session)\.[a-z_.]+"' home/dot_config/opencode/v2-plugins/attention-tabs/alerts.mjs home/dot_config/opencode/v2-plugins/attention-tabs/controller.mjs | sort -u
cd ~/.config/opencode/node_modules
rg -o -N --no-filename '"(session\.execution\.(started|succeeded|failed|interrupted)|permission\.asked|form\.created)"' @opencode/schema/dist | sort | uniq -c
rg -o -N --no-filename '"(prompt|home|session)\.footer[a-z.]*"' @opencode/plugin/dist/tui | sort -u
```

Every name the plugins use must appear. Seeded keybind ids in `cli.json` must exist
in the live schema:

```sh
curl -fsSL https://opencode.ai/v2/cli.json -o "$DOTFILES_AGENTS_DIR/scratch/cli.schema.json"
node -e 'const s=require(process.argv[1]), c=require(process.env.HOME+"/.config/opencode/cli.json");
const kb=s.properties.keybinds.anyOf[0].properties;
for (const k of Object.keys(c.keybinds||{})) if (!(k in kb)) console.log("UNKNOWN keybind", k)' \
  "$DOTFILES_AGENTS_DIR/scratch/cli.schema.json"
```

Search the repo and plugins for every name the release notes say was removed or
renamed (2.4.0 renamed `experimental_image_generate` to `generate_image` and the
Code Mode `session_rename` to `session.rename`).

### 4.4 The binary, as a last resort

When docs, schema, and types are silent (for example whether a key is configurable
or hard-coded), `rg -a -o -m <n> '<pattern>'` over the CLI binary in
`~/.local/share/opencode2/lib/node_modules/@opencode/cli/bin/` shows what shipped.
Bound the match width and set a timeout; the file is large. Label such a finding
inferred from the binary. The question form's Return bindings were settled this
way and confirmed in the upstream source.

## 5. Repository tests

Hook ids drift, so list the current ones first:

```sh
rg -n '^\s+- id: .*(opencode|oc2|typescript|merge|parallel-ai)' .pre-commit-config.yaml
```

The focused set as of 2.4.1 (run only what exists):

```sh
prek run --all-files typescript-syntax test-opencode-theme test-opencode-theme-resolve \
  test-opencode-agent-catalog test-opencode-attention-tabs test-opencode-demo \
  test-opencode-session-workflow pytest-merge-opencode \
  pytest-merge-opencode-cli test-parallel-ai-runtimes
prek run --all-files bats-notify
```

`test-opencode-theme-resolve` skips when `@opencode/theme` is not installed, and
the hook still reports Passed. Run it against the real package at the new version:

```sh
OPENCODE_THEME_MODULE="$DOTFILES_AGENTS_DIR/tools/opencode-plugin-check/node_modules/@opencode/theme" \
  node --test tests/test_opencode_theme.mjs
```

The output must show a pass, not a skip. Reinstall the package at the new version
after each upgrade. Before review run `python3 scripts/prek-changed.py` (it
covers staged and unstaged changes against local `main`; staging new files needs
approval). CI runs `prek run --all-files`.

## 6. Runtime checks

```sh
opencode2 api get /api/info
cd ~ && opencode2 plugin list && opencode2 plugin check && opencode2 mcp list
L=~/.local/share/opencode/log/opencode.log
rg 'loading plugin' "$L" | rg -o 'id=\S+' | sort | uniq -c
rg '^timestamp=<baseline-date>' "$L" | rg 'level=(WARN|ERROR)'
```

Every expected plugin must load, with no load error. The message key is `msg=` on
some lines and `message=` on others, so match both. Exclude known noise by name
and list the exclusions in the report: offline model-catalog fetches
(`ENOTFOUND`) and MCP transport errors from servers that reject a newer protocol
probe (2.4.0 probes the newest MCP protocol first; the `protocol` setting pins it).

Isolated TUI smoke test. It never touches the live tmux server.

```sh
S="$DOTFILES_AGENTS_DIR/scratch/smoke"; mkdir -p "$S" && cd "$S"
command tmux -L compat-smoke new-session -d -x 160 -y 40 -c "$S" 'opencode2 --standalone'
sleep 15
command tmux -L compat-smoke capture-pane -e -p | rg -v '^\s*$' | tail -30
command tmux -L compat-smoke kill-server
```

Look for the managed theme colors (compare the `-e` escape codes, not just text),
the tab strip, the footer, and no new log errors in the window. Use `command tmux`
because a tmux wrapper can misreport state. Do not assert a usage percentage; it
moves between runs. A first launch that installs a plugin from npm can exceed the
startup window and exit 1 with "Location plugins did not finish activating"; retry
once before diagnosing. An idle home screen proves little about an active session.
Say which one you saw.

A trial of a release that differs from the running service must not share the live
data. Needs approval (it installs): put the exact version in a scratch prefix and
run its binary with the three XDG variables pointing at scratch folders, then
confirm with `debug paths` that data, cache, state, and log moved.

The notifier needs a real turn to prove the pane tint end to end. Unit and bats
tests cover the event handling. Label the live path UNVERIFIED unless you ran it.

## 7. Dependencies

`npm audit` needs a `package.json` and a lockfile, and the runtime tree has
neither. Build a scratch project from the installed tree's hidden lockfile:

```sh
S="$DOTFILES_AGENTS_DIR/scratch/audit"; mkdir -p "$S" && cd "$S"
node -e '
const fs=require("fs"),path=require("path");
const root=process.env.HOME+"/.config/opencode/node_modules";
const lock=JSON.parse(fs.readFileSync(path.join(root,".package-lock.json"),"utf8"));
const v=n=>JSON.parse(fs.readFileSync(path.join(root,n,"package.json"),"utf8")).version;
const deps=Object.fromEntries(["@opencode/plugin","@opentui/core","@opentui/solid","solid-js"].map(n=>[n,v(n)]));
fs.writeFileSync("package.json",JSON.stringify({name:"runtime-audit",private:true,dependencies:deps}));
lock.name="runtime-audit"; lock.packages={"":{name:"runtime-audit",dependencies:deps},...lock.packages};
fs.writeFileSync("package-lock.json",JSON.stringify(lock))' \
  && npm audit --omit=dev --json > audit.json
```

Read the `via` chain of every high or critical entry before escalating. A
severity propagates to each dependent: one transitive advisory can mark the SDK
itself critical. Note whether the advisory applies to the platform in use, whether
a fix exists on this side, and how the counts compare with the last recorded run.

Counts move with npm's advisory feed, not only with the tree. Two runs on the same
tree an hour apart differed by one high advisory (`tar`). Record the date and the
advisory IDs, and compare by ID against the last run, not by totals. The scratch
project has a lockfile and no `node_modules`, so trace a package with
`npm ls --package-lock-only --omit=dev <name>`; plain `npm ls` prints nothing.

A stale `package.json` or lockfile left in the config directory by an older layout
makes `npm ls` report invalid packages and inflates the audit. Check
`home/.chezmoiremove` before trusting either.

Plugins referenced as `@latest` or a range update themselves on startup and every
24 hours since 2.4.0. Record each one's current version, maintainers, and publish
date, because a maintainer change is now a code-execution path with the user's
credentials in reach. The wrapper runs npm with `NPM_CONFIG_MIN_RELEASE_AGE=0` in
its process environment, so no release-age delay applies. Never write or read the
user's npm config; a warning about an unknown user config comes from that file and
is the user's to fix.

## 8. Adoption review

For each notable new feature ask three things. Does it replace custom code here?
Does it contradict a documented decision? Does it need a seed in
`modify_private_cli.json.tmpl`? Recommend with the trade-off; do not implement
unasked. Earlier checks turned up:

- Automations (scheduled and event-driven prompts, on by default from 2.4.0) as a
  replacement for polling loops in skills.
- Plugin auto-update contradicting the documented review gate; the docs and the
  managed comment had to change.
- `CLAUDE.md` read again where no `AGENTS.md` exists (2.3.1), which loads old
  Claude-only files in repos that had none of the current guidance.
- A new default TUI design (2.4.0) over a custom theme.

## 9. Changing things

Classify every finding as breaks, changes behavior, contradicts a doc or decision,
new capability, or noise, and say which you act on.

- Machine-local fix: dated backup, smallest edit, re-run the failing check.
- Repository fix: worktree from current `main` (`git wt <branch>`), test first,
  then the change, then docs in the same change. Candidates are
  `docs/opencode-maintenance.md`, `docs/operation.md`, `docs/components.md`, the
  managed comments in `modify_opencode.jsonc.tmpl`, and a dated row in the
  `chezmoi-dotfiles` decisions reference when a decision changed. Search for the
  stale wording with `rg` rather than trusting memory of where it lives.
- Run `markdownlint-cli2` on touched Markdown and never `mdformat`.
- The PR title type must match the branch prefix (see `docs/ci.md`).
- Applying from a worktree: scope it, `chezmoi apply --source <worktree> <target>`,
  and compare the live and worktree files directly, because `chezmoi diff` can
  print nothing while they differ. After the PR merges, fast-forward the main
  checkout, or a plain `chezmoi apply` reverts the fix.
- CI flakes seen here: a GitHub API rate limit while installing a prek hook, a
  cancelled macOS deployment, and a failed Caveman runtime download. Re-run the
  failed jobs once, then investigate.

## Gotchas

- Do not restart the shared service while a tool call runs. A restart that
  interrupts a call could store a non-object tool input and wedge the session on
  its next request (fixed upstream by 2.3.x, but restarts still drop in-flight
  work). Ask first, and tell the user the service is stale until it restarts.
- `opencode2 plugin list` reports the running service, not a fresh boot.
- Tests that call `chezmoi execute-template` need `--source <repo root>`; without
  it a clean CI home fails where a configured machine passes.
- Delete scratch by exact path. Do not run a recursive delete on a variable you
  have not just printed and checked.
