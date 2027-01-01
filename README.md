# TailRemote - leomoon-studios builds

This fork restores one normal password-manager-friendly token input and points built-in updates at the patched releases in this fork. Tokens are submitted unchanged, and opening the login page does not automatically prompt the host for approval. Generated codes and rate limiting follow upstream; Windows and macOS also retain support for existing custom tokens.

## Why this patch exists

For unattended deployments, we want to configure a long, randomly generated token, store it in a password manager and enter it through the login form. Upstream v2.5.1's six-box form normalizes ordinary input to a six-character code; its long-token paste support accepts hexadecimal strings. Other custom tokens that the backend already accepts can be changed or truncated by the form.

This patch replaces those boxes with a single masked input that submits the configured token unchanged, preserving its length, case and special characters. It supports password-manager autofill and paste without requiring the token in a URL. The patch preserves exact matching for existing custom tokens on Windows and macOS; generated access codes and rate limiting remain unchanged.

Longer, randomly generated tokens can provide more resistance to guessing than short codes. Strength comes from length and randomness, not from hexadecimal encoding or special characters alone. The patch makes those existing custom tokens usable through the form; it does not make a predictable token strong.

## Branches

- main: automation, patch and tests only.
- upstream: exact mirror of LewisOrton/tailremote's default branch. The six-hour check advances this branch only by fast-forward; divergence stops the workflow.

Do not develop on upstream. Application source is never patched or committed on that branch.

## Automatic releases

The workflow runs every six hours (00:17, 06:17, 12:17 and 18:17 UTC) and manually. It checks the latest non-draft, non-prerelease upstream release. If that tag already has a published final release here with the full upstream asset set plus both patches and latest.json, builds are skipped. A draft does not count as complete.

Each disposable source checkout force-fetches and hard-resets to the clean mirror, verifies a fast-forward, then fetches and hard-resets to the selected release commit. CI then checks/applies patches/plain-token-input.patch and patches/fork-updater.patch, verifies the fork update endpoints, and runs the token-input regression tests and upstream build/tests.

Windows x64, Arch Linux x86_64, Debian amd64/arm64 and macOS arm64 builds must all succeed before publication. Release packages and their individual checksum files include the version in their filenames, plus SHA256SUMS.txt, plain-token-input.patch, fork-updater.patch and latest.json. This naming intentionally differs from upstream when upstream publishes unversioned assets. Checksums are generated from our patched builds; publication stops if the asset sets differ. Assets are uploaded to a draft, then published as a final release with both patches and exact source/automation commit references. Rebuilding a published release temporarily returns it to draft during asset replacement. Conflicts and test/build failures stop publication. Failure notifications use normal GitHub Actions notification settings.

The manual workflow has a force option for rebuilding the current release after changing the patch. Default is false. Configure the repository secret `MIRROR_TOKEN` with a fine-grained personal access token belonging to an account with access to this repository, limited to this repository and granted Contents and Workflows read and write permissions. The mirror update needs Workflows permission when upstream changes workflow files, which the built-in Actions token cannot provide. If the token has an expiration date, replace it before it expires. Publication uses the built-in Actions token; no upstream signing credential is needed.

## Installation and updates

Windows builds are unsigned. macOS builds use ad-hoc signing and are not Apple-notarized. This fork does not bypass platform signature verification: a signed installation can reject these fork packages if its signing identity differs.

The built-in updater on Windows, macOS and Linux reads:

```text
https://github.com/leomoon-studios/tailremote/releases/latest/download/latest.json
```

CI generates that manifest from the completed fork packages with their actual SHA-256 checksums and release-specific download URLs. It uses versioned package filenames for every platform. It includes Windows installer/portable, macOS arm64 zip/xz, Arch x86_64 and Debian amd64/arm64 packages. It is published with the release, so no separate update server is needed. Linux's trusted package URL and canonical fallback URLs also point to this fork; there is no automatic fallback to upstream packages. Existing checksum and platform signature checks are preserved. The unrelated Windows virtual-display driver retains its built-in pinned driver specification.

The six-hour automation still tracks upstream final releases. Installed applications see an update only after the patched packages and manifest are published here. Existing installations built before the updater patch need one manual or deployment-managed installation of the rebuilt fork package. The updater compares application versions, so it does not offer a same-version rebuild as a newer release. Ansible and AUTOM8r can continue installing explicit pinned versions independently.

To inspect pristine application source, use git show upstream:path/to/file or a separate worktree. Local main contains automation only; CI source resets never operate on this checkout.

Source and license: https://github.com/LewisOrton/tailremote (AGPL-3.0). Both patches use the same license.
