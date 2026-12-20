import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from epic_switcher import core, paths


CRED = {}  # Administrador de credenciales simulado: {"c": dict}


def write_session(auth: Path, email: str, name: str, token: bytes, refresh: bytes | None = None) -> None:
    CRED["c"] = {"user": "credentials", "persist": 2, "blob": refresh or b"RT-" + token}
    auth.mkdir(parents=True, exist_ok=True)
    (auth / "auth.json").write_text(
        json.dumps({"prod": {"account_info": {"email": email, "display_name": name}}}), encoding="utf-8"
    )
    (auth / "access-token-prod.dpapi").write_bytes(token)


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.egl = root / "egl"
        self.data = root / "data"
        self.egl.mkdir()
        self.env = mock.patch.dict(
            os.environ, {"EPIC_SWITCHER_EGL_DIR": str(self.egl), "EPIC_SWITCHER_DATA_DIR": str(self.data)}
        )
        self.env.start()
        self.p_close = mock.patch.object(core, "close_launcher")
        self.p_launch = mock.patch.object(core, "launch_launcher")
        self.p_running = mock.patch.object(core, "is_launcher_running", return_value=False)
        self.close = self.p_close.start()
        self.launch = self.p_launch.start()
        self.p_running.start()
        CRED.clear()
        mock.patch.object(core, "_cred_read", side_effect=lambda: dict(CRED["c"]) if "c" in CRED else None).start()
        mock.patch.object(core, "_cred_write", side_effect=lambda c: CRED.__setitem__("c", dict(c))).start()
        mock.patch.object(core, "_cred_delete", side_effect=lambda: CRED.pop("c", None)).start()
        mock.patch.object(core, "_seal", side_effect=lambda c: json.dumps({**c, "blob": c["blob"].hex()}).encode()).start()
        mock.patch.object(
            core, "_unseal", side_effect=lambda d: (lambda x: {**x, "blob": bytes.fromhex(x["blob"])})(json.loads(d))
        ).start()

    def tearDown(self):
        mock.patch.stopall()
        self.tmp.cleanup()

    @property
    def auth(self) -> Path:
        return paths.auth_dir()

    def token(self) -> bytes:
        return (self.auth / "access-token-prod.dpapi").read_bytes()

    # 1
    def test_current_account(self):
        self.assertIsNone(core.current_account())
        write_session(self.auth, "a@x.com", "Ana", b"T")
        self.assertEqual(core.current_account(), {"email": "a@x.com", "display_name": "Ana"})
        (self.auth / "auth.json").write_text("{corrupto", encoding="utf-8")
        self.assertIsNone(core.current_account())
        (self.auth / "auth.json").write_text('{"prod": {}}', encoding="utf-8")
        self.assertIsNone(core.current_account())

    # 2
    def test_save_current_creates_and_updates(self):
        write_session(self.auth, "a@x.com", "Ana", b"T1")
        p = core.save_current()
        self.assertEqual(p.name, "Ana")
        saved = paths.profiles_dir() / p.id / "auth" / "access-token-prod.dpapi"
        self.assertEqual(saved.read_bytes(), b"T1")
        write_session(self.auth, "a@x.com", "Ana", b"T2")
        core.save_current("Principal")
        self.assertEqual(len(core.list_profiles()), 1)
        self.assertEqual(core.list_profiles()[0].name, "Principal")
        self.assertEqual(saved.read_bytes(), b"T2")
        self.assertEqual(core.active_profile_id(), p.id)

    # 3
    def test_switch_saves_rotated_token_and_restores_target(self):
        write_session(self.auth, "a@x.com", "Ana", b"A1")
        a = core.save_current()
        write_session(self.auth, "b@x.com", "Beto", b"B1")
        (self.auth / "auth.json").write_text(
            json.dumps({"prod": {"account_info": {"email": "b@x.com", "display_name": "Beto"}}}), encoding="utf-8"
        )
        (self.auth / "access-token-prod.dpapi").write_bytes(b"B1")
        b = core.save_current()

        (self.auth / "access-token-prod.dpapi").write_bytes(b"B2-rotado")
        CRED["c"]["blob"] = b"RT-B2-rotado"
        core.switch_to(a.id)

        self.assertEqual(self.token(), b"A1")
        self.assertEqual(CRED["c"]["blob"], b"RT-A1")
        core.switch_to(b.id)
        self.assertEqual(CRED["c"]["blob"], b"RT-B2-rotado")
        self.assertEqual(self.token(), b"B2-rotado")
        self.assertEqual(core.active_profile_id(), b.id)
        self.assertEqual((paths.profiles_dir() / b.id / "auth" / "access-token-prod.dpapi").read_bytes(), b"B2-rotado")
        self.assertEqual(self.close.call_count, 2)
        self.assertEqual(self.launch.call_count, 2)
        self.assertFalse((self.egl / "auth.tmp").exists() or (self.egl / "auth.old").exists())

    def test_switch_auto_saves_unsaved_active_account(self):
        write_session(self.auth, "a@x.com", "Ana", b"A1")
        a = core.save_current()
        self.auth.joinpath("auth.json").unlink()
        write_session(self.auth, "c@x.com", "Caro", b"C1")
        core.switch_to(a.id)
        emails = {p.email for p in core.list_profiles()}
        self.assertIn("c@x.com", emails)

    def test_switch_to_active_profile_keeps_live_token(self):
        write_session(self.auth, "a@x.com", "Ana", b"A1")
        a = core.save_current()
        (self.auth / "access-token-prod.dpapi").write_bytes(b"A2-nuevo")
        core.switch_to(a.id)
        self.assertEqual(self.token(), b"A2-nuevo")
        self.close.assert_not_called()

    # 4
    def test_backups_capped(self):
        write_session(self.auth, "a@x.com", "Ana", b"A1")
        for _ in range(8):
            core.backup_auth()
        self.assertEqual(len(list(paths.backups_dir().iterdir())), core.MAX_BACKUPS)

    # 5
    def test_prepare_add_account(self):
        write_session(self.auth, "a@x.com", "Ana", b"A1")
        core.prepare_add_account()
        self.assertFalse(self.auth.exists())
        self.assertNotIn("c", CRED)
        self.assertTrue(core.profile_is_complete(core.list_profiles()[0].id))
        self.assertEqual(len(core.list_profiles()), 1)
        self.launch.assert_called_once()

    # 6
    def test_errors(self):
        with self.assertRaises(core.NoActiveSession):
            core.save_current()
        with self.assertRaises(core.ProfileNotFound):
            core.switch_to("nada")
        with self.assertRaises(core.ProfileNotFound):
            core.delete_profile("nada")

    def test_save_requires_credential(self):
        write_session(self.auth, "a@x.com", "Ana", b"A1")
        CRED.clear()
        with self.assertRaises(core.NoActiveSession):
            core.save_current()

    def test_incomplete_legacy_profile_is_rejected_without_changes(self):
        write_session(self.auth, "a@x.com", "Ana", b"A1")
        a = core.save_current()
        (paths.profiles_dir() / a.id / core.CREDENTIAL_FILE).unlink()
        write_session(self.auth, "b@x.com", "Beto", b"B1")
        with self.assertRaises(core.SwitcherError):
            core.switch_to(a.id)
        self.assertEqual(self.token(), b"B1")
        self.assertEqual(CRED["c"]["blob"], b"RT-B1")
        self.close.assert_not_called()

    def test_backup_includes_credential(self):
        write_session(self.auth, "a@x.com", "Ana", b"A1")
        dst = core.backup_auth()
        self.assertTrue((dst / core.CREDENTIAL_FILE).is_file())

    def test_rename_and_delete(self):
        write_session(self.auth, "a@x.com", "Ana", b"A1")
        p = core.save_current()
        core.rename_profile(p.id, "Trabajo")
        self.assertEqual(core.get_profile(p.id).name, "Trabajo")
        core.delete_profile(p.id)
        self.assertEqual(core.list_profiles(), [])
        self.assertFalse((paths.profiles_dir() / p.id).exists())

    def test_profile_id_stable_and_distinct(self):
        self.assertEqual(core.profile_id_for("A@x.com", "Ana"), core.profile_id_for("a@x.com", "Ana"))
        self.assertNotEqual(core.profile_id_for("a@x.com", "Ana"), core.profile_id_for("b@x.com", "Ana"))


if __name__ == "__main__":
    unittest.main()
