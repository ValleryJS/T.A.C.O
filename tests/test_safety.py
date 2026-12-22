"""Read-only localhost game telemetry; network access limited to designated public download modules."""
import glob
import os
import re
import unittest

import helpers

from betty import config, schema

APP = os.path.dirname(helpers.HERE)


class TestReadOnly(unittest.TestCase):
    def test_only_telemetry_stream_is_allowed(self):
        self.assertEqual(schema.ALLOWED_METHODS, ("TelemetryStream",))

    def test_no_code_calls_a_write_rpc(self):
        for path in glob.glob(os.path.join(APP, "betty", "*.py")):
            with open(path, encoding="utf-8") as f:
                code = f.read()
            # no gRPC call to anything except the stream, and no generated stubs
            self.assertIsNone(re.search(r"TriggerGameAction\s*\(", code), path)
            self.assertNotIn("ServiceStub", code, path)
            for m in re.findall(r"\.unary_(?:unary|stream)\(|\.stream_(?:unary|stream)\(", code):
                self.assertEqual(m, ".unary_stream(", path)

    def test_loaded_schema_points_at_the_stream(self):
        s = schema.load_schema(schema.find_schema_file(os.path.join(APP, "schema"), "auto"))
        self.assertTrue(s.method_path.endswith("/TelemetryStream"))


class TestLocalhostOnly(unittest.TestCase):
    def test_only_designated_public_download_modules_use_the_internet(self):
        for path in glob.glob(os.path.join(APP, "betty", "*.py")):
            with open(path, encoding="utf-8") as f:
                code = f.read()
            if os.path.basename(path) in ("update_ships.py", "updater.py", "intel_fetch.py", "intel_network.py"):
                continue
            for word in ("urllib", "requests", "http.client", "socket"):
                self.assertNotIn("import " + word, code, path)
                self.assertNotIn("from " + word, code, path)

    def test_settings_host_is_local(self):
        self.assertIn(config.load_settings()["connection"]["host"], config.LOCAL_HOSTS)

    def test_connection_refuses_other_hosts(self):
        from betty.connection import TelemetryConnection
        s = schema.load_schema(schema.find_schema_file(os.path.join(APP, "schema"), "auto"))
        with self.assertRaises(ValueError):
            TelemetryConnection(s, host="192.168.1.10")


class TestFieldMapMatchesSchema(unittest.TestCase):
    def test_every_mapped_field_exists(self):
        s = schema.load_schema(schema.find_schema_file(os.path.join(APP, "schema"), "auto"))
        for name, spec in config.load_field_map().items():
            self.assertTrue(s.has_path(spec["path"]), f"{name}: {spec['path']}")


if __name__ == "__main__":
    unittest.main()
