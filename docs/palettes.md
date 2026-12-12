<!-- docs/palettes.md -->
# Palette catalog

One palette selection drives Ghostty, iTerm2, tmux, notifications, Claude,
Codex, OpenCode, OpenChamber, and Neovim. The point is to change the colors once
and avoid nearly matching copies.

## Table of Contents

- [How it works](#how-it-works)
- [What determines the palettes](#what-determines-the-palettes)
- [When to run the generator](#when-to-run-the-generator)
- [base16 to semantic mapping](#base16-to-semantic-mapping)
- [OpenCode V2 theme](#opencode-v2-theme)
- [OpenChamber theme](#openchamber-theme)
- [Picker preview](#picker-preview)
- [Add a scheme](#add-a-scheme)
- [Command line](#command-line)
- [Submodule setup](#submodule-setup)

## How it works

`home/.chezmoidata/palettes.yaml` is the committed catalog. Each entry contains
the raw base16 colors, semantic keys, a 16-color ANSI array, and notification
tints.

`scripts/build-palettes.py` generates it from the `tinted-theming/schemes`
collection in the `vendor/tinted-schemes` submodule.

The generator is an authoring tool. `chezmoi apply` consumes the committed
YAML, so a new machine can render colors without the submodule, Python, or a
network connection.

Neovim reads the same 16 colors through `RRethy/base16-nvim`, keeping its
syntax colors aligned with the terminal ANSI palette.

## What determines the palettes

The `CURATED` list in `scripts/build-palettes.py`. Each row is
`(output_id, display_name, source_scheme_file)`:

- `output_id` is what `data.palette` stores and what the picker shows after the
  name, as `(<output_id>)`.
- `display_name` is the label in the picker.
- `source_scheme_file` is the base16 or base24 YAML under the submodule.

The submodule contains hundreds of schemes. Only rows in `CURATED` are emitted
and validated. The first row, `dracula`, is the default. There are 21 rows.
New rows go at the end: the typed menu numbers themes by position, so a number
someone already knows must keep meaning the same theme.

`gruvbox-dark` and `tokyo-night` retain their historical IDs so existing
`data.palette` values keep working.

Some upstream base16 files assign hues loosely. `github-dark` puts orange in
`base08`, light blue in `base0B`, and red in `base0E`, so its semantic red is
orange and its semantic green is light blue. The picker preview shows that
honestly, and so do the notifications. Check a new scheme's swatches before
keeping it.

## When to run the generator

Authoring time only, never at `chezmoi apply` or `init`. Run it when you:

- edit the `CURATED` list (add, remove, or repoint a scheme), or
- bump the `vendor/tinted-schemes` submodule to a newer upstream commit.

There is no regeneration schedule. CI runs `build-palettes.py --check` and
fails when the committed catalog differs from fresh output. The same check runs
in prek and skips itself if the submodule is not initialized.

Run `scripts/build-opencode-theme.py` after every catalog regeneration. It
reads the committed `palettes.yaml`, not the submodule, so its `--check` never
skips. See [OpenCode V2 theme](#opencode-v2-theme).

## base16 to semantic mapping

| Semantic key | base16 source | Notes |
| --- | --- | --- |
| background | base00 | |
| surface | base01 | falls back to base02 when base01 is darker than base00 |
| selection | base02 | |
| comment | base03 | |
| foreground / cursor / white | base05 | |
| black | base00 | |
| red / green / yellow | base08 / base0B / base0A | |
| blue / cyan | base0D / base0C | |
| purple / pink | base0E | base16 has no separate pink |
| orange | base09 | |

ANSI normal 0–7 map to base00, base08, base0B, base0A, base0D, base0E, base0C,
and base05. ANSI bright 8–15 anchor the ends with base03 and base07.

Middle bright colors use base24 slots when available. For base16 sources, the
normal colors are lightened by about 12% in HLS.

Notification tints blend each accent toward base00, then darken until the
accent reaches roughly 3:1 contrast against the tint.

## OpenCode V2 theme

`~/.config/opencode/themes/gud-lucent.json` is a native OpenCode V2 theme
document. OpenCode 2.0.29 migrates any theme file with a top-level `theme` key
as V1 and parses everything else as V2. The V1 migration guessed hue names from
color angles, so `hue.yellow` could be missing or point at another palette
color (palette green on Gruvbox). Plugins that read `context.theme` saw those
guesses. The V2 document names each hue after its palette key instead.

Hue scales need OKLCH math that a chezmoi template cannot do.
`scripts/build-opencode-theme.py` precomputes them from the committed catalog
into `home/.chezmoidata/opencode-theme.yaml`, and the template picks one entry
through `data.palette`.

| Theme hue | Step 200 | Other steps |
| --- | --- | --- |
| `red`, `orange`, `yellow`, `green`, `cyan`, `blue`, `purple`, `pink` | Palette color of the same name | OpenCode's own OKLCH ramp, lighter at 100 and darker toward 900 |
| `gray`, aliased as `neutral` | `foreground` | 400 `comment`, 600 `selection`, 700 `surface`, 800 `background`; the rest interpolate |
| `accent` | Alias of `pink` | Same as `pink` |
| `interactive` | Alias of `purple` | Same as `purple` |

The semantic tokens keep the look of the old V1 file. Text is `foreground`,
muted text is `comment`, and feedback error, warning, success, and info are
red, orange, green, and blue. `diff.background.context` is `surface`; added and
removed diff backgrounds use the notification tints. The base background and
every raised surface are `transparent`, so terminal opacity still shows
through. Agents without their own color cycle through cyan, pink, green,
orange, purple, red, and blue, skipping any hue whose color repeats an earlier
one.

The document defines only the palette's own mode, which is dark for every
current scheme. OpenCode falls back to it when light mode is requested.

`tests/test_opencode_theme.py` renders every palette and checks the resolved
tokens with a small stdlib resolver; it runs in prek and CI.
`tests/test_opencode_theme.mjs` resolves the same documents through
`@opencode/theme`. The package is not a repository dependency, so the suite
skips unless `OPENCODE_THEME_MODULE` names an installed copy:

```sh
OPENCODE_THEME_MODULE=/path/to/node_modules/@opencode/theme \
  node --test tests/test_opencode_theme.mjs
```

## OpenChamber theme

With `ai > openchamber` selected, `home/dot_config/openchamber/themes/dotfiles.json.tmpl`
renders the selected palette into `~/.config/openchamber/themes/dotfiles.json`.
OpenChamber reads its own theme format. Its bundled themes can have the same
names as the catalog entries and still use different colors.

Changing `data.palette` and applying again updates the same `dotfiles` theme.
OpenChamber watches the directory and reloads the colors in open windows.
See [OpenChamber settings](operation.md#openchamber-settings) for how the
browser and desktop select it.

## Picker preview

The `theme` setup action in `chezmoi init` opens a picker that shows each
theme as it will look. Chezmoi does not load `.chezmoidata` while it renders
`home/.chezmoi.toml.tmpl`, so the generator also writes a small list into that
template, between the `GENERATED-PALETTES-BEGIN` and `-END` markers. Each entry
holds the id, the name, and the background, foreground, and seven accents (red,
orange, yellow, green, cyan, blue, purple). A color is a pair: the truecolor
`r;g;b` triplet and the nearest xterm-256 index. The generator does the color
math, so the template needs none. The index search covers the 6x6x6 cube and
the gray ramp (16 to 255) and skips 0 to 15, which terminals remap.

Both pickers draw one row per theme: the name in the theme's foreground on its
background, padded to a column, then the accents as two full blocks each, a
reset, and the plain id.

```text
 Dracula              ██████████████  (dracula)
```

- With Gum, the rows are the `gum filter` options. Gum fuzzy-matches the plain
  text and hands the choice back with the color stripped, so the template maps
  it to a palette by the trailing `(<id>)`. The parentheses keep `gruvbox-dark`
  and `gruvbox-dark-hard` apart. The current theme is listed first, so Enter
  keeps it.
- Without Gum (the usual first run, since `install.sh` installs Gum later), the
  numbered list goes straight to the terminal and `promptString` asks only
  `Enter a number; press Enter to keep <name>`. Numbers follow the order of
  `CURATED`. Escape bytes stay out of the prompt text because chezmoi's prompt
  mis-measures them.

Color mode:

| Environment | Rows |
| --- | --- |
| `NO_COLOR` set, or `TERM=dumb` | Plain text, no escapes |
| `COLORTERM` is `truecolor` or `24bit` | `38;2;r;g;b` and `48;2;r;g;b` |
| Anything else | `38;5;n` and `48;5;n` from the precomputed indexes |
| Gum, with `TERM` starting `screen` or `tmux` | The 256-color indexes, even with `COLORTERM` set |

The last row exists because Gum 2.x caps itself to 256 colors under tmux and
quantizes truecolor badly (Dracula's gray background lands on navy). Explicit
256-color codes pass through untouched. Matched letters in the filter lose the
row's background while Gum highlights them; that is Gum's own styling.

`DOTFILES_PALETTE`, `DOTFILES_NO_TUI`, a saved palette, and leaving the `theme`
action unchecked behave as before and never open the picker.

## Add a scheme

1. Find the scheme id under `vendor/tinted-schemes/base16/` or `base24/`.
2. Add a row to `CURATED` in `scripts/build-palettes.py`.
3. Regenerate both outputs, then commit the changed
   `home/.chezmoidata/palettes.yaml`, `home/.chezmoidata/opencode-theme.yaml`,
   and `home/.chezmoi.toml.tmpl` (its picker list carries the preview colors):

   ```sh
   python3 scripts/build-palettes.py
   python3 scripts/build-opencode-theme.py
   ```

Removing a scheme is the same edit in reverse. `validate-palettes.sh` renders every
catalog entry across all consumers, so a broken scheme fails prek.

## Command line

```sh
# regenerate after editing CURATED or bumping the submodule
python3 scripts/build-palettes.py

# CI drift gate (skips if the submodule is absent)
python3 scripts/build-palettes.py --check

# generate from a checkout outside the submodule path
python3 scripts/build-palettes.py --schemes-dir /path/to/tinted-theming-schemes

# regenerate the OpenCode hue scales from the committed catalog
python3 scripts/build-opencode-theme.py

# their drift gate (runs without the submodule)
python3 scripts/build-opencode-theme.py --check
```

`--out` and `--toml` override the catalog and the config template the picker list is
written into. `build-opencode-theme.py` takes `--palettes` and `--out`. Both
scripts print these examples with `--help`.

## Submodule setup

```sh
git -C ~/.local/share/chezmoi submodule add \
  https://github.com/tinted-theming/schemes vendor/tinted-schemes
python3 ~/.local/share/chezmoi/scripts/build-palettes.py
```

`vendor/` is ignored by chezmoi (never written into `~`) and excluded from lint. CI
checks out submodules so `--check` can verify the catalog.
