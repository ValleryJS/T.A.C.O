"""Finding the game install and keeping the schema in step (no real game needed)."""
import json
import os
import tempfile
import unittest
from unittest import mock

from betty import gamefind


def fake_install(root, version="4.10.201.48085", channel="LIVE"):
    bin64 = os.path.join(root, channel, "Bin64")
    os.makedirs(bin64)
    open(os.path.join(bin64, "StarCitizen.exe"), "wb").close()
    with open(os.path.join(root, channel, "build_manifest.id"), "w", encoding="utf-8") as f:
        json.dump({"Data": {"Version": version}}, f)


class TestFind(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "Games", "StarCitizen")
        self.appdata = os.path.join(self.tmp.name, "appdata")
        os.makedirs(os.path.join(self.appdata, "rsilauncher", "logs"))

    def tearDown(self):
        self.tmp.cleanup()

    def write_log(self, text):
        with open(os.path.join(self.appdata, "rsilauncher", "logs", "log.log"), "w", encoding="utf-8") as f:
            f.write(text)

    @unittest.skipUnless(os.name == "nt", "Windows launcher log paths")
    def test_launcher_log_names_the_folder(self):
        fake_install(self.root)
        esc = self.root.replace("\\", "\\\\")
        self.write_log(f'[info] Loading {esc}\\\\LIVE\\\\loginData.json for LIVE\n"x": "{esc}\\\\LIVE"\n')
        no_drives = mock.patch.object(gamefind.string, "ascii_uppercase", "")    # don't scan real drives
        with mock.patch.dict(os.environ, {"APPDATA": self.appdata}), no_drives:
            self.assertEqual(gamefind._from_launcher_log(), [self.root])
            self.assertEqual(gamefind.find_exe("LIVE"),
                             os.path.join(self.root, "LIVE", "Bin64", "StarCitizen.exe"))
            self.assertIsNone(gamefind.find_exe("PTU"))

    def test_setting_wins(self):
        fake_install(self.root, "9.9.9.1")
        with mock.patch.dict(os.environ, {"APPDATA": self.appdata}):
            exe = gamefind.find_exe("LIVE", self.root)
        self.assertEqual(gamefind.game_version(exe), "9.9.9.1")

    def test_schema_already_there(self):
        fake_install(self.root, "1.2.3.4")
        schema_dir = os.path.join(self.tmp.name, "schema")
        os.makedirs(schema_dir)
        open(os.path.join(schema_dir, "sc_telemetry_LIVE_1.2.3.4.desc"), "wb").close()
        with mock.patch.dict(os.environ, {"APPDATA": self.appdata}):
            self.assertEqual(gamefind.ensure_schema(schema_dir, self.root)[0], "ok")

    def test_new_version_fails_softly_on_a_fake_exe(self):
        fake_install(self.root, "1.2.3.5")
        schema_dir = os.path.join(self.tmp.name, "schema")
        os.makedirs(schema_dir)
        with mock.patch.dict(os.environ, {"APPDATA": self.appdata}):
            status, _ = gamefind.ensure_schema(schema_dir, self.root)
        self.assertEqual(status, "failed")        # empty exe: no schema inside, but no crash

    def test_no_game(self):
        with mock.patch.dict(os.environ, {"APPDATA": self.appdata}), \
                mock.patch.object(gamefind, "candidate_roots", return_value=[]):
            self.assertEqual(gamefind.ensure_schema(self.tmp.name)[0], "no-game")


if __name__ == "__main__":
    unittest.main()
