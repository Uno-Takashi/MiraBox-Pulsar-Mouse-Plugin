---
name: maintenance
description: Periodic maintenance of this repository. Fixes known vulnerabilities first, then updates the Dev Container, the GitHub Actions (pinned to commit SHAs), Python and the uv dependencies, fixes the code when an update breaks it, checks the upstream protocol and SDK sources for changes, and merges small pull requests once CI is green. Asks whether to publish a patch release afterwards. Use when asked for "maintenance", "update the dependencies", "security patches", "upgrade", or when called by bulk-maintenance.
---

# maintenance — security fixes, dependency and toolchain updates

Read [AGENTS.md](../../../AGENTS.md) first; its rules (hardware safety, English, tests, images, versions) apply here.

- Working directory `<W>` is `.maintenance/` at the repository root (git-ignored): notes, logs, worktrees.
- `<D>` is today's date (`date +%F`), used in branch names.
- **Ask** only where this file says **ask** (`AskUserQuestion`; when running as a bulk-maintenance subagent,
  stop there and return the question as "waiting for the user"). Decide everything else yourself and explain
  the decision in the pull request.
- Small pull requests, one per section below (§2–§5), Conventional Commits, never push to `main` directly.
  Always branch from a fresh `origin/main` (`git fetch origin` first).
- **Merging**: once every CI check is green, merge with `gh pr merge --merge`. Never merge red or undecided PRs.
- Only use versions published at least a day ago (`exclude-newer = "1 day"` in `pyproject.toml`, Dependabot
  `cooldown`).
- **Hardware**: a container or CI has no mouse. Never send writes to a real mouse unless the user is there and
  agreed (§7). The simulator (`PULSAR_MOUSE_SIMULATOR=1`) covers everything else.

## 1. Prepare

1. `git status` must be clean on `main`; `git pull --ff-only`. If not clean, **ask** (do not touch it).
2. `mkdir -p .maintenance`.
3. Record the current state in `<W>/before.md`: `uv --version`, `uv run python --version`, `.python-version`,
   `uv tree --outdated --depth 1`, the feature versions in `.devcontainer/devcontainer-lock.json`, every `uses:`
   line in `.github/workflows/*.yml`, the SDK commit and the XliteMouseControl files named in
   `THIRD_PARTY_NOTICES.md`.
4. Open pull requests: `gh pr list --state open`. Dependabot PRs are handled in the matching section (merge as
   is when CI is green; if your PR supersedes one, comment "included in #<yours>" and close it). Do not touch PRs
   opened by people.

## 2. Security first (`fix/security-<D>`)

1. Known vulnerabilities in the locked dependencies:
   ```bash
   uv export --frozen --no-hashes --no-emit-project --all-groups --format requirements-txt > .maintenance/req.txt
   uvx pip-audit -r .maintenance/req.txt
   ```
   If pip-audit stops with `PermissionError: <home>, writable by another user`, give it a private cache:
   `mkdir -p -m 700 .maintenance/xdg && XDG_CACHE_HOME=.maintenance/xdg XDG_DATA_HOME=.maintenance/xdg XDG_CONFIG_HOME=.maintenance/xdg uvx pip-audit -r .maintenance/req.txt`
   (and mention the home directory's permissions in the report).
2. GitHub's view: `gh api repos/{owner}/{repo}/dependabot/alerts --jq '.[] | select(.state=="open") | [.security_advisory.severity, .dependency.package.name, .security_advisory.summary] | @tsv'`
   (if the API refuses, note it in the report).
3. Upgrade every package with a fix (`uv lock --upgrade-package <name>`), raise the lower bound in
   `pyproject.toml` when the fixed version needs it, run §4's checks, and merge this PR before anything else.
   A vulnerability without a fix: write it down for the report with what it affects (runtime code shipped in the
   binaries, or only development tools).

## 3. Dev Container and CI (`ci/maintenance-<D>`)

1. **Dev Container features**: update `.devcontainer/devcontainer-lock.json` (use the Dependabot devcontainers PR
   if there is one, else `devcontainer upgrade --workspace-folder .`). A new feature major: read its release
   notes and update `devcontainer.json`. A newer Ubuntu LTS tag of `mcr.microsoft.com/devcontainers/base` is a
   candidate too.
2. **GitHub Actions** are pinned to commit SHAs with the version in a comment. For each `uses:`, find the latest
   release (`gh api repos/<owner>/<action>/releases/latest --jq .tag_name`), resolve its commit (follow an
   annotated tag: `gh api repos/<o>/<a>/git/refs/tags/<tag>`, then `git/tags/<sha>` if the object is a tag), and
   update the SHA and the comment. Read the release notes for renamed inputs. Run
   `uvx --from actionlint-py actionlint .github/workflows/*.yml`.
3. **Merging**: no CI builds the Dev Container, and a container cannot rebuild itself.
   - Lockfile-only changes, feature minor/patch updates and Actions updates: merge when CI is green (CI runs the
     whole build matrix, so the Actions themselves are exercised).
   - A base image or feature major goes in its own PR, merged only when `devcontainer build --workspace-folder
     <that branch's checkout>` passes on the host. If this session is inside the container, leave the PR open
     and list "rebuild the container to check, then merge" under follow-ups.

## 4. Python dependencies (`chore/deps-python-<D>`)

1. `uv lock --upgrade`, then `uv sync --frozen`. Raise the lower bounds in `pyproject.toml` to the versions you
   tested when a feature of the new version is used.
2. Majors deserve care:
   - **hidapi**: the native backend changes (Linux libusb vs hidraw, macOS IOKit). Check that `interface_number`
     and `get_feature_report` behave the same (`tests/adapters/hid`), and that both specs still bundle it
     (CI's exe and command line smoke tests on all three systems).
   - **Pillow**: drawing or the built-in font may change. Run `scripts/make_images.py` and
     `scripts/screenshots.py`; if PNGs change, look at them (before/after) and commit the new ones in this PR.
   - **PyInstaller**: read the changelog for macOS (onefile, console) and hidden-import changes.
   - **websocket-client**: the Stream Dock runtime (`adapters/streamdock/runtime`) and the e2e test.
3. **Python patch version**: `.python-version` pins it (3.14.11), so local builds and every CI leg use the same
   uv-managed interpreter. Move it to the newest 3.14.x uv offers (`uv python list 3.14`), then run the Linux
   build and `scripts/licenses.py` locally before merging (a new layout of the interpreter's files shows there).
4. **Python itself**: when a newer stable Python has been out for three months and hidapi, Pillow and
   PyInstaller support it, update `.python-version`, `requires-python`, ruff's `target-version`, the
   AGENTS.md/README mentions and the CI badge text in one PR. A new Python links new libraries in: compare
   `Doc/license.rst`, `Modules/_hacl` and `PCbuild/get_externals.bat` of the two versions, then update
   `packaging/licenses/`, `LINKED` in `scripts/licenses.py` (it does not notice a new standard module that links
   a library, as `_zstd` did in 3.14) and the file lists in `tests/data` (from the binaries CI built).
5. Checks (fix until they all pass; fixing broken code belongs in this PR):
   ```bash
   uv run ruff check . && uv run ruff format --check .
   uv run pytest --cov                       # fails under the threshold in pyproject.toml
   uv run python scripts/make_images.py && uv run python scripts/screenshots.py && git status --short
   uv run python cli.py --simulator status
   ```
   The Windows/macOS/Linux builds are checked by CI (`build.yml`); wait for all of them to be green.

## 5. Upstream sources (report, do not adopt blindly)

1. **AnyByte/XliteMouseControl** (the protocol source): list the commits since the last review touching
   `Sources/Models.swift`, `Dongle.swift`, `MouseState.swift`, `TrustGate.swift`
   (`gh api "repos/AnyByte/XliteMouseControl/commits?path=Sources/Models.swift&since=<date>"`). New models, new
   registers or changed encodings: describe them in the report. Adding a **read** may go in its own PR with
   simulator support and tests; a new **write** or a new writable model needs a tested report from real hardware
   (AGENTS.md), so only open an issue for it.
2. **MiraboxSpace/StreamDock-Plugin-SDK**: commits to `SDPythonSDK/` since the commit named in
   `THIRD_PARTY_NOTICES.md`. Fixes relevant to `adapters/streamdock/runtime` may be ported in a PR (update the
   commit in THIRD_PARTY_NOTICES.md); manifest format changes (new keys, `Software.MinimumVersion`) are noted.

## 6. Final checks

1. On `main` with everything merged: `git pull --ff-only && uv sync --frozen`, then §4's checks.
2. Independent review: give the merged diffs to a `general-purpose` subagent without your conclusions and fix
   what it finds that is real (in a new PR).
3. Run §2's `pip-audit` again; anything high/critical left goes in the report.

## 7. Hardware smoke test (ask)

Only if a user is at the machine with the mouse: **ask** "Run a read-only check with your Pulsar mouse
(`pulsar-mouse status` on the host)?". On Windows from WSL, use the Windows Python
(`uv.exe run --frozen python cli.py status`, see docs/development.md). Never run `set` without the user agreeing
to that exact change, and put the setting back afterwards.

## 8. Release (ask)

If the merged changes reach users (a security fix or an update of a dependency shipped in the binaries: hidapi,
Pillow, websocket-client, PyInstaller), **ask** "Publish v<next patch> with these updates?". If yes, follow
[the release skill](../release/SKILL.md) (`/release`) with the patch version already chosen: the version bump PR,
the tag, the release workflow, and the checks of the published files. Put its report line in §9.

## 9. Report

End with this (when called by bulk-maintenance, put its summary first):

```markdown
## maintenance <D>
- Security: fixed <packages / none>; left <package, severity, why / none>
- Merged PRs: #<n> <title> …
- Left open: #<n> <title> — <reason>
- Versions: Python <a> → <b> · uv · hidapi · Pillow · PyInstaller · websocket-client (majors only) · Actions
- Upstream: XliteMouseControl <new commits / none> · StreamDock SDK <new commits / none>
- Behaviour changes: <pictures, protocol, build output / none>
- Release: <v<x.y.z> published / not released (why)>
- Gates:
  | Check | Result |
  | --- | --- |
  | ruff · pytest --cov | PASS / FAIL |
  | images unchanged (or reviewed) | … |
  | CI build matrix (Windows, macOS, Linux) | … |
  | devcontainer build (base image / feature major only) | … / SKIP |
  | hardware smoke test | … / SKIP |
- Follow-ups for the user: <rebuild the container · hardware test · …>
```

## 10. Clean up

- Remove worktrees under `.maintenance/wt/` (`git worktree remove`), and delete merged local branches
  (`git branch -d`).
- Keep `.maintenance/` (the next run compares against `before.md` and the logs). It is git-ignored.
