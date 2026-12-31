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
            {'draft': False, 'prerelease': False, 'assets': [{'name': name} for name in {'app'} | releases.FORK_ASSETS]},
        ]
        with patch.dict('os.environ', {'GITHUB_REPOSITORY': 'example/fork', 'FORCE_BUILD': 'false'}), patch.object(releases, 'api', side_effect=responses) as api, patch.object(releases, 'output') as output:
            releases.check()
            output.assert_called_once_with(build='false', tag='v2.5.1')
            self.assertIn(unittest.mock.call('repos/example/fork/git/refs/heads/upstream', 'PATCH', {'sha': 'head', 'force': True}), api.call_args_list)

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

    def test_incomplete_published_assets_do_not_skip_rebuild(self):
        upstream = {"assets": [{"name": "windows.exe"}, {"name": "macos.dmg"}]}
        own = {"assets": [{"name": "windows.exe"}, {"name": "plain-token-input.patch"}]}
        self.assertFalse(releases.release_assets_complete(upstream, own))
        own["assets"] += [{"name": name} for name in {"macos.dmg"} | releases.FORK_ASSETS]
        self.assertTrue(releases.release_assets_complete(upstream, own))

    def test_assets_match_upstream_and_checksums_match_fork_builds(self):
        import tempfile
        import hashlib
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assets = root / "artifacts"
            assets.mkdir()
            names = ["tailremote-2.5.1-1-x86_64.pkg.tar.zst", "tailremote_2.5.1_amd64.deb", "tailremote_2.5.1_arm64.deb"]
            names += ["TailRemote-2.5.1-"+suffix for suffix in ("arm64.dmg", "arm64.zip", "arm64.tar.xz", "windows-x64-setup.exe", "windows-x64.zip")]
            for name in names:
                (assets / name).write_bytes(b"patched build")
            patch_files = [root / name for name in ("plain-token-input.patch", "fork-updater.patch")]
            for patch_file in patch_files:
                patch_file.write_text("patch")
            aliases = ["TailRemote-"+suffix for suffix in ("arm64.dmg", "arm64.zip", "arm64.tar.xz", "windows-x64-setup.exe", "windows-x64.zip")]
            aliases += ["tailremote-amd64.deb", "tailremote-arm64.deb", "tailremote-x86_64.pkg.tar.zst"]
            expected = names + aliases + [name+".sha256" for name in aliases] + ["SHA256SUMS.txt"]
            releases.prepare_assets(assets, "2.5.1", expected, patch_files)
            self.assertEqual({p.name for p in assets.iterdir()}, set(expected) | {p.name for p in patch_files})
            for name in aliases:
                self.assertEqual((assets/(name+".sha256")).read_text(), hashlib.sha256(b"patched build").hexdigest()+"  "+name+"\n")

    def test_upstream_261_assets_match_and_manifest_uses_available_packages(self):
        version = "2.6.1"
        arch = f"tailremote-{version}-1-x86_64.pkg.tar.zst"
        originals = releases.versioned_assets(version) | {arch}
        aliases = {"TailRemote-" + suffix for suffix in
                   ("arm64.dmg", "arm64.zip", "arm64.tar.xz", "windows-x64-setup.exe", "windows-x64.zip")}
        aliases |= {"tailremote-amd64.deb", "tailremote-arm64.deb", "tailremote-x86_64.pkg.tar.zst"}
        upstream_names = aliases | {name + ".sha256" for name in aliases} | {"SHA256SUMS.txt"}
        upstream_names |= {f"TailRemote-{version}-arm64.{suffix}" for suffix in ("dmg", "zip", "tar.xz")}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assets = root / "artifacts"
            assets.mkdir()
            for name in originals:
                (assets / name).write_bytes(name.encode())
            patch_files = [root / p.name for p in releases.PATCHES]
            for path in patch_files:
                path.write_text("patch")
            (assets / "unexpected").write_text("unexpected")
            with self.assertRaisesRegex(RuntimeError, "Build artifacts"):
                releases.prepare_assets(assets, version, upstream_names, patch_files)
            (assets / "unexpected").unlink()
            releases.prepare_assets(assets, version, upstream_names, patch_files)
            manifest = releases.write_update_manifest(assets, "v" + version, releases.FORK)
            self.assertEqual({p.name for p in assets.iterdir()}, upstream_names | releases.FORK_ASSETS)
            self.assertTrue(manifest["platforms"]["windows-x64"]["urls"][0].endswith("/TailRemote-windows-x64.zip"))
            self.assertTrue(manifest["platforms"]["linux-arch-x86_64"]["urls"][0].endswith("/tailremote-x86_64.pkg.tar.zst"))
            self.assertEqual(manifest["platforms"]["linux-arch-x86_64"]["sha256"],
                             hashlib.sha256((assets / "tailremote-x86_64.pkg.tar.zst").read_bytes()).hexdigest())
            upstream = {"tag_name": "v" + version, "assets": [{"name": n} for n in upstream_names]}
            own = {"assets": [{"name": p.name} for p in assets.iterdir()]}
            self.assertTrue(releases.release_assets_complete(upstream, own))
            own["assets"] = [a for a in own["assets"] if a["name"] != "tailremote-x86_64.pkg.tar.zst"]
            self.assertFalse(releases.release_assets_complete(upstream, own))

    def test_previous_login_only_release_requires_rebuild(self):
        upstream = {"assets": [{"name": "app"}]}
        own = {"assets": [{"name": "app"}, {"name": "plain-token-input.patch"}]}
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
