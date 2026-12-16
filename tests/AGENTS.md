# Test isolation and deployment evidence

Read `docs/ci.md` for the actual platform gate and `.pre-commit-config.yaml` for
the available hooks. Use the existing test style and fixtures for each subsystem.

- Ordinary tests use disposable homes, configs, destinations, runtime/state
  directories, and package-manager stubs. Do not install packages into the real
  account, refresh its sources, modify live overrides, or remove an existing
  home-directory test tree.
- Keep real chezmoi applies offline. chezmoi downloads an archive external to
  list its members even under `--exclude=externals`, so test environments set
  `DOTFILES_TEST_SKIP_ARCHIVES=1` and point `HTTPS_PROXY` and `HTTP_PROXY` at a
  closed loopback port. A new network dependency then fails at once instead of
  hanging on a slow download. Pass `--exclude=externals` to applies that do not
  test externals.
- Clear inherited Git repository environment variables before fixture subprocesses,
  including indirect Git calls from `chezmoi init`. A temporary cwd or `git -C`
  does not override `GIT_DIR`, `GIT_COMMON_DIR`, or `GIT_INDEX_FILE` from a commit
  hook. Cover this with a disposable linked-worktree regression when testing init.
- Package-mode deployment tests are a separate, explicit operation in their
  controlled CI environments. Preserve fully unattended execution and run the
  installation as the fixture's non-root user.
- Tmux tests use separate servers/sockets. Do not kill or rewrite a user's live
  server to obtain isolation. Keep terminal-response and interactive prompt
  tests on a controlled pseudo-TTY.
- Exercise behavior: approved candidates match installation, current versions
  skip work, decline has no package side effects, merges preserve unknown keys,
  and failure leaves the previous runtime usable. Avoid asserting prose or
  private implementation details just because they are easy to match.
- Component coverage includes selected and unselected files/externals, each AI
  sub-feature, OS-specific output, and old/local state when relevant. Guidance
   under `home/` must be absent from all managed target lists and archives,
   except the explicitly managed OpenCode global instruction file.
- Skill tests preserve unrelated local skills, resolve compatibility links to
  one canonical copy, and validate the deployed manifest and references offline.

Use the pinned Bats environment through prek; a global `bats` binary is not
required. If the hook fails but the suite passed elsewhere, reproduce the actual
hook, account, environment, and checkout. Report missing prerequisites explicitly.

Runtime deployment smoke checks must launch the managed applications and verify
their configuration and notifier behavior. Successful chezmoi exit status alone
does not establish a working workstation. Keep both native macOS and Trixie
deployment checks; improve their speed through caching and parallel jobs.
