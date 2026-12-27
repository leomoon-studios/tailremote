import importlib.util
from pathlib import Path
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
            {'tag_name': 'v2.5.1', 'draft': False, 'prerelease': False},
            {'default_branch': 'main'},
            {'object': {'sha': 'head'}},
            {'object': {'sha': 'old'}},
            None,
            {'draft': False, 'prerelease': False},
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
