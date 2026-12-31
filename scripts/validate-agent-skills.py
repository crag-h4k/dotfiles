# scripts/validate-agent-skills.py
"""Validate the public, offline contract for cross-harness agent skills."""

from __future__ import annotations

import re
import hashlib
import json
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from urllib.parse import urlsplit


REPO_ROOT = Path(__file__).resolve().parents[1]
GIT_SKILL_IDS = ("git-publish", "pr-watch", "git-worktree")
CORE_SKILL_IDS = (
    "chezmoi-dotfiles", "dotfiles-compat", "handoff", "unslop-code", "unslop-text", "unslop-ui"
) + GIT_SKILL_IDS + ("shrooms",)
OPENVIKING_SKILL_IDS = ("openviking-memory", "openviking-skills", "ov-experience-memory", "openviking-cleanup", "openviking-import")
CAVEMAN_SKILL_IDS = ("caveman", "caveman-review")
SKILL_IDS = CORE_SKILL_IDS + OPENVIKING_SKILL_IDS + CAVEMAN_SKILL_IDS
GUIDANCE_FILES = (
    "AGENTS.md",
    "home/AGENTS.md",
    "scripts/AGENTS.md",
    "tests/AGENTS.md",
    ".github/AGENTS.md",
    "docs/AGENTS.md",
    "docs/opencode-maintenance.md",
    "home/dot_config/nvim/AGENTS.md",
    "home/dot_config/notify/AGENTS.md",
)
DOTFILES_SKILL_FILES = (
    "readonly_SKILL.md",
    "references/readonly_workflows.md",
    "references/readonly_decisions.md",
)
COMPAT_SKILL_FILES = (
    "readonly_SKILL.md",
    "references/readonly_opencode.md",
    "references/readonly_upstreams.md",
)
FIRST_PARTY_SKILL_IDS = ("chezmoi-dotfiles", "dotfiles-compat")
AI_FEATURES = (
    "claude_hooks",
    "codex_hooks",
    "statusline",
    "opencode",
    "copilot",
    "openviking",
    "codecompanion",
)
ALLOWED_URL_HOSTS = {
    "agentskills.io",
    "code.claude.com",
    "developers.openai.com",
    "docs.github.com",
    "github.com",
    "opencode.ai",
    "opentui.com",
    "raw.githubusercontent.com",
    "www.chezmoi.io",
}
PUBLIC_TEXT_FILES = (
    *GUIDANCE_FILES,
    "docs/agent-guidance.md",
    "docs/agent-skills.md",
    *(f"home/dot_local/share/agent-skills/chezmoi-dotfiles/{path}"
      for path in DOTFILES_SKILL_FILES),
    *(f"home/dot_local/share/agent-skills/dotfiles-compat/{path}"
      for path in COMPAT_SKILL_FILES),
    "home/dot_local/share/agent-skills/readonly_PROVENANCE.md",
    "home/dot_local/share/agent-skills/ov-experience-memory/readonly_SKILL.md",
    "home/dot_local/share/agent-skills/openviking-cleanup/readonly_SKILL.md",
    "home/dot_local/share/agent-skills/openviking-import/readonly_SKILL.md",
    "home/dot_config/opencode/commands/handoff.md",
    "home/dot_config/opencode/commands/dotfiles.md",
    "home/dot_config/opencode/commands/unslop.md",
    "home/dot_config/opencode/agents/ricer.md",
    "home/dot_local/share/agent-skills/handoff/readonly_SKILL.md",
    "home/dot_local/share/agent-skills/handoff/scripts/readonly_executable_snapshot.sh",
    *(f"home/dot_local/share/agent-skills/{skill_id}/readonly_SKILL.md"
      for skill_id in GIT_SKILL_IDS),
    *(f"home/dot_config/opencode/commands/{command}.md"
      for command in ("publish", "pr-watch", "worktree")),
)
# Environment variables the managed ~/.zshenv exports, and the skill that reads each.
DIRECTORY_VARIABLES = {
    "DOTFILES_WORKTREES_DIR": "home/dot_local/share/agent-skills/git-worktree/readonly_SKILL.md",
    "DOTFILES_AGENTS_DIR": "home/dot_local/share/agent-skills/handoff/readonly_SKILL.md",
}
EXPECTED_EXTERNALS = {
    ".local/share/agent-skills/unslop-code/SKILL.md": (
        "https://raw.githubusercontent.com/JCarterJohnson/vibecoded-design-tells/f7c4aefc2c797a66e55b49354a93917ab60d33ac/unslop-ai-code/skill/SKILL.md",
        "118b4e3a21630da847a7be1c9a27f5c47f027efb2c189ea8d47299f1566b5724",
    ),
    ".local/share/agent-skills/unslop-code/references/fitting-the-codebase.md": (
        "https://raw.githubusercontent.com/JCarterJohnson/vibecoded-design-tells/f7c4aefc2c797a66e55b49354a93917ab60d33ac/unslop-ai-code/skill/references/fitting-the-codebase.md",
        "c707ee0c655fafd6d97831318ff9affdc2279d9c446cdcf9dad5caba20c87b2b",
    ),
    ".local/share/agent-skills/unslop-code/references/tells.md": (
        "https://raw.githubusercontent.com/JCarterJohnson/vibecoded-design-tells/f7c4aefc2c797a66e55b49354a93917ab60d33ac/unslop-ai-code/skill/references/tells.md",
        "22983d016fc83cd5cab6388c1951caca2cdcf4ad5ec223b6b44988d86aed9321",
    ),
    ".local/share/agent-skills/unslop-code/scripts/unslop_code_scan.py": (
        "https://raw.githubusercontent.com/JCarterJohnson/vibecoded-design-tells/f7c4aefc2c797a66e55b49354a93917ab60d33ac/unslop-ai-code/skill/scripts/unslop_code_scan.py",
        "9c00940691034a1b7bae8a97e46c5e33073f67b66d42fb4468e18641e1edccc8",
    ),
    ".local/share/agent-skills/unslop-code/LICENSE": (
        "https://raw.githubusercontent.com/JCarterJohnson/vibecoded-design-tells/f7c4aefc2c797a66e55b49354a93917ab60d33ac/unslop-ai-code/LICENSE",
        "cf2ad096a80ad090167e532c6bc2a01880ca5811595fd657e7fd88b6071ab84a",
    ),
    ".local/share/agent-skills/unslop-text/SKILL.md": (
        "https://raw.githubusercontent.com/JCarterJohnson/vibecoded-design-tells/f7c4aefc2c797a66e55b49354a93917ab60d33ac/unslop-ai-text/skill/SKILL.md",
        "5e6dc683b8604110d0d6953b9499d069939c7c03f2aecf55ce4f94b664320737",
    ),
    ".local/share/agent-skills/unslop-text/references/tells.md": (
        "https://raw.githubusercontent.com/JCarterJohnson/vibecoded-design-tells/f7c4aefc2c797a66e55b49354a93917ab60d33ac/unslop-ai-text/skill/references/tells.md",
        "3346b94c4804555f7c132de6904fe049d866ca92e4c1218ea46e1de3432b64c6",
    ),
    ".local/share/agent-skills/unslop-text/references/writing-with-intent.md": (
        "https://raw.githubusercontent.com/JCarterJohnson/vibecoded-design-tells/f7c4aefc2c797a66e55b49354a93917ab60d33ac/unslop-ai-text/skill/references/writing-with-intent.md",
        "efdf1480ead5e1d061d071d052685b9fc14a55053dab27125c4c0494fb9381f3",
    ),
    ".local/share/agent-skills/unslop-text/scripts/unslop_text_scan.py": (
        "https://raw.githubusercontent.com/JCarterJohnson/vibecoded-design-tells/f7c4aefc2c797a66e55b49354a93917ab60d33ac/unslop-ai-text/skill/scripts/unslop_text_scan.py",
        "e494196e8e20fa3d44b9ff96c094b0deef9d46173fc4cd9ab7957ab6c8f05dea",
    ),
    ".local/share/agent-skills/unslop-text/LICENSE": (
        "https://raw.githubusercontent.com/JCarterJohnson/vibecoded-design-tells/f7c4aefc2c797a66e55b49354a93917ab60d33ac/LICENSE",
        "9ef1e40441ba739df595abddf19002d81c59fe25f4288ab0aef6c1cc3e17ea80",
    ),
    ".local/share/agent-skills/unslop-ui/SKILL.md": (
        "https://raw.githubusercontent.com/JCarterJohnson/vibecoded-design-tells/f7c4aefc2c797a66e55b49354a93917ab60d33ac/skill/SKILL.md",
        "e3f2f97441f8faffab7421dfef43f145155e1fbc06edc27813c04929174f6450",
    ),
    ".local/share/agent-skills/unslop-ui/references/choosing-a-look.md": (
        "https://raw.githubusercontent.com/JCarterJohnson/vibecoded-design-tells/f7c4aefc2c797a66e55b49354a93917ab60d33ac/skill/references/choosing-a-look.md",
        "1c83902d1bde857cfc33da43e6ae8683574a6734e821892565dce53cbcef0da4",
    ),
    ".local/share/agent-skills/unslop-ui/references/tells.md": (
        "https://raw.githubusercontent.com/JCarterJohnson/vibecoded-design-tells/f7c4aefc2c797a66e55b49354a93917ab60d33ac/skill/references/tells.md",
        "032176c6d9b2951769abc4f7ff618ff0219f2d052ba2599a6c1c27a827d72856",
    ),
    ".local/share/agent-skills/unslop-ui/scripts/devibe_scan.py": (
        "https://raw.githubusercontent.com/JCarterJohnson/vibecoded-design-tells/f7c4aefc2c797a66e55b49354a93917ab60d33ac/skill/scripts/devibe_scan.py",
        "6e516bea614831349525b608549257f97723315437cdbf52436f97213db48090",
    ),
    ".local/share/agent-skills/unslop-ui/LICENSE": (
        "https://raw.githubusercontent.com/JCarterJohnson/vibecoded-design-tells/f7c4aefc2c797a66e55b49354a93917ab60d33ac/LICENSE",
        "9ef1e40441ba739df595abddf19002d81c59fe25f4288ab0aef6c1cc3e17ea80",
    ),
}
EXPECTED_GATED_TARGETS = {
    ".local/share/agent-skills/PROVENANCE.md",
    *(f".local/share/agent-skills/{skill_id}" for skill_id in CORE_SKILL_IDS),
    ".claude/skills",
    *(f".agents/skills/{skill_id}" for skill_id in CORE_SKILL_IDS),
    ".config/opencode/commands/handoff.md",
    ".config/opencode/commands/dotfiles.md",
    ".config/opencode/commands/unslop.md",
    ".config/opencode/commands/publish.md",
    ".config/opencode/commands/pr-watch.md",
    ".config/opencode/commands/worktree.md",
    ".local/bin/prose-check",
    ".local/share/dotfiles/prose-check",
}
PROSE_CHECK_EXTERNALS = {
    ".local/share/dotfiles/prose-check/styles": (
        "archive",
        "https://github.com/tbhb/vale-ai-tells/releases/download/v1.37.0/ai-tells.zip",
        "f8d1e981abbfbac1aa092d1623a1ac9bc935f0b15e8071e7a072915abddf0570",
    ),
    ".local/share/dotfiles/prose-check/LICENSE-ai-tells": (
        "file",
        "https://raw.githubusercontent.com/tbhb/vale-ai-tells/dd60c5dc0d5432f71b0113fe2003fb06d069a71f/LICENSE",
        "adf519814a60378fc45fedaa358c6598cde3621154945180569784c79365d4ed",
    ),
}
OPENVIKING_EXTERNALS = {
    ".local/share/agent-skills/openviking-memory/SKILL.md": (
        "https://raw.githubusercontent.com/volcengine/OpenViking/9b9ac101f1c47a62c050a7d7bb372c6f36266302/examples/opencode-plugin/skills/openviking-memory/SKILL.md",
        "7acc32358ba98c8bde8ae8a711feb32b68adc50baeaca205702d9c45565067bd",
    ),
    ".local/share/agent-skills/openviking-skills/SKILL.md": (
        "https://raw.githubusercontent.com/volcengine/OpenViking/9b9ac101f1c47a62c050a7d7bb372c6f36266302/examples/opencode-plugin/skills/openviking-skills/SKILL.md",
        "e48e9776960ebb9aeca5a78df3d0661e4c4fb03f722cbf0b09b832f5df9e4207",
    ),
    ".local/share/dotfiles/openviking/ov-experience-memory-upstream.md": (
        "https://raw.githubusercontent.com/volcengine/OpenViking/9b9ac101f1c47a62c050a7d7bb372c6f36266302/examples/opencode-plugin/skills/ov-experience-memory/SKILL.md",
        "9490d86db2fcfa572e49bc0105f5916c1c4344f3691f74a0bc245a53045de7d8",
    ),
}
OPENVIKING_GATED_TARGETS = {
    f"{prefix}/{skill_id}"
    for prefix in (".local/share/agent-skills", ".agents/skills")
    for skill_id in OPENVIKING_SKILL_IDS
}
CAVEMAN_EXTERNALS = {
    ".local/share/agent-skills/caveman/SKILL.md": (
        "https://raw.githubusercontent.com/JuliusBrussee/caveman/2e08b9177c07bb7249a8a2d1a6758e5db281d002/skills/caveman/SKILL.md",
        "415d43518f2b1a9498c15a445d4657117b129ee5e81b19454ce348439cc6672b",
    ),
    ".local/share/agent-skills/caveman-review/SKILL.md": (
        "https://raw.githubusercontent.com/JuliusBrussee/caveman/2e08b9177c07bb7249a8a2d1a6758e5db281d002/skills/caveman-review/SKILL.md",
        "599330563f19b5c59c3efddffcd7e8d9098b74c29817ab422ccd3253b103fcb8",
    ),
    **{f".local/share/agent-skills/{skill}/LICENSE": (
        "https://raw.githubusercontent.com/JuliusBrussee/caveman/2e08b9177c07bb7249a8a2d1a6758e5db281d002/LICENSE",
        "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    ) for skill in CAVEMAN_SKILL_IDS},
}
CAVEMAN_GATED_TARGETS = {
    f"{prefix}/{skill}"
    for prefix in (".local/share/agent-skills", ".agents/skills")
    for skill in CAVEMAN_SKILL_IDS
}


def scan_public_text(label: str, text: str) -> list[str]:
    """Return public-boundary violations in one authored text file."""
    checks = (
        (
            "private-key material",
            re.compile(r"BEGIN [A-Z ]*PRIVATE KEY", re.IGNORECASE),
        ),
        (
            "cloud access-key material",
            re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
        ),
        (
            "service token material",
            re.compile(r"\b(?:gh[oprs]|xox[baprs])_[A-Za-z0-9]{10,}\b"),
        ),
        (
            "model API-key material",
            re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
        ),
        (
            "credential assignment",
            re.compile(
                r"\b(?:api[_-]?key|secret|token|passwd|password)\s*[:=]\s*"
                r"[\"']?(?!example|placeholder|redacted)[A-Za-z0-9_./+=-]{8,}",
                re.IGNORECASE,
            ),
        ),
        (
            "real home path",
            re.compile(
                r"(?<![A-Za-z0-9._-])/(?:Users|home)/"
                r"(?!example(?:/|\b)|runner(?:/|\b)|user(?:/|\b))"
                r"[A-Za-z][A-Za-z0-9_.-]*"
            ),
        ),
        ("work-tree shorthand", re.compile(r"(?:^|\s)~/(?:work|workspace)(?:/|\b)")),
        (
            "personal or corporate email",
            re.compile(
                r"\b[A-Za-z0-9._%+-]+@"
                r"(?!(?:example\.com|example\.invalid|users\.noreply\.github\.com)\b)"
                r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
            ),
        ),
        (
            "corporate name",
            re.compile(r"\b[A-Z][A-Za-z0-9]+Corp(?:oration)?\b"),
        ),
        (
            "internal codename declaration",
            re.compile(r"\b(?:internal[- ]name|project[- ]codename)\s*[:=]", re.IGNORECASE),
        ),
        (
            "private endpoint",
            re.compile(r"\b(?:[A-Za-z0-9-]+\.)+(?:corp|internal)(?:\.[A-Za-z0-9-]+)+\b", re.IGNORECASE),
        ),
        (
            "private MCP configuration",
            re.compile(r"^\s*(?:mcp|mcpServers)\s*[:=]", re.IGNORECASE | re.MULTILINE),
        ),
        (
            "Jira-style identifier",
            re.compile(r"\b(?!(?:SHA|UTF|RFC|ISO)-)[A-Z][A-Z0-9]{2,}-[0-9]+\b"),
        ),
        (
            "UUID",
            re.compile(
                r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-"
                r"[0-9a-f]{4}-[0-9a-f]{12}\b",
                re.IGNORECASE,
            ),
        ),
    )
    errors = [f"{label}: contains {name}" for name, pattern in checks if pattern.search(text)]

    for raw_url in re.findall(r"https?://[^\s<>\])}\"']+", text):
        url = raw_url.rstrip(".,;:")
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()
        if host not in ALLOWED_URL_HOSTS:
            errors.append(f"{label}: URL uses unexpected host {host or '<missing>'}")
            continue
        if re.search(r"/(?:main|master|latest)(?:/|$)", parsed.path, re.IGNORECASE):
            errors.append(f"{label}: URL uses a mutable ref: {url}")
        if host == "raw.githubusercontent.com":
            parts = parsed.path.strip("/").split("/")
            if len(parts) < 4 or not re.fullmatch(r"[0-9a-f]{40}", parts[2]):
                errors.append(f"{label}: raw GitHub URL lacks an exact commit: {url}")
        if host == "github.com" and "/tree/" in parsed.path:
            ref = parsed.path.split("/tree/", maxsplit=1)[1].split("/", maxsplit=1)[0]
            if not re.fullmatch(r"[0-9a-f]{40}", ref):
                errors.append(f"{label}: GitHub tree URL lacks an exact commit: {url}")
    return errors


def component_config(enabled_features: set[str]) -> str:
    """Build an isolated configs-only fixture for the AI selection matrix."""
    lines = [
        '[data]\ninstallMode = "configs"\npalette = "dracula"',
        "[data.components]",
        "zsh = false",
        "tmux = false",
        "neovim = false",
        "[data.components.ai]",
    ]
    lines.extend(
        f"{feature} = {str(feature in enabled_features).lower()}"
        for feature in AI_FEATURES
    )
    lines.extend(
        (
            "[data.components.git]",
            "config = false",
            "personal = false",
            "ignore_global = false",
            "[data.components.terminal]",
            "ghostty = false",
            "iterm2 = false",
        )
    )
    return "\n".join(lines) + "\n"


def render_template(root: Path, source: str, enabled_features: set[str]) -> str:
    """Render a chezmoi template with a complete synthetic AI component table."""
    with tempfile.TemporaryDirectory() as temp_dir:
        config = Path(temp_dir) / "chezmoi.toml"
        config.write_text(component_config(enabled_features), encoding="utf-8")
        result = subprocess.run(
            [
                "chezmoi",
                "execute-template",
                "--source",
                str(root),
                "--config",
                str(config),
            ],
            input=(root / source).read_text(encoding="utf-8"),
            text=True,
            capture_output=True,
            check=False,
        )
    if result.returncode:
        raise RuntimeError(f"could not render {source}: {result.stderr.strip()}")
    return result.stdout


def validate_external_contract(root: Path) -> list[str]:
    """Check exact pins, checksums, readonly mode, and AI gating."""
    errors: list[str] = []
    shrooms_manifest = root / "home/.chezmoitemplates/shrooms-checksums"
    shrooms_checksums = json.loads(shrooms_manifest.read_text(encoding="utf-8"))
    shrooms_required = {"LICENSE", "MIXTURE.md", "SKILL.md", "almanac/README.md"}
    if not shrooms_required <= shrooms_checksums.keys():
        errors.append("Shrooms manifest is missing required files")
    for path, checksum in shrooms_checksums.items():
        if path not in shrooms_required and not re.fullmatch(
            r"almanac/[a-z0-9-]+/(README\.md|data\.json)", path
        ):
            errors.append(f"Shrooms manifest includes an unexpected path: {path}")
        if not re.fullmatch(r"[0-9a-f]{64}", checksum):
            errors.append(f"Shrooms manifest has an invalid SHA-256: {path}")
    shrooms_url = (
        "https://raw.githubusercontent.com/xraymemory/shrooms.md/"
        "f947c6e51a071a048b22827977c508e0b1952779/"
    )
    upstream_experience = ".local/share/dotfiles/openviking/ov-experience-memory-upstream.md"
    disabled = tomllib.loads(render_template(root, "home/.chezmoiexternal.toml", set()))
    leaked = sorted(
        key for key in disabled
        if key.startswith(".local/share/agent-skills/") or key == upstream_experience
    )
    if leaked:
        errors.append(f"disabled AI rendered agent-skill externals: {', '.join(leaked)}")

    for feature in AI_FEATURES:
        rendered = tomllib.loads(
            render_template(root, "home/.chezmoiexternal.toml", {feature})
        )
        actual = {
            key: value
            for key, value in rendered.items()
            if key.startswith(".local/share/agent-skills/") or key == upstream_experience
        }
        expected = dict(EXPECTED_EXTERNALS)
        expected.update({
            f".local/share/agent-skills/shrooms/{path}": (shrooms_url + path, checksum)
            for path, checksum in shrooms_checksums.items()
        })
        if feature == "openviking":
            expected.update(OPENVIKING_EXTERNALS)
        if feature == "opencode":
            expected.update(CAVEMAN_EXTERNALS)
        if set(actual) != set(expected):
            errors.append(f"AI feature {feature} rendered an unexpected external file set")
            continue
        for target, (expected_url, expected_sha256) in expected.items():
            spec = actual[target]
            checksum = spec.get("checksum", {}).get("sha256")
            if spec.get("type") != "file":
                errors.append(f"{target}: external type must be file")
            if spec.get("url") != expected_url:
                errors.append(f"{target}: URL does not match its audited immutable pin")
            if checksum != expected_sha256:
                errors.append(f"{target}: SHA-256 does not match its audited value")
            if spec.get("readonly") is not True:
                errors.append(f"{target}: external must be read-only")
            if spec.get("executable", False) is not False:
                errors.append(f"{target}: external must be non-executable")
            if "refreshPeriod" in spec or "urls" in spec:
                errors.append(f"{target}: external must not have mutable refresh or fallback URLs")
        prose_check = {key: value for key, value in rendered.items()
                       if key.startswith(".local/share/dotfiles/prose-check/")}
        if set(prose_check) != set(PROSE_CHECK_EXTERNALS):
            errors.append(f"AI feature {feature} rendered an unexpected prose-check external set")
            continue
        for target, (kind, expected_url, expected_sha256) in PROSE_CHECK_EXTERNALS.items():
            spec = prose_check[target]
            if spec.get("type") != kind or spec.get("url") != expected_url:
                errors.append(f"{target}: external does not match its audited immutable pin")
            if spec.get("checksum", {}).get("sha256") != expected_sha256:
                errors.append(f"{target}: SHA-256 does not match its audited value")
            if "refreshPeriod" in spec or "urls" in spec:
                errors.append(f"{target}: external must not have mutable refresh or fallback URLs")
    leaked_prose = sorted(key for key in disabled if key.startswith(".local/share/dotfiles/prose-check/"))
    if leaked_prose:
        errors.append(f"disabled AI rendered prose-check externals: {', '.join(leaked_prose)}")
    return errors


def validate_ignore_contract(root: Path) -> list[str]:
    """Check that every AI sub-feature controls the same per-path asset set."""
    errors: list[str] = []
    disabled = set(render_template(root, "home/.chezmoiignore", set()).splitlines())
    missing = (EXPECTED_GATED_TARGETS | OPENVIKING_GATED_TARGETS | CAVEMAN_GATED_TARGETS) - disabled
    if missing:
        errors.append(f"disabled AI fails to ignore: {', '.join(sorted(missing))}")

    forbidden_whole_dirs = {".agents/skills"}
    if disabled & forbidden_whole_dirs:
        errors.append("AI gate ignores a whole harness skills directory")

    for feature in AI_FEATURES:
        enabled = set(
            render_template(root, "home/.chezmoiignore", {feature}).splitlines()
        )
        still_ignored = EXPECTED_GATED_TARGETS & enabled
        if still_ignored:
            errors.append(
                f"AI feature {feature} still ignores: {', '.join(sorted(still_ignored))}"
            )
        for target in OPENVIKING_GATED_TARGETS:
            if (target in enabled) != (feature != "openviking"):
                errors.append(f"AI feature {feature} incorrectly gates {target}")
        for target in CAVEMAN_GATED_TARGETS:
            if (target in enabled) != (feature != "opencode"):
                errors.append(f"AI feature {feature} incorrectly gates {target}")
    return errors


def validate_layout(root: Path) -> list[str]:
    """Check the canonical store, agent links, and Claude compatibility root."""
    errors: list[str] = []
    expected_agent_links = {
        root / f"home/dot_{harness}/skills/symlink_{skill_id}"
        for harness in ("agents",)
        for skill_id in SKILL_IDS
    }
    actual_agent_links = {
        path
        for harness in ("agents",)
        for path in (root / f"home/dot_{harness}/skills").glob("*")
        if path.is_file()
    }
    if actual_agent_links != expected_agent_links:
        unexpected = sorted(str(path.relative_to(root)) for path in actual_agent_links - expected_agent_links)
        missing = sorted(str(path.relative_to(root)) for path in expected_agent_links - actual_agent_links)
        if unexpected:
            errors.append(f"unexpected harness skill source files: {', '.join(unexpected)}")
        if missing:
            errors.append(f"missing harness skill source files: {', '.join(missing)}")

    effective_ids: set[str] = set()
    for link_source in expected_agent_links & actual_agent_links:
        skill_id = link_source.name.removeprefix("symlink_")
        expected_target = f"../../.local/share/agent-skills/{skill_id}"
        if link_source.read_text(encoding="utf-8").strip() != expected_target:
            errors.append(f"{link_source.relative_to(root)}: unexpected symlink target")
        effective_ids.add(skill_id)
    if effective_ids != set(SKILL_IDS):
        errors.append("compatibility roots do not resolve to one effective ID per skill")

    claude_root = root / "home/dot_claude/symlink_skills"
    if not claude_root.is_file() or claude_root.read_text(encoding="utf-8").strip() != "../.agents/skills":
        errors.append("Claude compatibility root must link to ~/.agents/skills")

    forbidden_whole_directory_sources = (
        "home/dot_agents/symlink_skills",
        "home/dot_codex/symlink_skills",
        "home/dot_config/opencode/symlink_skills",
    )
    for source in forbidden_whole_directory_sources:
        if (root / source).exists():
            errors.append(f"{source}: whole-directory skill symlinks are forbidden")

    if (root / "home/dot_claude/skills").exists():
        errors.append("home/dot_claude/skills: per-skill Claude links must not coexist with the root link")

    unexpected_roots = (
        "home/dot_copilot/skills",
        "home/dot_codex/skills",
        "home/dot_config/opencode/skills",
    )
    for source in unexpected_roots:
        if (root / source).exists():
            errors.append(f"{source}: unexpected harness-specific skill copy")

    canonical_root = root / "home/dot_local/share/agent-skills"
    expected_managed = {
        canonical_root / "readonly_PROVENANCE.md",
        canonical_root / "handoff/readonly_SKILL.md",
        canonical_root / "handoff/scripts/readonly_executable_snapshot.sh",
        canonical_root / "ov-experience-memory/readonly_SKILL.md",
        canonical_root / "openviking-cleanup/readonly_SKILL.md",
        canonical_root / "openviking-import/readonly_SKILL.md",
        canonical_root / "private_caveman/.keep",
        canonical_root / "private_caveman-review/.keep",
        *(canonical_root / "chezmoi-dotfiles" / path for path in DOTFILES_SKILL_FILES),
        *(canonical_root / "dotfiles-compat" / path for path in COMPAT_SKILL_FILES),
        *(canonical_root / skill_id / name for skill_id in GIT_SKILL_IDS
          for name in ("readonly_SKILL.md", "readonly_LICENSE")),
    }
    actual_managed = {path for path in canonical_root.rglob("*") if path.is_file()}
    if actual_managed != expected_managed:
        errors.append("canonical source contains unexpected managed files")

    return errors


def validate_component_contract(root: Path) -> list[str]:
    """Ensure writing-quality assets stay an automatic child of AI."""
    errors: list[str] = []
    forbidden_toggle = re.compile(r"writing[-_]?quality", re.IGNORECASE)
    for relative in (
        "home/.chezmoi.toml.tmpl",
        "home/.chezmoiscripts/run_after_00-install.sh.tmpl",
        "scripts/install.sh",
        "scripts/package-plan.sh",
    ):
        path = root / relative
        if not path.is_file():
            errors.append(f"{relative}: required component file is missing")
        elif forbidden_toggle.search(path.read_text(encoding="utf-8")):
            errors.append(f"{relative}: writing quality must not have a separate toggle")
    return errors


def validate_maintainer_skill(root: Path) -> list[str]:
    """Check the first-party manifests without imposing a tool permission policy."""
    errors: list[str] = []
    for skill_id in FIRST_PARTY_SKILL_IDS:
        text = (
            root / f"home/dot_local/share/agent-skills/{skill_id}/readonly_SKILL.md"
        ).read_text(encoding="utf-8")
        match = re.match(r"\A---\n(.*?)\n---\n", text, re.DOTALL)
        if match is None:
            errors.append(f"{skill_id}: missing YAML frontmatter")
            continue
        header = match.group(1)
        if not re.search(rf"^name: {re.escape(skill_id)}$", header, re.MULTILINE):
            errors.append(f"{skill_id}: manifest name must match its discovery ID")
        if not re.search(r"^description: \S", header, re.MULTILINE):
            errors.append(f"{skill_id}: missing discovery description")
        if re.search(r"^allowed-tools:", header, re.MULTILINE):
            errors.append(f"{skill_id}: manifest must not pre-approve tools")
        if re.search(
            r"(?:disable-model-invocation:\s*true|opencode/autoinvoke:\s*false)", header
        ):
            errors.append(f"{skill_id}: normal model selection must remain enabled")
    return errors


def validate_experience_adapter(root: Path) -> list[str]:
    """Check the locally adapted skill still resolves under its upstream ID."""
    path = root / "home/dot_local/share/agent-skills/ov-experience-memory/readonly_SKILL.md"
    text = path.read_text(encoding="utf-8")
    match = re.match(r"\A---\n(.*?)\n---\n", text, re.DOTALL)
    if match is None:
        return ["ov-experience-memory: missing YAML frontmatter"]
    header = match.group(1)
    errors = []
    if not re.search(r"^name: ov-experience-memory$", header, re.MULTILINE):
        errors.append("ov-experience-memory: manifest name must match its discovery ID")
    if not re.search(r"^description: \S", header, re.MULTILINE):
        errors.append("ov-experience-memory: missing discovery description")
    if re.search(r"^allowed-tools:", header, re.MULTILINE):
        errors.append("ov-experience-memory: manifest must not pre-approve tools")
    return errors


def validate_invocation_policy(root: Path) -> list[str]:
    """Check command safety and that no retired Humanizer asset remains."""
    errors: list[str] = []
    retired = (
        "home/dot_local/share/agent-skills/humanizer",
        "home/dot_agents/skills/symlink_humanizer",
        "home/dot_config/opencode/commands/humanize.md",
    )
    for relative in retired:
        if (root / relative).exists():
            errors.append(f"{relative}: Humanizer is retired; remove it")
    for command in ("dotfiles", "handoff", "unslop", "publish", "pr-watch", "worktree"):
        text = (root / f"home/dot_config/opencode/commands/{command}.md").read_text(
            encoding="utf-8"
        )
        if re.search(r"!`", text):
            errors.append(f"OpenCode /{command} command contains a shell block")
    return errors


def validate_public_text(root: Path) -> list[str]:
    """Scan the authored public surface for identity and trust-boundary leaks."""
    errors: list[str] = []
    for relative in PUBLIC_TEXT_FILES:
        path = root / relative
        if not path.is_file():
            errors.append(f"{relative}: required public file is missing")
            continue
        errors.extend(scan_public_text(relative, path.read_text(encoding="utf-8")))
    return errors


def validate_directory_contract(root: Path) -> list[str]:
    """Check that each skill reads a directory variable that ~/.zshenv exports."""
    errors: list[str] = []
    zshenv = (root / "home/dot_zshenv.tmpl").read_text(encoding="utf-8")
    for name, skill in DIRECTORY_VARIABLES.items():
        if f"export {name}=" not in zshenv:
            errors.append(f"home/dot_zshenv.tmpl does not export {name}")
        if name not in (root / skill).read_text(encoding="utf-8"):
            errors.append(f"{skill}: does not read {name}")
    return errors


def validate_git_skill_manifests(root: Path) -> list[str]:
    """Check discovery IDs and preserve the audited upstream license bytes."""
    errors: list[str] = []
    for skill_id in GIT_SKILL_IDS:
        package = root / "home/dot_local/share/agent-skills" / skill_id
        text = (package / "readonly_SKILL.md").read_text(encoding="utf-8")
        match = re.match(r"\A---\n(.*?)\n---\n", text, re.DOTALL)
        if match is None:
            errors.append(f"{skill_id}: missing YAML frontmatter")
            continue
        header = match.group(1)
        if not re.search(rf"^name: {re.escape(skill_id)}$", header, re.MULTILINE):
            errors.append(f"{skill_id}: manifest name must match its discovery ID")
        if not re.search(r"^description: \S", header, re.MULTILINE):
            errors.append(f"{skill_id}: missing discovery description")
        if re.search(r"^allowed-tools:", header, re.MULTILINE):
            errors.append(f"{skill_id}: manifest must not pre-approve tools")
        license_hash = hashlib.sha256((package / "readonly_LICENSE").read_bytes()).hexdigest()
        if license_hash != "61d89de7646effdaba2d0a4ab7bd0eba60b4094b83efe5bc73c7940e43e93fc6":
            errors.append(f"{skill_id}: MIT notice differs from the audited upstream license")
    return errors


def validate_repository(root: Path = REPO_ROOT) -> list[str]:
    """Run every offline agent-skill validation."""
    errors: list[str] = []
    if not (root / ".chezmoiroot").is_file():
        return [f"{root}: not a dotfiles repository root"]
    for validator in (
        validate_external_contract,
        validate_ignore_contract,
        validate_layout,
        validate_component_contract,
        validate_maintainer_skill,
        validate_experience_adapter,
        validate_git_skill_manifests,
        validate_directory_contract,
        validate_invocation_policy,
        validate_public_text,
    ):
        try:
            errors.extend(validator(root))
        except (OSError, RuntimeError, subprocess.SubprocessError, tomllib.TOMLDecodeError) as error:
            errors.append(f"{validator.__name__}: {error}")
    return errors


def main() -> int:
    errors = validate_repository()
    if errors:
        for error in errors:
            print(f"validate-agent-skills: {error}", file=sys.stderr)
        return 1
    print(
        "validate-agent-skills: OK - exact pins, AI gates, per-skill links, "
        "command safety, and public boundary"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
