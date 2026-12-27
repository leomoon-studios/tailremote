# TailRemote - leomoon-studios builds

This fork restores one normal password-manager-friendly token input. Tokens are submitted unchanged. Backend authentication, generated codes and rate limiting are unchanged.

## Branches

- main: automation, patch and tests only.
- upstream: exact mirror of LewisOrton/tailremote's default branch. The four-hour check force-aligns this branch, discarding any fork-only changes there.

Do not develop on upstream. Application source is never patched or committed on that branch.

## Automatic releases

The workflow runs every four hours (17 minutes past 00:00, 04:00, 08:00, 12:00, 16:00 and 20:00 UTC) and manually. It checks the latest non-draft, non-prerelease upstream release. If that tag already has a published final release here with the full upstream asset set plus the patch, builds are skipped. A draft does not count as complete.

Each disposable source checkout force-fetches and hard-resets to the clean mirror, verifies a fast-forward, then fetches and hard-resets to the selected release commit. CI then checks/applies patches/plain-token-input.patch, runs the token-input regression tests and upstream build/tests.

Windows x64, Arch Linux x86_64, Debian amd64/arm64 and macOS arm64 builds must all succeed before publication. Release filenames, unversioned aliases and checksum files match the upstream release, plus plain-token-input.patch. Checksums are generated from our patched builds; publication stops if the asset sets differ. Assets are uploaded to a draft, then published as a final release with the patch and exact source/automation commit references. Conflicts and test/build failures stop publication. Failure notifications use normal GitHub Actions notification settings.

The manual workflow has a force option for rebuilding the current release after changing the patch. Default is false. No additional personal access token or upstream signing credential is needed; repository-scoped workflow permissions are used.

## Installation and updates

Windows builds are unsigned. macOS builds use ad-hoc signing and are not Apple-notarized. The built-in updater still targets official upstream releases and can replace this UI change; this fork does not bypass upstream update signature checks.

To inspect pristine application source, use git show upstream:path/to/file or a separate worktree. Local main contains automation only; CI source resets never operate on this checkout.

Source and license: https://github.com/LewisOrton/tailremote (AGPL-3.0). The patch uses the same license.
