import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from epic_switcher import core, paths, riot

HEADER = """psl:
    authorization:
        riot-client: null
"""
TDID = """rso-authenticator:
    tdid:
        domain: "riotgames.com"
        name: "tdid"
        persistent: true
        value: "DEVICE-ID"
"""


def session(puuid: str, ssid: str) -> str:
    return HEADER + f"""riot-login:
    persist:
        region: "LA2"
        session:
            cookies:
                -   domain: "auth.riotgames.com"
                    hostOnly: true
                    httpOnly: true
                    name: "ssid"
                    path: "/"
                    persistent: true
                    secureOnly: true
                    value: "{ssid}"
                -   domain: "auth.riotgames.com"
                    name: "sub"
                    persistent: true
                    value: "{puuid}"
                -   name: "clid"
                    value: "ue1"
""" + TDID


EMPTY = HEADER + "riot-login:\n    persist: null\n" + TDID


class RiotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        mock.patch.dict(
            os.environ, {"EPIC_SWITCHER_RIOT_DIR": str(root / "rc"), "EPIC_SWITCHER_DATA_DIR": str(root / "data")}
        ).start()
        self.close = mock.patch.object(riot, "close_client").start()
        self.launch = mock.patch.object(riot, "launch_client").start()
        mock.patch.object(riot, "is_client_running", return_value=False).start()
        mock.patch.object(riot, "running_processes", return_value=[]).start()
        self.f = paths.riot_settings_file()
        self.f.parent.mkdir(parents=True)

    def tearDown(self):
        mock.patch.stopall()
        self.tmp.cleanup()

    def put(self, text):
        self.f.write_text(text, encoding="utf-8")

    def test_detects_session_and_hides_puuid(self):
        self.assertIsNone(riot.current_account())
        self.put(EMPTY)
        self.assertIsNone(riot.current_account())
        self.put(session("PUUID-A", "S1"))
        key = riot.current_account()["key"]
        self.assertNotIn("PUUID", key)
        self.put(session("PUUID-A", "S2-rotado"))
        self.assertEqual(riot.current_account()["key"], key)  # estable aunque rote la sesión
        self.put(session("PUUID-B", "S1"))
        self.assertNotEqual(riot.current_account()["key"], key)

    def test_save_requires_stay_signed_in(self):
        self.put(EMPTY)
        with self.assertRaises(core.NoActiveSession):
            riot.save_current()

    def test_save_and_update_without_duplicates(self):
        self.put(session("PUUID-A", "S1"))
        p = riot.save_current("Main")
        self.assertEqual(p.name, "Main")
        self.put(session("PUUID-A", "S2"))
        riot.save_current()
        self.assertEqual(len(riot.list_profiles()), 1)
        self.assertEqual(riot.list_profiles()[0].name, "Main")
        self.assertEqual(riot.active_profile_id(), p.id)
        saved = paths.riot_data_dir() / "profiles" / p.id / riot.SESSION_FILE
        self.assertIn("S2", saved.read_text(encoding="utf-8"))

    def test_switch_round_trip_keeps_rotated_session(self):
        self.put(session("PUUID-A", "A1"))
        a = riot.save_current("A")
        self.put(session("PUUID-B", "B1"))
        b = riot.save_current("B")
        self.put(session("PUUID-B", "B2-rotado"))

        riot.switch_to(a.id)
        self.assertIn('"A1"', self.f.read_text(encoding="utf-8"))
        self.assertEqual(riot.active_profile_id(), a.id)
        riot.switch_to(b.id)
        self.assertIn('"B2-rotado"', self.f.read_text(encoding="utf-8"))
        self.assertEqual(self.close.call_count, 2)
        self.assertEqual(self.launch.call_count, 2)

    def test_switch_to_active_does_not_touch_live_session(self):
        self.put(session("PUUID-A", "A1"))
        a = riot.save_current()
        self.put(session("PUUID-A", "A2-nuevo"))
        riot.switch_to(a.id)
        self.assertIn('"A2-nuevo"', self.f.read_text(encoding="utf-8"))
        self.close.assert_not_called()

    def test_prepare_add_account_clears_only_login(self):
        self.put(session("PUUID-A", "A1"))
        riot.prepare_add_account()
        text = self.f.read_text(encoding="utf-8")
        self.assertIsNone(riot.current_account())
        self.assertIn("DEVICE-ID", text)  # conserva el id de dispositivo
        self.assertIn("riot-client: null", text)
        self.assertNotIn("A1", text)
        self.assertEqual(len(riot.list_profiles()), 1)
        self.launch.assert_called_once()

    def test_backups_capped(self):
        self.put(session("PUUID-A", "A1"))
        for _ in range(8):
            riot.backup_session()
        self.assertEqual(len(list((paths.riot_data_dir() / "backups").iterdir())), riot.MAX_BACKUPS)

    def test_errors_and_rename_delete(self):
        with self.assertRaises(core.ProfileNotFound):
            riot.switch_to("nada")
        self.put(session("PUUID-A", "A1"))
        p = riot.save_current()
        riot.rename_profile(p.id, "Smurf")
        self.assertEqual(riot.get_profile(p.id).name, "Smurf")
        riot.delete_profile(p.id)
        self.assertEqual(riot.list_profiles(), [])

    def test_session_status(self):
        self.put(EMPTY)
        with mock.patch.object(riot, "_local_get", return_value=None):
            self.assertEqual(riot.session_status(), "closed")
        with mock.patch.object(riot, "_local_get", return_value={"type": "authenticated", "persistLogin": False}):
            self.assertEqual(riot.session_status(), "not_saved")
        with mock.patch.object(riot, "_local_get", return_value={"type": "error", "persistLogin": False}):
            self.assertEqual(riot.session_status(), "logged_out")
        self.put(session("PUUID-A", "A1"))
        self.assertEqual(riot.session_status(), "saved")

    def test_fetch_riot_id_formats(self):
        with mock.patch.object(riot, "_local_get", side_effect=[{"game_name": "Mario", "tag_line": "LAS"}]):
            self.assertEqual(riot.fetch_riot_id(), "Mario#LAS")
        with mock.patch.object(riot, "_local_get", side_effect=[None, None]):
            self.assertIsNone(riot.fetch_riot_id())

    def test_epic_and_riot_profiles_are_separate(self):
        self.put(session("PUUID-A", "A1"))
        riot.save_current()
        self.assertEqual(core.list_profiles(), [])


if __name__ == "__main__":
    unittest.main()
