import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

if importlib.util.find_spec("flask") is None:
    raise unittest.SkipTest("admin route tests need the .venv-admin Flask install")

ROOT = Path(__file__).resolve().parents[1]
STATE = tempfile.TemporaryDirectory()
os.environ["RP_SHARES_ROOT"] = STATE.name
os.environ["RP_REPO"] = str(ROOT)
os.environ["RP_DEPLOY"] = "0"
Path(STATE.name, "admin.json").write_text(json.dumps({
    "username": "test", "secret_key": "x" * 64,
    "password_hash": "scrypt$16384$8$1$00$00",
}) + "\n")
sys.path.insert(0, str(ROOT / "admin"))
import app  # noqa: E402

FIRST, SECOND = "20261103-110000", "20261103-120000"


class AuthedClient(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()
        with self.client.session_transaction() as session:
            session["auth"] = True
            session["csrf"] = "token"


class BulkVisibilityTest(AuthedClient):
    def post(self, mode="private", ids=(FIRST, SECOND)):
        # The album page's selection form: "album" is the move target, "from" the album.
        return self.client.post("/admin/photo/visibility-bulk", data={
            "csrf": "token", "ids": list(ids), "mode": mode,
            "from": "forum", "album": "other", "back": "album:forum"})

    def patched(self, published=None, pin_dropped=False):
        calls = []

        def set_visibility(pid, make_private, deploy_now=True):
            calls.append((pid, make_private, deploy_now))
            return {"changed": True, "to": "private" if make_private else "public"}

        patches = [
            mock.patch.object(app.library, "set_photo_visibility", side_effect=set_visibility),
            mock.patch.object(app, "deploy_with_retry", return_value=(True, "OK")),
            mock.patch.object(app, "published_covers", return_value=published or {}),
            mock.patch.object(app, "drop_cover_pin", return_value=pin_dropped),
            mock.patch.object(app, "refresh_cover", return_value=(True, "OK")),
        ]
        mocks = [patcher.start() for patcher in patches]
        for patcher in patches:
            self.addCleanup(patcher.stop)
        return calls, mocks[1], mocks[4]

    def test_moves_every_photo_then_deploys_once(self):
        calls, deploy, refresh = self.patched()
        response = self.post()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/admin/album/forum"))
        self.assertEqual(calls, [(FIRST, True, False), (SECOND, True, False)])
        deploy.assert_called_once()
        refresh.assert_not_called()

    def test_published_cover_going_private_regenerates_the_cover(self):
        _calls, deploy, refresh = self.patched(published={"forum": SECOND})
        self.post()
        refresh.assert_called_once_with("forum")
        deploy.assert_not_called()

    def test_dropped_pin_regenerates_the_cover(self):
        _calls, _deploy, refresh = self.patched(pin_dropped=True)
        self.post()
        refresh.assert_called_once_with("forum")

    def test_publishing_never_touches_the_cover(self):
        _calls, deploy, refresh = self.patched(published={"forum": SECOND})
        self.post(mode="public")
        refresh.assert_not_called()
        deploy.assert_called_once()

    def test_bad_id_is_rejected(self):
        self.patched()
        self.assertEqual(self.post(ids=("../etc",)).status_code, 400)


class SingleToggleCoverTest(AuthedClient):
    def test_unpinned_published_cover_is_regenerated(self):
        result = {"changed": True, "from": "public", "to": "private", "deploy": (True, "OK")}
        with mock.patch.object(app.library, "set_photo_visibility", return_value=result), \
             mock.patch.object(app, "drop_cover_pin", return_value=False), \
             mock.patch.object(app, "published_covers", return_value={"forum": SECOND}), \
             mock.patch.object(app, "refresh_cover", return_value=(True, "OK")) as refresh, \
             mock.patch.object(app, "album_summary", return_value=None):
            response = self.client.post(
                "/admin/photo/visibility",
                data={"csrf": "token", "id": SECOND, "mode": "private",
                      "album": "forum", "back": "album:forum"},
                headers={"X-Requested-With": "fetch"})
        self.assertTrue(response.get_json()["cover_changed"])
        refresh.assert_called_once_with("forum")


class AlbumCoverPolicyTest(unittest.TestCase):
    def entry(self, gate=0.0):
        return {"public": [{"id": FIRST, "score": {"composite": 1.0}},
                           {"id": SECOND, "score": {"composite": 4.5}}],
                "private": [], "count": 2, "is_private": False, "mixed": False,
                "gate": gate, "published": 2, "shares": []}

    def test_unpinned_cover_matches_the_build_not_the_weakest_photo(self):
        album = app._album("test", {**self.entry(), "public": [
            {"id": FIRST, "score": {"composite": 4.5}},
            {"id": SECOND, "score": {"composite": 1.0}}]}, {}, issues={}, pins={})
        self.assertEqual(album["cover_id"], FIRST)

    def test_pin_wins(self):
        album = app._album("test", self.entry(), {}, issues={}, pins={"test": SECOND})
        self.assertEqual(album["cover_id"], SECOND)

    def test_gate_skips_photos_below_it(self):
        album = app._album("test", self.entry(gate=2.0), {}, issues={}, pins={})
        self.assertEqual(album["cover_id"], SECOND)
        self.assertEqual(album["below_gate"], 0)

    def test_depth_issues_are_counted_per_album(self):
        album = app._album("test", self.entry(), {}, issues={FIRST: {"note": ""}}, pins={})
        self.assertEqual(album["depth_issues"], 1)


class RefreshCoverTest(unittest.TestCase):
    def test_failed_regeneration_removes_the_old_cover(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cover = root / "build" / "covers" / "forum.jpg"
            cover.parent.mkdir(parents=True)
            cover.write_bytes(b"old")
            summary = {"cover": {"id": SECOND, "tree": "public"}}
            with mock.patch.object(app, "REPO", root), \
                 mock.patch.object(app, "BUILD", root / "build"), \
                 mock.patch.object(app, "album_summary", return_value=summary), \
                 mock.patch.object(app.subprocess, "run", side_effect=FileNotFoundError("python")), \
                 mock.patch.object(app.library, "deploy", return_value=(True, "OK")) as deploy:
                ok, message = app.refresh_cover("forum")
            self.assertFalse(ok)
            self.assertFalse(cover.exists())
            deploy.assert_called_once()
            self.assertIn("Cover", message)


if __name__ == "__main__":
    unittest.main()
