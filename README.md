# TailRemote - leomoon-studios builds

This fork restores one normal password-manager-friendly token input. Tokens are submitted unchanged. Backend authentication, generated codes and rate limiting are unchanged.

## Why this patch exists

For unattended deployments, we want to configure a long, randomly generated token, store it in a password manager and enter it through the login form. Upstream v2.5.1's six-box form normalizes ordinary input to a six-character code; its long-token paste support accepts hexadecimal strings. Other custom tokens that the backend already accepts can be changed or truncated by the form.

This patch replaces those boxes with a single masked input that submits the configured token unchanged, preserving its length, case and special characters. It supports password-manager autofill and paste without requiring the token in a URL. The host still determines which tokens are valid; the patch does not create tokens or change backend authentication, generated access codes or rate limiting.

Longer, randomly generated tokens can provide more resistance to guessing than short codes. Strength comes from length and randomness, not from hexadecimal encoding or special characters alone. The patch makes those existing custom tokens usable through the form; it does not make a predictable token strong.

## Branches

- main: automation, patch and tests only.
- upstream: exact mirror of LewisOrton/tailremote's default branch. The six-hour check force-aligns this branch, discarding any fork-only changes there.

Do not develop on upstream. Application source is never patched or committed on that branch.

## Automatic releases

The workflow runs every six hours (00:17, 06:17, 12:17 and 18:17 UTC) and manually. It checks the latest non-draft, non-prerelease upstream release. If that tag already has a published final release here with the full upstream asset set plus the patch, builds are skipped. A draft does not count as complete.

Each disposable source checkout force-fetches and hard-resets to the clean mirror, verifies a fast-forward, then fetches and hard-resets to the selected release commit. CI then checks/applies patches/plain-token-input.patch, runs the token-input regression tests and upstream build/tests.

Windows x64, Arch Linux x86_64, Debian amd64/arm64 and macOS arm64 builds must all succeed before publication. Release filenames, unversioned aliases and checksum files match the upstream release, plus plain-token-input.patch. Checksums are generated from our patched builds; publication stops if the asset sets differ. Assets are uploaded to a draft, then published as a final release with the patch and exact source/automation commit references. Conflicts and test/build failures stop publication. Failure notifications use normal GitHub Actions notification settings.

The manual workflow has a force option for rebuilding the current release after changing the patch. Default is false. No additional personal access token or upstream signing credential is needed; repository-scoped workflow permissions are used.

## Installation and updates

Windows builds are unsigned. macOS builds use ad-hoc signing and are not Apple-notarized. The built-in updater still targets official upstream releases and can replace this UI change; this fork does not bypass upstream update signature checks.

To inspect pristine application source, use git show upstream:path/to/file or a separate worktree. Local main contains automation only; CI source resets never operate on this checkout.

Source and license: https://github.com/LewisOrton/tailremote (AGPL-3.0). The patch uses the same license.
