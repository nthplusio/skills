"""An already running recorder must notice a replaced installation."""

import os
from pathlib import Path
import runpy
import shutil
import tempfile
import unittest


class Installation(unittest.TestCase):
    def test_binding_tracks_bytes_and_names_independently_of_the_caller(self):
        with tempfile.TemporaryDirectory() as folder:
            scripts = Path(folder) / "scripts"
            scripts.mkdir()
            binding = scripts / "binding.py"
            shutil.copyfile(Path(__file__).resolve().parents[1] / "scripts/binding.py", binding)
            fingerprint = runpy.run_path(str(binding))["fingerprint"]
            script = scripts / "run.py"
            script.write_text("SCHEMA_VERSION = 1\n")
            original = fingerprint(folder)
            original["schemas"]["run"] = 99
            self.assertEqual(fingerprint(folder)["schemas"]["run"], 1)

            stamp = script.stat()
            script.write_text("SCHEMA_VERSION = 2\n")
            os.utime(script, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            replaced = fingerprint(folder)
            self.assertEqual(replaced["schemas"]["run"], 2)
            self.assertNotEqual(replaced["scripts"], original["scripts"])
            script.rename(scripts / "other.py")
            self.assertNotEqual(fingerprint(folder)["scripts"], replaced["scripts"])
