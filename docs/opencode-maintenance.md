<!-- docs/opencode-maintenance.md -->
# OpenCode2 integration maintenance

## Table of Contents

- [Maintenance rules](#maintenance-rules)

## Maintenance rules

Read the repo's `docs/operation.md`, `docs/notifications.md`, and
`docs/agent-skills.md`. This integration targets OpenCode V2. Check the actual
CLI, server, plugin SDK, and terminal versions when diagnosing compatibility.
For a new release, run `/dotfiles compat`; the `dotfiles-compat` skill holds the
checklist, and a rule found there that stops being true belongs fixed in both
places.

- The wrapper owns the isolated CLI entrypoint. An attached client can use a
  different server and filesystem; establish that boundary before claiming the
  repository is missing or changing another checkout.
- Ordinary TUI launches use the shared service whether or not `ai.openchamber`
  is selected. Selecting it sets `useGlobalOpenCodeService` and `opencodeBinary`
  for OpenChamber so the browser and desktop attach to the service the TUI
  already uses. Open the same project directory in each client.
  Do not pin OpenChamber with `OPENCODE_HOST`; the service address comes from
  its registration and can change. Do not copy session databases, provider
  credentials, or service passwords into chezmoi.
- Keep generic configuration in source and preserve unmanaged `cli.override.json`,
  `override.zsh`, `remote.env`, and `v2-plugins/local`. Private permissions, provider
  connections, notification bridges, and server routing belong in the overlays.
  The narrow Plan handoff-root permissions (the two fixed roots and
  `<agentsDir>/plans`, rendered from `data.agentsDir`) are portable managed
  exceptions; any other handoff root still needs a private rule. So are the
  agent workspace rules: global external-directory and edit allows for
  `<agentsDir>/scripts`, `tools`, and `scratch`, and Plan denials for the same
  folders, because OpenCode appends global rules after Plan's built-in read-only
  rule. `worktree.directory` is managed the same way, from `data.worktreesDir`.
- Preserve merge-managed JSONC and unknown user settings. Inspect the renderer
  for the active V2 schema; older OpenCode flags and plugin APIs are not a basis
  for a fix. Do not silently alter account, model, or permission selection.
  The managed shell policy allows `prek *`, `pre-commit *`, and the exact
  `umask 022` setup used by local checks. Existing hook-driver allows receive
  missing companion rules on apply; other umask values keep their existing policy.
- `cli.json` is merge-managed by `modify_private_cli.json.tmpl` because V2's
  **Open settings** writes it. Keep the enforced set small: only keys that
  protect a dotfiles integration (`attention.*` so tmux stays the single alert
  channel, the leader and the tab navigation keys with the pane and terminal
  defaults they replace, the managed `plugins`). Seed every other default per leaf
  and never overwrite it. Check the live schema at `opencode.ai/v2/cli.json`
  before adding a key, because the TUI rejects unknown settings, and keep
  `tabs.enabled` and `tabs.mode` from coexisting. Inline `cli.override.json`
  replaces arrays rather than merging them; do not move the managed `plugins`
  there. Extend `tests/test_merge_opencode_cli.py` with any ownership change.
- The marked global permissions allow edit tools below `~/.agents/` and
  `~/.claude/` so OC2 can maintain shared skills and Claude state, and below the
  agent workspace's `scripts/`, `tools/`, and `scratch/`. Keep that scope
  deliberate: generic secret suffixes, cloud and SSH paths, and
  `~/.claude.json` remain denied. Recursive shell deletion remains denied even
  inside these roots.
- The server plugin merge owns marked registrations, not the whole array.
  Preserve local entries and ordered controls after `dotfiles:plugins:end`, and
  preserve managed object options when changing a pin. Keep conflicts and
  malformed input on the warning-and-passthrough path; do not silently choose
  between competing versions. CLI-only plugin overrides remain separate.
- Stage and check CLI/plugin runtime compatibility and required imports before
  switching the stable binary or runtime links. Preserve old releases on failure.
  Retire the pre-npm `releases/` and `plugin-runtime/` trees only in the
  installer, after a success that migrated nothing; chezmoi runs
  `.chezmoiremove` before any script, too early for a release a link may still
  use. Match the old installer's release names, never the whole prefix.
  Chezmoi must not manage runtime node_modules, npm lockfiles, or authentication.
  Resolve OpenTUI and Solid.js against the selected SDK's declared peers through
  `npm-candidate.sh`. Chezmoi-driven npm work, including the wrapper and runtime
  sync, runs with `NPM_CONFIG_MIN_RELEASE_AGE=0` in its process environment only.
  Do not add per-package aging exceptions or write the user's npm config. Metadata
  failure must not start installation.
- The footer is the `opencode-pillbox-statusline` package. Dotfiles owns its
  `@latest` reference in both config files, the `opencode.jsonc` reference audit, and the
  seeded `cli.json` color options; pill behavior, quota sources, and their
  tests belong upstream. OpenCode installs `@latest` releases on its own (startup
  and every 24 hours), so a published release reaches every host without a
  dotfiles change; do not document a review gate it does not have. Keep
  Copilot tiers opt-in. Keep color overrides as theme tokens with a fallback,
  not palette hex values; `tests/test_opencode_theme.py` proves the hues.
  Retire a removed managed entry through `RETIRED_PLUGINS` in the `cli.json`
  merge and its files through `home/.chezmoiremove`.
- Sidequest uses the same `@latest` reference in both config files so terminal options reach its
  single TUI instance. Seed its `focusKey` option to `<leader>p`; the leader stays
  on OpenCode's default `ctrl+x`. Plugin command IDs are not valid `cli.json.keybinds` keys.
  Free the stock sidebar toggle for `<leader>b` while preserving custom bindings
  and private plugin options. The panel implementation and its tests belong in
  the Sidequest repository. Keep Pillbox's Sidequest pill disabled until its
  adapter consumes the producer's actual metadata fields.
- Diagnose glyph widths, capability probes, RGB backgrounds, and tmux differences
  in the actual terminal chain. The project supports Ghostty over SSH and tmux,
  and has regression history with Termius. Changing the font alone is insufficient
  evidence. Pillbox's `nerd-bmp` icon set avoids glyphs above U+FFFF.
- Preserve the inexpensive `/demo` path in `v2-plugins/demo`. A showcase should
  not require extra model calls or filesystem changes. Maintenance command
  routers are prompt-only, treat arguments as task data, and grant no additional
  tool permissions.
- The terminal session-workflow plugin switches the current session among
  Build, Plan, Auto, and YOLO. It does not reorder native tabs. Auto is a primary
  agent; the terminal plugin replies once to its permission asks while
  connected, never to question forms. Configured denials create no request.
  That handler also owns Auto approval-failure notifications. Do not infer a
  failed approval from a timer in a second event subscriber.
  YOLO's server-side `permission.hook("evaluate")` changes only an `ask` for
  the acting YOLO agent. A wildcard allow on the agent would override
  configured denials and still lose to a later session rule. A child session
  inherits the allowance when an ancestor session, found by following
  `parentID`, is YOLO. The walk is capped, and a failed lookup means no
  inheritance. The ancestor check never applies to a top-level session that
  names another agent. The terminal plugin resolves an Auto approval from the
  root session the same way, through `data.session.root`, and keeps the
  session's own agent when that lookup fails. Never save an
  approval or answer a question form here. The server context hook identifies
  YOLO only on its own turns, so the Git/Terraform confirmation exception
  follows the selected agent without replacing the provider's base prompt.
  Keep the native agent picker available if the plugin fails to load.
  Before the first prompt creates a session, Shift+Tab falls through to the
  native home-screen agent cycle. Do not create or query a session merely to
  select the initial mode, and return `false` synchronously for that key path.
  Seed `keybinds.agent.cycle` to `shift+tab` in `cli.json`; preserve explicit
  local bindings, including disabled values.
- The prompt send chord is Option+Enter. `cli.json` seeds `keybinds.input.submit`
  to `super+return,alt+return` and `keybinds.input.newline` to
  `return,shift+return,ctrl+return,ctrl+j`. Keep `alt+return` in submit and out
  of newline. Do not move Ghostty's defaults to make Cmd+Enter work: it keeps
  `super+enter` for fullscreen, `super+return` stays listed for hosts that unbind
  it themselves, and the Ghostty render test guards that the managed config
  neither binds nor unbinds `cmd+enter`. Ctrl+Enter and Shift+Enter are native
  newline chords and lose their modifier in tmux without `extended-keys`. The
  ids bind to any focused textarea, while forms, dialogs, and the autocomplete
  popup hard-code Enter. Recheck the ids and chords against the installed
  OpenCode before changing them.
- Option word movement and deletion use OpenCode's native `input.word.*` and
  `input.delete.word.*` defaults. Do not seed them in `cli.json`; the merge test
  pins that, so a later upstream default still arrives. The macOS Ghostty arm sets
  `macos-option-as-alt = true` for the letter chords, so either Option key works;
  Linux needs no setting because Alt already arrives as Alt, and the iTerm2 profiles
  send Esc+ from both Option keys and set `Treat Option as Alt` for the arrows. If that setting changes,
  recheck Option+Enter: it relies on Ghostty sending non-printing Option chords
  as Alt.
- The attention-tabs CLI plugin (`v2-plugins/attention-tabs`) owns tab order, the
  jump command, the toast and banner, the OpenCode alerts, and the optional tmux
  and terminal tints. There is no server-side notifier; `plugin/notify.ts` is
  retired through `.chezmoiremove`. Alerts live in `alerts.mjs` and fire only
  for a session this TUI owns: the TUI showing it, else the live TUI that showed
  it last (`ownerOf` in `rank.mjs`). Owner records name the TUI process, not the
  controller, so a reload keeps them. The same rule filters toasts and the
  elsewhere tint, so a shared server does not alert every pane. Outside tmux the
  terminal sink tints with OSC 11 and leaves sound to native attention. The persistent
  banner and the elsewhere tint exclude unread completion; those tabs still rank,
  a finished turn still moves its tab, and the tab in view keeps its own
  completion tint. The sink sends its first
  state even when it is `clear` and releases the tint on cleanup, so a tint an
  earlier process left does not wait for a keypress. A keypress or click in the pane
  clears every tint on it, the elsewhere one included, whether or not that tab was
  answered. The sink does not resend an unchanged state, and the elsewhere key
  names every waiting tab (`rank.mjs` `sinkState`), so the pane stays clear until
  another tab starts waiting or the state otherwise changes. A reload starts the new controller within a few
  milliseconds of the old one's release and the notifier takes about 100 ms, so a
  tint waits `SINK_SETTLE_MS` before it is sent; a clear never waits. Keep
  the ranking and ownership in `rank.mjs` (pure, no host imports) and everything that needs a fake
  context in `controller.mjs`, so `tests/test_opencode_attention_*.mjs` run without
  OpenCode.
  Setup runs more than once, so cleanup must remove every listener, timer, and
  stored entry. Start the notifier detached and never await it. `ui.tabs.move`
  applies in call order but a read in the same tick still shows the old order, and
  focus follows the session, not the index. With `tabs.scope` `global` (or `cwd` in
  one directory) every TUI on a server shares one tab list, stored under a file
  lock, and hears every event, so only the elected mover (`moverOf` in `rank.mjs`)
  may call `move`. Move a tab only on activity events, never on view state, unread
  markers, or `time.updated`. `order` defaults to `"activity"` inside the plugin
  and is not seeded, so a host's `"default"` survives; `RETIRED_OPTIONS` in the
  `cli.json` merge drops the old `sort` key. Plugin storage syncs across TUI
  processes; keep the shared active set small and TTL-bound. Do not bring back
  `plugins/priority-tabs`: its viewed-time tiebreak reordered every visited tab.
- Seed `experimental.location_idle_timeout: false` in the server config, keeping
  local durations and other experimental fields/comments. It requires OpenCode
  2.1.2 (#57476); #57416 protects pending questions, permissions, and background jobs
  from idle eviction. A client-only change cannot configure a remote server.
- The agent-catalog CLI plugin reads OpenCode's agent registry for the current
  location. Open it through the command palette as **Browse configured agents**
  or run `/subagents` or `/subagents-catalog`. It is read-only: browsing an agent
  never switches the session agent or launches a child session. Keep it on the
  registry API rather than parsing `agents/` files so project overrides, hidden
  profiles, and configuration merges stay accurate.

OpenCode's footer ships with its OpenCode selection; inspect the active gates
before assuming the separate Claude/Codex statusline feature enables it.
Shared skills use per-entry compatibility links. Keep their normal discovery
and selection working alongside private and independently installed skills.
