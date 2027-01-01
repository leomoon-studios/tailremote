import importlib.util
from pathlib import Path
import hashlib
import json
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("releases", Path(__file__).parents[1] / "ci/releases.py")
releases = importlib.util.module_from_spec(spec)
spec.loader.exec_module(releases)


class ReleaseTests(unittest.TestCase):
    def test_only_published_final_releases_count(self):
        for value in (None, {"draft": True}, {"prerelease": True}):
            self.assertFalse(releases.final_release(value))
        self.assertTrue(releases.final_release({"draft": False, "prerelease": False}))

    def test_find_release_falls_back_to_paginated_drafts(self):
        full_page = [{"tag_name": f"v0.0.{i}"} for i in range(100)]
        draft = {"id": 42, "tag_name": "v2.6.1", "draft": True}
        with patch.object(releases, "api", side_effect=[None, full_page, [draft]]) as api:
            self.assertEqual(releases.find_release("example/fork", "v2.6.1"), draft)
            self.assertEqual(api.call_args_list[-1].args[0], "repos/example/fork/releases?per_page=100&page=2")

    def test_commit_and_annotated_tags_resolve(self):
        self.assertEqual(releases.commit_of({"object": {"type": "commit", "sha": "abc"}}), "abc")
        with patch.object(releases, "api", return_value={"object": {"type": "commit", "sha": "abc"}}) as api:
            self.assertEqual(releases.commit_of({"object": {"type": "tag", "sha": "def"}}), "abc")
            api.assert_called_once_with("repos/LewisOrton/tailremote/git/tags/def")

    def test_published_release_skips_build_but_updates_mirror(self):
        responses = [
            {'tag_name': 'v2.5.1', 'draft': False, 'prerelease': False, 'assets': [{'name': 'app'}]},
            {'default_branch': 'main'},
            {'object': {'sha': 'head'}},
            {'object': {'sha': 'old'}},
            None,
            {'draft': False, 'prerelease': False, 'assets': [{'name': name} for name in (releases.versioned_assets('2.5.1') | {'tailremote-2.5.1-1-x86_64.pkg.tar.zst'} | {n + '.sha256' for n in releases.versioned_assets('2.5.1') | {'tailremote-2.5.1-1-x86_64.pkg.tar.zst'}} | {'SHA256SUMS.txt'} | releases.FORK_ASSETS)]},
        ]
        with patch.dict('os.environ', {'GITHUB_REPOSITORY': 'example/fork', 'FORCE_BUILD': 'false'}), patch.object(releases, 'api', side_effect=responses) as api, patch.object(releases, 'output') as output:
            releases.check()
            output.assert_called_once_with(build='false', tag='v2.5.1')
            self.assertIn(unittest.mock.call('repos/example/fork/git/refs/heads/upstream', 'PATCH', {'sha': 'head', 'force': False}), api.call_args_list)

    def test_draft_release_is_rebuilt(self):
        import base64
        responses = [
            {'tag_name': 'v2.5.1'}, {'default_branch': 'main'},
            {'object': {'sha': 'head'}}, {'object': {'sha': 'old'}}, None,
            {'draft': True}, {'object': {'type': 'commit', 'sha': 'release'}},
            {'object': {'type': 'commit', 'sha': 'release'}},
            {'content': base64.b64encode(b"env:\n  ESBUILD_VERSION: '0.28.2'\n").decode()},
        ]
        with patch.dict('os.environ', {'GITHUB_REPOSITORY': 'example/fork', 'FORCE_BUILD': 'false'}), patch.object(releases, 'api', side_effect=responses), patch.object(releases, 'output') as output:
            releases.check()
            output.assert_called_once_with(build='true', tag='v2.5.1', version='2.5.1', commit='release', esbuild='0.28.2')

    def test_versioned_261_release_and_checksums(self):
        version = "2.6.1"
        arch = f"tailremote-{version}-1-x86_64.pkg.tar.zst"
        packages = releases.versioned_assets(version) | {arch}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assets = root / "artifacts"
            assets.mkdir()
            for name in packages:
                (assets / name).write_bytes(name.encode())
            patches = [root / p.name for p in releases.PATCHES]
            for path in patches:
                path.write_text("patch")
            (assets / "unexpected").write_text("unexpected")
            with self.assertRaisesRegex(RuntimeError, "Build artifacts"):
                releases.prepare_assets(assets, version, [], patches)
            (assets / "unexpected").unlink()
            releases.prepare_assets(assets, version, [], patches)
            manifest = releases.write_update_manifest(assets, "v" + version, releases.FORK)
            expected = packages | {n + ".sha256" for n in packages} | {"SHA256SUMS.txt"} | releases.FORK_ASSETS
            self.assertEqual({p.name for p in assets.iterdir()}, expected)
            for name in packages:
                digest = hashlib.sha256(name.encode()).hexdigest()
                self.assertEqual((assets / (name + ".sha256")).read_text(), digest + "  " + name + "\n")
                self.assertIn(digest + "  " + name + "\n", (assets / "SHA256SUMS.txt").read_text())
            for item in manifest["platforms"].values():
                name = item["urls"][0].rsplit("/", 1)[-1]
                self.assertIn(name, packages)
                self.assertIn(version, name)
                self.assertEqual(item["sha256"], hashlib.sha256((assets / name).read_bytes()).hexdigest())
            upstream = {"tag_name": "v" + version}
            own = {"assets": [{"name": name} for name in expected]}
            self.assertTrue(releases.release_assets_complete(upstream, own))
            own["assets"] = [a for a in own["assets"] if a["name"] != arch]
            self.assertFalse(releases.release_assets_complete(upstream, own))
            own["assets"].append({"name": "tailremote-x86_64.pkg.tar.zst"})
            self.assertFalse(releases.release_assets_complete(upstream, own))

    def test_manifest_targets_versioned_fork_packages_with_actual_checksums(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = Path(directory)
            names = ["tailremote-2.5.1-1-x86_64.pkg.tar.zst", "tailremote_2.5.1_amd64.deb", "tailremote_2.5.1_arm64.deb"]
            names += ["TailRemote-2.5.1-" + suffix for suffix in
                      ("arm64.zip", "arm64.tar.xz", "windows-x64-setup.exe", "windows-x64.zip")]
            for name in names:
                (assets / name).write_bytes(name.encode())
            manifest = releases.write_update_manifest(assets, "v2.5.1", releases.FORK)
            self.assertEqual(json.loads((assets / "latest.json").read_text()), manifest)
            self.assertEqual(manifest["releaseUrl"], "https://github.com/leomoon-studios/tailremote/releases/tag/v2.5.1")
            self.assertEqual(set(manifest["platforms"]), {
                "windows-x64-setup", "windows-x64", "macos-arm64",
                "linux-arch-x86_64", "linux-deb-amd64", "linux-deb-arm64"})
            for entry in manifest["platforms"].values():
                self.assertEqual(entry["version"], "2.5.1")
                self.assertEqual(len(entry["urls"]), 1)
                url = entry["urls"][0]
                self.assertTrue(url.startswith("https://github.com/leomoon-studios/tailremote/releases/download/v2.5.1/"))
                name = url.rsplit("/", 1)[-1]
                self.assertEqual(entry["sha256"], hashlib.sha256((assets / name).read_bytes()).hexdigest())
            macos = manifest["platforms"]["macos-arm64"]
            self.assertTrue(macos["xzUrls"][0].endswith("TailRemote-2.5.1-arm64.tar.xz"))
            self.assertEqual(macos["xzSha256"], hashlib.sha256((assets / "TailRemote-2.5.1-arm64.tar.xz").read_bytes()).hexdigest())
            (assets / "TailRemote-2.5.1-windows-x64.zip").unlink()
            with self.assertRaisesRegex(RuntimeError, "Missing or empty"):
                releases.write_update_manifest(assets, "v2.5.1", releases.FORK)

    def test_manifest_rejects_publication_to_a_different_repository(self):
        with self.assertRaisesRegex(RuntimeError, "Updater builds must be published"):
            releases.write_update_manifest(Path("unused"), "v2.5.1", "example/fork")

    def test_rebuild_removes_obsolete_assets_while_release_is_draft(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            artifacts = root / "artifacts"
            artifacts.mkdir()
            (artifacts / "tailremote-2.6.1-1-x86_64.pkg.tar.zst").write_bytes(b"package")
            old_cwd = Path.cwd()
            try:
                import os
                os.chdir(root)
                current = {"assets": [
                    {"name": "tailremote-x86_64.pkg.tar.zst"},
                    {"name": "tailremote-2.6.1-1-x86_64.pkg.tar.zst"}]}
                responses = [{"assets": []}, current, current]
                env = {"GITHUB_REPOSITORY": releases.FORK, "RELEASE_TAG": "v2.6.1",
                       "UPSTREAM_COMMIT": "source", "AUTOMATION_COMMIT": "automation"}
                with patch.dict(os.environ, env), patch.object(releases, "api", side_effect=responses), \
                     patch.object(releases, "find_release", return_value={"draft": False, "id": 123}), \
                     patch.object(releases, "prepare_assets"), patch.object(releases, "write_update_manifest"), \
                     patch.object(releases.subprocess, "run") as run:
                    releases.publish()
                    calls = [call.args[0] for call in run.call_args_list]
                    self.assertIn(["gh", "release", "delete-asset", "v2.6.1",
                                   "tailremote-x86_64.pkg.tar.zst", "--yes"], calls)
                    self.assertEqual(calls[0][:4], ["gh", "release", "edit", "v2.6.1"])
                    self.assertIn("--draft=true", calls[0])
                    self.assertIn("--draft=false", calls[-1])
            finally:
                os.chdir(old_cwd)

    def test_new_draft_uses_creation_response_id(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "artifacts").mkdir()
            package = root / "artifacts" / "package.zip"
            package.write_bytes(b"package")
            old_cwd = Path.cwd()
            try:
                import os
                os.chdir(root)
                uploaded = {"assets": [{"name": "package.zip"}]}
                responses = [{"assets": []}, {"object": {"sha": "source"}},
                             {"id": 123}, {"assets": []}, uploaded]
                env = {"GITHUB_REPOSITORY": releases.FORK, "RELEASE_TAG": "v2.6.2",
                       "UPSTREAM_COMMIT": "source", "AUTOMATION_COMMIT": "automation"}
                with patch.dict(os.environ, env), patch.object(releases, "api", side_effect=responses) as api, \
                     patch.object(releases, "find_release", return_value=None) as find, \
                     patch.object(releases, "prepare_assets"), patch.object(releases, "write_update_manifest"), \
                     patch.object(releases.subprocess, "run"):
                    releases.publish()
                    find.assert_called_once_with(releases.FORK, "v2.6.2")
                    self.assertIn(unittest.mock.call(f"repos/{releases.FORK}/releases/123"), api.call_args_list)
                    self.assertEqual(api.call_args_list[2].args[1], "POST")
                    self.assertTrue(api.call_args_list[2].args[2]["draft"])
            finally:
                os.chdir(old_cwd)
