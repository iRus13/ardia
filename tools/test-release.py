"""Offline regression tests for the hosted macOS update jobs."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

PLAN = runpy.run_path(str(Path(__file__).with_name("plan-macos-build.py")))
CHECK = PLAN["CHECK"]


class ReleaseRules(unittest.TestCase):
    def test_reviewed_files(self):
        for build in (143, 157, 164, 169, 175):
            path = CHECK[f"NATIVE_{build}_PATCH"]
            self.assertFalse(path.is_symlink())
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), CHECK[f"NATIVE_{build}_PATCH_SHA"])
        self.assertNotIn(b"local-builder-v1", CHECK["NATIVE_175_PATCH"].read_bytes())

    def test_private_build(self):
        self.assertEqual(CHECK["APPCAST"], "https://github.com/ardia-browser/ardia/releases/latest/download/appcast.xml")
        calls = []
        apply = CHECK["apply_privacy"]
        apply(lambda *args: calls.append(args))
        self.assertEqual(calls[0], ("apply", "--index", "--3way", CHECK["PRIVACY_PATCH"]))
        self.assertEqual(len(calls), 4)
        with patch.dict(apply.__globals__, PRIVACY_SHA="0" * 64):
            with self.assertRaisesRegex(ValueError, "privacy patch"):
                apply(lambda *args: self.fail("Unverified patch reached git"))

    def test_upstream_cannot_change_during_build(self):
        with patch.dict(os.environ, ARDIA_EXPECTED_BUILD="175", ARDIA_EXPECTED_ARCHIVE="a" * 64):
            CHECK["check_plan"](175, "a" * 64)
            for release in [(176, "a" * 64), (175, "b" * 64)]:
                with self.assertRaises(ValueError):
                    CHECK["check_plan"](*release)

    def test_skip_only_retained_candidate_for_this_revision(self):
        args = (175, "a" * 64, 152, "b" * 40)
        name, skip = PLAN["plan"](*args, "push", True, False)
        self.assertIsNone(skip)
        run = {"head_sha": args[-1], "head_branch": "customization-updates"}
        artifact = dict(name=name, expired=False, workflow_run=run, size_in_bytes=100)
        with patch.object(subprocess, "check_output") as request:
            for changed, reuse in (({}, True), ({"expired": True}, False), ({"name": "old"}, False),
                                   ({"workflow_run": dict(run, head_branch="test")}, False),
                                   ({"workflow_run": dict(run, head_sha="c" * 40)}, False)):
                request.return_value = json.dumps({"artifacts": [{**artifact, **changed}]})
                _, skip = PLAN["plan"](*args, "schedule", False, False)
                self.assertEqual(skip is not None, reuse)
            request.reset_mock()
            self.assertIsNone(PLAN["plan"](*args, "schedule", False, True)[1])
            self.assertIsNone(PLAN["plan"](*args, "workflow_dispatch", True, False)[1])
            self.assertIsNotNone(PLAN["plan"](175, args[1], 175, args[3], "schedule", False, True)[1])
            request.assert_not_called()

    def test_missing_customization_blocks_snapshot(self):
        def missing(*args, **kwargs):
            raise subprocess.CalledProcessError(1, args)
        with self.assertRaisesRegex(ValueError, "Missing customization"):
            CHECK["check_customization"](missing)

    def test_missing_artwork_blocks_snapshot(self):
        with self.assertRaisesRegex(ValueError, "14 distinct"):
            CHECK["check_customization"](lambda *args, **kwargs: b"")


class MergeTest(unittest.TestCase):
    """A tiny upstream checkout exercises real Git without credentials or a network."""

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@localhost",
             "-c", "core.hooksPath=" + os.devnull, *args], cwd=self.repo,
            env=dict(PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull),
        )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "upstream.git"
        self.repo.mkdir()
        self.git("init", "-q")
        self.file = self.repo / "sidebar.rs"
        self.file.write_text("standard\n" + "".join(f"unchanged {i}\n" for i in range(15)))
        self.git("add", "sidebar.rs")
        self.git("commit", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD").decode().strip()
        self.file.write_text(self.file.read_text().replace("standard", "custom"))
        self.recipe = self.root / "fixture.patch"
        self.recipe.write_bytes(self.git("diff", "--full-index"))
        self.git("restore", "sidebar.rs")
        self.settings = dict(REPO=(self.root / "upstream").as_uri(), PIN_ICON_RENDERER="sidebar.rs",
                             NATIVE_175_BASE=self.base, NATIVE_175_PATCH=self.recipe,
                             NATIVE_175_PATCH_SHA=hashlib.sha256(self.recipe.read_bytes()).hexdigest(),
                             check_customization=lambda git: None)

    def apply(self, build):
        work = self.root / "work"
        work.mkdir()
        commit = self.git("rev-parse", "HEAD").decode().strip()
        with patch.dict(CHECK["apply_patch"].__globals__, self.settings):
            return CHECK["apply_patch"](work, commit, "0.2.53-nightly.9", build)

    def test_exact_patch(self):
        diff, *_, method = self.apply(175)
        self.assertEqual(method, "exact")
        self.assertIn(b"+custom", diff)
        self.assertIn(b"AppIcon-noir-flat-dark.imageset/icon.png", diff)

    def test_upstream_rename_preserves_new_work(self):
        moved = self.file.rename(self.repo / "moved.rs")
        moved.write_text(moved.read_text() + "upstream addition\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "move sidebar")
        *_, method = self.apply(176)
        self.assertEqual(method, "rename-aware-three-way")
        self.assertEqual((self.root / "work/source/moved.rs").read_text(),
                         moved.read_text().replace("standard", "custom"))

    def test_competing_edit_blocks_snapshot(self):
        self.file.write_text(self.file.read_text().replace("standard", "other"))
        self.git("commit", "-qam", "conflict")
        with self.assertRaisesRegex(ValueError, "need a port"):
            self.apply(176)

    def test_changed_base_stops_reviewed_build(self):
        self.settings["NATIVE_175_BASE"] = "e" * 40
        with self.assertRaisesRegex(ValueError, "source revision"):
            self.apply(175)

    def test_tampered_patch_stops_before_application(self):
        self.recipe.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "unexpected SHA-256"):
            self.apply(175)


class InstallerRelease(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.publish = runpy.run_path(str(Path(__file__).with_name("publish-macos-candidate.py")))["publish"]
        self.env = self.publish.__globals__
        (self.root / "appcast.xml").write_bytes(b"feed")
        (self.root / "Ardia-1-custom.zip").write_bytes(b"zip")
        (self.root / "installer.sig").write_text("image-signature")
        self.image = self.root / "Ardia-Custom.dmg"
        self.image.write_bytes(b"image")
        self.env["PACKAGER"].update(
            read_channel=lambda _: ("1", 2, "https://example.org/Ardia-1-custom.zip", 3, "zip-signature"),
            verify_custom=lambda path, signature: self.assertEqual(
                signature, "image-signature" if path.suffix == ".dmg" else "zip-signature"))

    def test_missing_image_blocks_publish(self):
        self.image.unlink()
        with self.assertRaisesRegex(ValueError, "disk image"):
            self.publish(self.root, "test", "commit")

    def test_same_build_rechecks_both_downloads(self):
        def current(path, token):
            path.write_bytes(b"feed")
            return "sha", 2

        checked = []
        self.env.update(read_live_feed=current, verify_public_archive=lambda tag, file, *args: checked.append(file.name))
        self.publish(self.root, "test", "commit")
        self.assertEqual(checked, ["Ardia-1-custom.zip", "Ardia-Custom.dmg"])

    def test_changed_installer_stops_before_feed_write(self):
        release = dict(tag_name="custom-v1", id=1, prerelease=False, draft=False, assets=[])
        self.env.update(read_live_feed=lambda *args: ("sha", 1), require_current_revision=lambda *args: None)

        def request(method, *args):
            self.assertEqual(method, "GET")
            return release

        self.env["request"] = request
        for name in ("Ardia-1-custom.zip", self.image.name):
            path = self.root / name
            release["assets"].append(dict(name=name, state="uploaded", size=path.stat().st_size,
                                          browser_download_url="https://example.org/" + name,
                                          digest="sha256:" + self.env["archive_digest"](path)))
        self.env["PACKAGER"]["CHECK"]["download"] = lambda url, path, size: path.write_bytes(
            b"wrong" if path.suffix == ".dmg" else b"zip")
        with self.assertRaisesRegex(ValueError, "public download differs"):
            self.publish(self.root, "test", "commit")


if __name__ == "__main__":
    unittest.main()
