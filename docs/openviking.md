<!-- docs/openviking.md -->
# OpenViking local memory

## Table of Contents

- [Select and install](#select-and-install)
- [Guided setup](#guided-setup)
- [Configuration ownership](#configuration-ownership)
- [Choose providers](#choose-providers)
- [Initialize and validate](#initialize-and-validate)
- [Start the user service](#start-the-user-service)
- [Enable OpenCode capture](#enable-opencode-capture)
- [Import reviewed history](#import-reviewed-history)
- [Import file memories and OpenCode 2 history](#import-file-memories-and-opencode-2-history)
- [Review and clean up memories](#review-and-clean-up-memories)
- [OpenCode permissions](#opencode-permissions)
- [Measure the trial](#measure-the-trial)
- [Storage and recovery](#storage-and-recovery)

## Select and install

Select `ai > openviking` during `chezmoi init`. It is off by default and does
not require OpenCode. Selecting both `openviking` and `opencode` registers the
official `@openviking/opencode-plugin` package in the managed plugin section.

Package mode previews OpenViking `0.5.8`, Python, and uv where needed. The
installer creates an isolated, wheel-only Python environment, verifies its
native engine and required imports, then switches the stable runtime pointer.
Previous environments remain available. It prefers Python 3.13, then 3.12,
3.14, and 3.11, because OpenViking pins `tree-sitter` 0.25.2, which has no
CPython 3.15 wheels. Set `OPENVIKING_PYTHON` to choose another interpreter.
It does not download Ollama models, initialize private model settings, log into
providers, or start services.

Every apply ends with a read-only check. While `ai > openviking` is selected and
the private configs are missing or the service does not answer `/ready`, it
prints a red reminder naming `openvikingctl setup` or `openvikingctl enable` and
this page. A ready service also reports a runtime/server version mismatch, so an
earlier pointer switch does not silently leave the old server running.

The OpenCode integration pins the official plugin at `2026.10.7` for hooks only.
Native MCP and native skill discovery provide the tools, three memory skills,
and an approval-first cleanup skill. No copy of the plugin is patched or forked.

The native runtime works on macOS arm64 and Debian arm64/x86_64. Keep Ollama
native on a Mac to use Apple GPU acceleration. Docker Desktop on macOS does not
provide GPU acceleration for Ollama; containerizing OpenViking alone would still
require a route back to the native Ollama service.

## Guided setup

For a new machine, select `ai > openviking` and `ai > opencode` during
`chezmoi init --apply`, then approve package installation. Run this from your
own foreground terminal:

```sh
~/.local/bin/openvikingctl setup
```

The default `copilot` starter uses Gemini 3.8 Flash extraction and Copilot's
`text-embedding-3-small` embeddings. It needs a Copilot account with access to
both models, but no local model server or model downloads. Content sent for
extraction and embeddings leaves the machine; storage and the authenticated
OpenViking listener remain local.

The extraction model is not interchangeable. OpenViking's extraction loop wants
its operations in one exact format, and a model that follows it loosely stores
nothing. In isolated runs on synthetic sessions, GPT-6 Luna extracted memories on
OpenViking 0.5.1.1, 0.5.2, and 0.5.7, and Gemini 3.8 Flash did on 0.5.1.1, 0.5.7,
and 0.5.8. Claude Haiku 5.5 never did. It writes a generic `sdk.create()` call
instead of the per-type methods the protocol defines. On 0.5.1.1 and 0.5.2 that
fails to parse and the task fails. On 0.5.7 the same failure is logged as
`memory operations parse exhausted; returning empty result` and the task reports
completed. With `memory.extraction_output_format` set to `json` (an upstream key
with no documentation) Haiku finished as completed with nothing stored on every
version tested. Claude Sonnet 5.5 also stored nothing on 0.5.1.1. Test a new
model on a synthetic session and read the commit's `memory_diff.json` before
trusting it, because a task can report completed after extracting nothing.

Gemini 3.8 Flash spends 2,000 to 3,500 reasoning tokens per extraction even with
`reasoning.effort` set to `none`, and they count against `vlm.max_tokens`. At a
4096 cap, longer sessions stop with `finish_reason='length'` and store nothing,
so both Copilot starters set 16384. With that cap on 0.5.7, it stored memories
from three of four replayed work sessions; the fourth completed with none.

The starters used GPT-6 Luna before Gemini. Luna's Copilot route can reject some
security-related prompts with a content-policy error, and that extraction writes
no memory. OpenViking's failover (`vlm.credentials` and `vlm.backup`) switches on
transient, rate-limit, authentication, quota, and missing-model errors, not on a
content-policy rejection, so a backup model does not cover it. Gemini 3.8 Flash
returned no content-policy errors on the same replays, including a session Luna
had rejected. Daily use from 2026-12-03 to 2026-12-16, on 0.5.1.1 and then
0.5.8, logged none either, and extraction kept storing memories. The trade-off
is price: Copilot lists Gemini 3.8 Flash at 7.5 times Luna's per-token rate.

Setup never replaces an existing model, so an install made before the switch
keeps Luna. To move it, set `vlm.model` to `github_copilot/gemini-3.8-flash` and
`vlm.max_tokens` to `16384` in the private `ov.conf`, then run
`openvikingctl probe-models` and `openvikingctl restart`. To keep Luna on a new
install, make the reverse edit and put `vlm.max_tokens` back to `4096`.

Setup creates private configs only when absent, walks through the separate
Copilot device login, probes both models, starts the user service, and provisions
a separate USER credential. It verifies authenticated data access, backs up the
global OpenCode config, and inserts only its native MCP entry. Existing model,
embedding, and capture settings survive reruns. A conflicting MCP entry is left
untouched for review.

The final prompts reload the current OpenCode location and verify the official
hooks, native MCP, three memory skills, and the cleanup skill. Reload cancels that location's
pending permission/question forms. New clients keep capture disabled until
registration passes and you approve automatic capture. Declining reload leaves
setup pending; declining capture leaves recall and native MCP available. Test
synthetic cross-session recall before capturing ordinary work.

For Copilot extraction with local Nomic embeddings instead:

```sh
~/.local/bin/openvikingctl setup --profile copilot-ollama
```

Start native Ollama first. Setup checks its loopback model inventory and asks
before downloading missing selected models. It does not pull models that are
already present. Other starter profiles use the same `--profile` option.
`--yes` approves setup, missing-model downloads, location reloads, and capture;
it does not bypass provider login or replace existing model settings. Do not use
it until you have reviewed the provider route and content-handling policy.

An existing Nomic workspace stays 768-dimensional even when the default starter
changes. Setup never converts it to Copilot's 1536-dimensional vector space.
To change embeddings, use a separate workspace or an explicit reindex procedure.

## Configuration ownership

Dotfiles installs `openvikingctl`, platform user-service definitions, and
read-only starter profiles and runtime helpers under
`~/.local/share/dotfiles/openviking/`.
It does not manage these private files:

- `~/.openviking/ov.conf`: server, storage, and model configuration.
- `~/.openviking/ovcli.conf`: client credential and plugin settings.
- `~/.openviking/service.env`: optional `KEY=value` environment settings.
- `~/.openviking/data/`: database, indexes, and captured transcripts.
- `~/.openviking/backups/`: private copies made before OpenCode MCP insertion.
- `~/.config/litellm/github_copilot/`: LiteLLM's provider credentials.

The installer owns `~/.openviking/runtime.json` only to record its local runtime
location. `OPENVIKING_INSTALL_ROOT` can select a different installation root;
subsequent package plans reuse that location record. Runtime state is ignored
by chezmoi.

Each host owns its live configuration. A laptop can use Copilot extraction and
local embeddings while a VM uses an approved remote endpoint. Updating dotfiles
updates starter examples without replacing either host's settings. The private
files and memory database are not synchronized between machines.

All starter profiles set `server.agent_evolution.enabled=true`. This enables
OpenViking's Experience training path for new installations, but does not create
Experience memories by itself. `openvikingctl init` also backfills that one field
into an existing private `ov.conf`, preserving its models, workspace, and other
private settings. Check the account's Agent Evolution override as well.
Experience extraction depends on the server's case/training pipeline and the
configured model; an empty Experience directory after enabling is not evidence
that training ran.

## Choose providers

Extraction and embeddings are independent choices. Starter profiles include:

- `copilot-ollama`: Copilot extraction through LiteLLM, local Nomic embeddings.
- `copilot`: Gemini 3.8 Flash extraction and Copilot embeddings; no Ollama dependency.
- `ollama`: local Qwen extraction and local Nomic embeddings.
- `openai`: OpenAI API-key extraction and embeddings.
- `codex-ollama`: native Codex OAuth extraction and local Nomic embeddings.

These model names are starting points, not evidence of access on your account.
Verify the configured models before capturing normal sessions. OpenViking does
not inherit OpenCode's authentication. LiteLLM manages a separate Copilot device
login; OpenViking's native Codex route can import Codex auth during its setup.
An OpenAI API key and a ChatGPT/Codex subscription are separate authentication
and billing paths.

The laptop-oriented local embedding profile uses `nomic-embed-text:v1.5`, with
768-dimensional vectors and one concurrent embedding request. Its model download
is 274 MB; that is not a measurement of loaded RAM. The local extraction example
uses `qwen3.5:4b`, one concurrent request, a 16K context window, and thinking off.
Measure its working memory and energy use before keeping it active on battery.

Changing an embedding model or its vector space requires a new workspace or a
deliberate reindex. Keep embeddings fixed when comparing extraction providers.
There is no configured cloud fallback in the local profile.

The managed runtime reads authenticated Copilot model inventory at startup and
registers the selected models with LiteLLM in memory. This selects the native
Responses route for Responses-only models such as Luna, without patching
installed packages or requiring a private Python startup hook. A missing
Copilot login or a non-HTTPS inventory endpoint stops startup. An unavailable
model, a failed token exchange, or a failed inventory request does not: the
service starts, prints a warning to the server log, and skips the routing
metadata for that model, so recall and search stay up while the model recovers.
Extraction with a Responses-only model can fail until `openvikingctl restart`
re-reads the inventory. `openvikingctl probe-models` stays strict and fails on
the same conditions. No alternate provider is selected. Foreground login must
finish before the service starts.

## Initialize and validate

Initialize a private copy once:

```sh
~/.local/bin/openvikingctl init --profile copilot-ollama
```

This preserves existing configuration. A new server config receives a random
root API key; no key is printed. New private files have mode 600. Edit `ov.conf`
for this host after initialization. The service runs from the config directory,
so the example `./data` workspace resolves to `~/.openviking/data`.

Authenticate Copilot from your own foreground terminal:

```sh
~/.local/bin/openvikingctl auth-copilot
```

Complete the displayed device login before starting a background service. Keep
provider credentials out of source, shell history, and shared logs. If a provider
needs environment variables, put quoted `KEY=value` assignments in the private
`service.env` file and give it mode 600. The loader does not execute shell code.
Existing exported variables take precedence.

Download only the Ollama models you chose. For the initial profile:

```sh
ollama pull nomic-embed-text:v1.5
```

Validate the installation and make small synthetic model probes:

```sh
~/.local/bin/openvikingctl doctor
~/.local/bin/openvikingctl probe-models
```

The upstream `0.4.23` and `0.5.1.1` doctors incorrectly report missing
embedding and VLM API keys for the Copilot LiteLLM route, even though runtime
authentication belongs to LiteLLM.
Do not add a fake key to make that check pass. Inspect every doctor result;
`probe-models` verifies real embedding dimensions and a real extraction response.
It prints timings and dimensions, not credentials or returned model text.
The probes do not establish memory-capture or recall quality.

## Start the user service

```sh
~/.local/bin/openvikingctl enable
~/.local/bin/openvikingctl bootstrap-client
~/.local/bin/openvikingctl status
```

`enable` uses a launchd user agent on macOS or `systemctl --user` on Debian.
No root service is created. The initial launchd definition is disabled until
explicitly enabled; the systemd unit is not enabled by apply. A Debian session
needs a working user systemd manager. Do not enable lingering or change system
services as an installation side effect.

The listener is forced to `127.0.0.1`; a non-loopback configured host is rejected.
API-key authentication is required. The root key administers accounts only.
`bootstrap-client` creates a separate USER data credential in private
`ovcli.conf`. It preserves an existing client key and does not print new keys.
If an earlier bootstrap partially created accounts or users, inspect that
private server's state rather than automatically rotating credentials.

`openvikingctl rotate-root-key` replaces the root key in the private `ov.conf`
with a fresh random one, without printing it. The agent's USER credential in
`ovcli.conf` is untouched and keeps working, because the server checks the root
key only for ROOT access. A running service is restarted to load the new key; a
stopped one stays stopped. If the restart fails, the new key is already saved,
so run `openvikingctl restart` yourself.

A restart drops OpenCode's MCP connection to the service, and OpenCode does not
reconnect on its own. It also keeps connection state per directory, so one
reconnect fixes one project. After restarting, `rotate-root-key` waits for the
service's `/ready`, then reconnects the `openviking` MCP server in every
directory OpenCode has loaded and confirms each one. It only touches a
directory that lost the connection, and it never starts OpenCode's background
service. If OpenCode is not running, or a directory stays down, the command
says so and prints the manual fix: `/mcps` in OpenCode, or

```sh
opencode2 api post '/api/experimental/mcp/openviking/connect?location[directory]=<project directory>'
```

Pass the directory in the query string. `opencode api --param` does not apply
it, and the command's own working directory is ignored. `openvikingctl
check-opencode` checks only OpenCode's default location, so a pass there does
not cover every project. The connect and directory-listing routes are
experimental or debug routes, so they can change between OpenCode releases;
a failed reconnect never fails the rotation.

After changing private configuration, validate it again and run
`openvikingctl restart`. For shutdown, use `openvikingctl stop`; this disables
future automatic startup too. Stop the service before deselecting the component.
Deselecting does not delete private configuration, installed releases, or memory.

## Enable OpenCode capture

The starter sets `plugin.opencode.mcpEnabled=false`. This skips the plugin's
bundled MCP/skill registration, which calls the unsupported `SkillEditor.source`
API in OpenCode `2.0.24`. It does not disable automatic capture or recall.
The OpenViking component installs `openviking-memory`, `openviking-skills`, the
local `ov-experience-memory` adapter, the approval-first
`openviking-cleanup` skill, and the plan-first `openviking-import` skill through
native discovery. The first two retain their
pinned upstream text; an unmodified upstream reference stays under
`~/.local/share/dotfiles/openviking/` rather than being discovered as a second
skill. The adapter checks the Experience directory once per session before
searching, skips retrieval for the session when it is absent or empty, and
rechecks next session so new Experiences become available. They use the existing
canonical store and compatibility links.

Insert the authenticated native MCP connection, preserving unrelated JSONC
settings and comments:

```sh
~/.local/bin/openvikingctl configure-opencode
```

This backs up an existing config privately before changing it. It refuses
conflicting existing OpenViking entries, duplicate keys, ambiguous global
config files, and symlinked config targets. Guided setup runs this step for you.
For a manual review-only fragment instead:

```sh
~/.local/bin/openvikingctl mcp-config
```

This command writes a private mode-600 `mcp-user-key` and prints a V2 connection
fragment using `{file:...}` substitution, never the key itself. Review and merge
only its `mcp.servers.openviking` entry into your private global OpenCode config.
Keep unrelated servers and comments. The read-only `opencode-mcp.json` starter
shows the portable shape. Live MCP routing and credentials remain unmanaged.

The server's Streamable HTTP endpoint uses the same `127.0.0.1:1933` listener
and exposes its native tool catalog, including memory, resources, skills,
filesystem, watches, and account/ACL tools. API-key mode uses `oauth: false`;
`codemode: false` keeps the tools directly available to the agent. Tool
registration does not grant permission to modify or delete data.

Verify server readiness and authenticated client access before opening a new
OpenCode session:

```sh
curl --fail http://127.0.0.1:1933/ready
~/.local/bin/openvikingctl cli -- ls viking://
```

Readiness alone does not validate the client key. The filesystem listing uses
an authenticated tenant-data endpoint.

After OpenCode reloads the reviewed connection, run:

```sh
~/.local/bin/openvikingctl check-opencode
```

The check requires an active official plugin, a connected native MCP server,
and all four discovered skills. It deliberately fails if registrations are
missing. Registration is not proof of capture and recall; perform the synthetic
cross-session, compaction, and restart test below too.

The upstream plugin provides automatic recall and turn capture, including
capture before compaction. The starter disables automatic repository indexing,
query expansion, and recall compression to keep the initial trial focused on
memory and avoid extra model calls. Normal capture includes tool output.
The starter also disables capture until guided setup verifies registration and
you approve enabling it. For manual setup, set `plugin.autoCapture=true` in your
private `ovcli.conf` only after validation, then reload the OpenCode location.

The OpenCode starter sets `commitKeepRecentCount=0`. At commit boundaries,
OpenViking archives the captured messages instead of retaining a raw tail that
can prevent short sessions from producing memories. OpenCode keeps its own
transcript. The upstream 20K-token threshold remains unchanged, so this does not
request extraction after every turn. Set a positive retention count in private
`plugin.opencode` settings if raw-tail continuity matters more than prompt
cross-session availability. Reload OpenCode locations after changing this value;
the plugin reads its configuration when its runtime starts.

Start with synthetic conversations. Check that a fresh session in another
project recalls a decision and its rationale, then repeat after compaction and
restart. Only then enable ordinary work. Local storage does not keep model
processing local when extraction or embeddings use a remote provider. Confirm
the selected route is permitted for the content you will capture.

A local `-openviking` control after the managed plugin section disables the
plugin. To stop capture while retaining recall, set `plugin.autoCapture` to
`false` in private `ovcli.conf` and reload OpenCode. Existing Markdown memory
files are neither imported nor modified automatically.

After an OpenCode or OpenViking update, repeat the registration and synthetic
checks before assuming memory still works. Native MCP/discovery reduce plugin
API coupling, but they cannot guarantee compatibility with an untested future
release. Keep the last validated runtime recoverable and review plugin pin
updates rather than loading a floating npm release.

## Import reviewed history

`openvikingctl import-codex` and `openvikingctl import-claude` replay a reviewed
local snapshot through OpenViking's native ingest pipeline. Neither command reads
live history automatically. Codex snapshots retain the `sessions/` layout;
Claude snapshots retain the `projects/<project>/<session>.jsonl` layout. Pass an
explicit `--source` and stable `--name`. The default is an offline preview that
counts eligible sessions and messages without contacting the server or creating
state.

Copy the source history into a private snapshot before previewing it. The source
root and every nested directory must be user-owned mode `0700`; every session
log must be user-owned mode `0600`; links, FIFOs, devices, group-writable paths,
and incomplete JSONL records are rejected. Do not point an import at live Claude
or Codex history.

List session IDs and message totals without printing transcript text before
selecting a pilot:

```sh
openvikingctl import-claude \
  --source "$HOME/private/claude-snapshot/projects" --list-sessions
```

```sh
openvikingctl import-claude \
  --source "$HOME/private/claude-snapshot/projects" --name previous-workstation
```

Add `--apply` only after reviewing the snapshot, destination, and provider's
data-handling policy. `--session`, `--since`, and `--limit` can narrow a pilot.
Repeat `--exclude-session` to keep a known session out of a batch.

Sessions already attempted under another import name are skipped automatically.
The importer reads the other `~/.openviking/imports/*/state/progress.json` files
before selecting anything and reports the count as `imported_elsewhere`.
Requesting such a session with `--session` fails instead of quietly importing it
twice. Pass `--allow-reimport` only when a repeat is deliberate, such as after
changing the extraction provider.

The importer processes one session commit and extraction task at a time. This
keeps laptop resource use bounded and makes partial failures recoverable.

Both importers retain user and assistant text with original timestamps. Claude
imports omit sidechains, metadata, and tool-only records. Codex imports omit
developer/system messages, tool records, and encrypted reasoning. Historical
working directories never become peers on the receiving machine.

Codex progress remains under `~/.openviking/imports/<name>/state/` for backward
compatibility. Claude progress uses
`~/.openviking/imports/claude-<name>/state/`. Preserve the matching state and
original snapshot for safe retries. The importer binds the entire snapshot,
including sessions outside a pilot filter, and rejects added, removed, changed,
or incomplete source files. Neither transcripts, client credentials, nor
progress files belong in this repository.

A timeout can resume waiting on its existing task. Failed and cancelled
extraction tasks are terminal with OpenViking `0.4.23` and `0.5.1.1`: the
importer retains the task ID and will not re-append messages or submit a
duplicate commit. A rerun re-checks the cursor and source guards, then polls the same failed task again.
Do not delete that session or edit its import progress to force a retry. Select
a different unfinished session, or pass `--allow-reimport` with a new import name
after deliberately changing the extraction provider and reviewing possible
partial memories.

For a reviewed bulk import where provider-policy rejections must not stop later
sessions, add `--continue-on-extraction-failure`. It records each terminal task
in progress, skips it on this and later runs that pass the flag, and continues
serially. It does not suppress source, cursor, network, or other transport and
integrity failures.

## Import file memories and OpenCode 2 history

The history importers read Codex and Claude Code snapshots. Two more commands
cover memory files and OpenCode 2 sessions. Both print a read-only plan unless
you pass `--apply`, and neither prints memory text.

### File memories

`openvikingctl import-memory` compares markdown memory files with
`viking://~/memories`. The default source is `memory/` under
`$DOTFILES_AGENTS_DIR`; repeat `--source` to name others. No extraction model is
involved, so a provider's content policy cannot reject a file and a failed write
is reported instead of finishing as completed.

```sh
openvikingctl import-memory
openvikingctl import-memory --apply
openvikingctl import-memory --apply --update project_example.md
```

Each source is resolved first, so two paths to one directory count once. A link
is followed only when its target sits inside a named source. Dangling links,
links that leave the sources, and several names for one file are reported as
skipped, and the real file wins over a link to it. The front matter `type`, or
the file name prefix, picks the category: `feedback` goes to `preferences/user`,
`project` to `entities/project`, and `reference` to `entities/reference`. A
`user` file is the profile, which OpenViking keeps as a single file, so it is
left for hand review. A file that `MEMORY.md` marks `(personal)` is skipped
unless you pass `--include-personal`.

The plan names one action per file:

- `new`: not in OpenViking. Apply rereads the target, writes it, and reads it
  back to verify.
- `identical`: nothing to write. Apply records it so a rerun skips it.
- `present-elsewhere`: the same name exists under another category; left alone.
- `update`: the file changed since the last import and the OpenViking copy did
  not.
- `conflict`: both differ, or there is no import history.
- `openviking-ahead`: the OpenViking copy changed after import; left alone.

Apply writes only `new` files on its own. Replacing a changed file needs
`--update NAME` for that exact name. Immediately before every write, apply
rereads the target: a `new` file that has appeared is left alone
(`appeared-since-plan`), and an approved replacement happens only if the
OpenViking copy still matches the text the plan showed (`changed-since-plan`
otherwise). Anything written after the plan is never overwritten. For `update` and `conflict` the plan adds
`newer`, the side with the later timestamp, and `change`, a line count.
OpenViking wins unless the file is newer, and a bulk edit such as a path rename
also bumps a file's timestamp, so read the difference first:
`--show-diff NAME` adds it to the plan for that file. State lives in
`~/.openviking/memory-imports/<name>/state.json`, private and bound to the
destination, so a rerun after an apply writes nothing.

### OpenCode 2 sessions

`openvikingctl export-oc2` reads the OpenCode 2 database (default
`~/.local/share/opencode/opencode.db`, resolved through links and opened
read-only) and writes a private snapshot in the Claude layout, with user and
assistant text only. Reasoning, tool output, and working directories stay out.
It skips sub-agent sessions, sessions active in the last 24 hours, sessions
OpenViking already holds from live capture, and sessions another import covered.
`--since`, `--include-children`, and `--min-idle-hours` adjust that.

```sh
openvikingctl export-oc2
openvikingctl export-oc2 --apply --out "$HOME/private/oc2-snapshot"
openvikingctl import-claude --source "$HOME/private/oc2-snapshot" --name oc2-first
```

Use a new, empty `--out` for each batch, because an import binds the whole
snapshot and cannot resume after it changes. The replay is the same one
`import-claude` uses, so it follows the rules in
[Import reviewed history](#import-reviewed-history), including its use of the
extraction provider.

### Watch it in OpenCode 2

The `openviking-import` skill runs both flows as two DAGs when the
`opencode-sidequest` plugin provides `dag_start`: a read-only plan, then an apply
after you approve it. The side panel shows each step as it runs. Without
`dag_start` the skill runs the same commands in order. A DAG child session cannot
ask a question, so approvals happen in the main session before the second run.

## Review and clean up memories

Use `openviking-cleanup` after a pilot import to review stale facts, duplicate
records, copied policies, and unscoped approvals. It reads current evidence and
shows exact proposed edits, merges, or deletions in manageable batches. It does
not change a memory until you approve that target. Do not use automatic memory
compilation as a dry run because it can consolidate or delete memories without
this review step.

To reconcile a file-based memory directory, name it when you ask for the review.
The skill compares each file with OpenViking without changing the files.
Unchanged copies need nothing. Newer files and missing facts become proposed
writes. Since OpenViking `0.5.1`, `mode="create"` replaces an existing file
instead of failing, so the skill rereads each target immediately before writing
and treats a target that now exists as a replacement needing a new decision.
Contradictions show both claims with their dates. Files you exclude, and
personal or stale files, are flagged rather than proposed.

Selecting OpenViking also adds a short memory block to the managed OpenCode
global instructions. While the OpenViking tools and service are ready, it is the
canonical store, and a fact is not written to a second memory store. Conflicts
go back to the primary evidence; OpenViking wins unless the other source is
newer. Before local skill loaders or file-memory searches, the agent queries
the runtime's registered find tool (`openviking_find` or `ov_find`), even when
the local catalog already lists a matching skill. Skill discovery uses
`context_type=["skill"]`; returned manifests are read through OpenViking before
loading applicable local skills. Local-skill precedence stays intact. Missing
tools, failed searches, and irrelevant results fall back to local guidance with
the limitation reported. Retrieval does not authorize skill installation.
The next apply after deselecting OpenViking removes the block, and the Continuity
section of the global soul block with it.

## OpenCode permissions

The marked global permission block and managed local plugin
`plugins/openviking-permissions.js` allow
`openviking_*` MCP actions and the OpenViking skills in every registered agent.
The global block follows generic catch-all rules, and the local transform adds
the same exceptions to agent defaults. Plan, Explore, Auto, and custom
read-only agents can use memory without enabling unrelated writes.
New agents receive the same exceptions when the registry is rebuilt.
The wildcard also covers tools added by server upgrades. OpenViking 0.5.8
includes tools to resolve or update stored Privacy credentials and to invoke
registered MCP tools, in addition to memory operations.

The skill exceptions cover `openviking-*` and `ov-experience-memory`. These
shared managed rules also allow the bundled `caveman_*` tools in every agent
mode, independently of whether its proxy route is enabled. These
rules do not allow shell lifecycle commands, Git operations, filesystem edits,
or access to protected credential files. OpenViking's server-side account/ACL
checks and organization-level hard permission policies still apply. Destructive
operations still need any confirmation required by the agent's instructions.

The registration check uses the native plugin source/state record and writes
CLI output to a private temporary file before parsing. That avoids losing large
skill registries when the CLI exits before pipe output drains. A connected MCP
server does not make a failed capture plugin count as active.

Exact package pins can still be blocked by a locally configured npm release-age
policy when npm runs outside the managed entrypoints. Package-mode applies and
the `opencode2` wrapper set `NPM_CONFIG_MIN_RELEASE_AGE=0` in their process
environment (see [OpenCode updates](operation.md#opencode-updates)), so they do
not hit it. Elsewhere, review the effective npm configuration when the registry
reports that a pinned version exists but npm rejects its publication date.
Preserve the exact pin, registry integrity checks, and matching OpenCode SDK
runtime rather than substituting an unreviewed release.

## Measure the trial

Use the same synthetic corpus and query set for each provider comparison. Record
the model names, versions, context limits, concurrency, and whether the model
was already loaded. Compare cold requests separately from warm requests.

OpenViking's request telemetry can separate intent analysis, query embedding,
vector retrieval, and extraction timing. Request `telemetry: true` on supported
HTTP operations; missing fields are unavailable measurements, not zero. Session
commit timing covers submission, so wait for its returned task before claiming
that extraction finished.

Measure:

- Retrieval p50/p95 latency and whether expected memories were returned.
- Capture failures, extraction errors, and queue backlog.
- OpenViking and loaded Ollama memory during comparable workloads.
- Provider token/request consumption.
- Battery discharge during similar editing sessions with capture off and on.

Use `ollama ps` for loaded-model memory and GPU placement. Ollama normally unloads
idle models after five minutes. Avoid an indefinite keep-alive setting for the
trial, and run the larger local extraction comparison on AC power first.
Do not infer battery impact from a plugged-in latency benchmark.

For a repeatable retrieval check, first capture a synthetic conversation that
chooses marker `drake-913` and disables automatic repository indexing to
`isolate memory performance`. Wait for extraction, then run:

```sh
python3 scripts/benchmark-openviking.py \
  --cases tests/fixtures/openviking/queries.json --rounds 5
```

The report contains request timings, HTTP failures, and expected-marker hit
rates. It records neither queries nor retrieved content. This measures
`search.find`, not the plugin's full prompt-time recall path. The first request
is reported separately; call it cold only if the model was unloaded beforehand.
Use the same corpus and queries when comparing providers. Save reports privately
outside this repository if you want a multi-day history.

## Storage and recovery

Keep the private workspace on protected storage. It contains source transcripts,
tool output, and derived memories. Use private backups; chezmoi does not back up
or synchronize this database. Do not share one live embedded workspace between
multiple server processes.

If a new Python environment fails import checks, the old runtime pointer remains
unchanged. A previous release can be selected again after stopping the service.
Back up the workspace before upgrades that might change its data format; an old
Python environment alone does not reverse a database migration.

OpenViking `0.4.23` and `0.5.0` log warnings on each start that `agfs.path` and
`vectordb.path` are deprecated, because the storage validator fills both paths
from `storage.workspace`. `0.5.1.1` no longer logs them. The managed starters
set only `workspace` and the backends, so leave `ov.conf` alone.

## Upgrade OpenViking

A version bump changes the pinned `OPENVIKING_VERSION` default and applies
through the normal approved package flow. For an existing local store, the
installer stages the new runtime, drains the queue, stops a running managed
user service, and waits for shutdown. It locks the workspace, makes a private
verified backup under `~/openviking-backups/`, then switches the runtime and
restarts only a service that was running. An inactive service stays inactive.
The package plan discloses the backup and possible restart before approval.
Version and readiness checks connect directly to loopback without using HTTP
proxies.

Each backup contains a private manifest with source paths and SHA-256 checksums.
Configured external local workspaces and client/server configuration files are
included separately when needed. Each archive contains its source basename;
inspect the manifest before restoring it to the source parent. Pending client
operations, unknown services,
remote backends, custom storage, account, observability, cache, Git, scheduler,
or memory-template settings, disabled workspace locks, links, or special files
require manual review: the installer refuses activation instead of guessing.
If startup or readiness fails after activation, it preserves the store and
backup for manual recovery rather than restoring over newer writes.
Cancellation gives the OpenViking worker up to two minutes to restore the
previous service when activation has not occurred. A forced kill or power loss
can still leave the service stopped; inspect its status and backup before retrying.

Verify `/ready`, a new session commit followed by a search for its extracted
fact, and `openvikingctl check-opencode`. To roll back, stop the service, restore
the pre-upgrade backup into clean paths, select the previous runtime, and revert
the pin. Preserve the newer state separately first: restoring the backup omits
writes made after it was taken. On macOS,
`openvikingctl stop` disables the launch agent; use `openvikingctl enable` to
start it again.

OpenViking 0.5.8 no longer accepts `viking://session` URIs. Use the user-scoped
session URIs instead. The server also enables `server.gc_freeze_on_startup` by
default; set it to `false` in the private configuration to opt out.

OpenViking `0.5` changes behavior this repository relies on. Working Memory is
off by default, so commits no longer write archive overviews. `write` with
`mode="create"` replaces an existing file, and `mode="append"` creates a
missing one. Wait-specific `timeout` fields are rejected with HTTP 400, and
`POST /api/v1/sessions/{id}/extract` is gone; commit and poll its `task_id`.

References:

- [OpenViking OpenCode integration](https://docs.openviking.ai/en/agent-integrations/10-opencode).
- [OpenCode V2 MCP configuration](https://opencode.ai/v2/docs/mcp-servers).
- [OpenCode V2 native skill discovery](https://opencode.ai/v2/docs/skills).
- [Server deployment](https://docs.openviking.ai/en/guides/03-deployment).
- [Provider configuration](https://docs.openviking.ai/en/guides/01-configuration).
- [API-key authentication](https://docs.openviking.ai/en/guides/04-authentication).
- [Operation telemetry](https://docs.openviking.ai/en/guides/07-operation-telemetry).
- [LiteLLM Copilot authentication](https://docs.litellm.ai/docs/providers/github_copilot).
- [Ollama memory and GPU behavior](https://docs.ollama.com/faq).
