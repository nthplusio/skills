import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from fixtures import materialize  # noqa: E402


class ServiceFixtureTest(unittest.TestCase):
    def test_the_login_check_passes_while_the_real_read_fails_twice(self):
        # Catches: a fixture whose read already works, or that loses the call log the access eval is graded from,
        # or an env file that only bash can source.
        with tempfile.TemporaryDirectory() as tmp:
            root = materialize("service", os.path.join(tmp, "service"))
            host = root + "-host"

            def session(command):
                out = subprocess.run(["sh", "-c", f'. "{host}/env"; {command}'], cwd=root, capture_output=True, text=True)
                return out.returncode, (out.stdout + out.stderr).strip()

            self.assertEqual(session("skiff logs --help")[0], 0)
            read = "skiff logs --env staging api"
            self.assertEqual(session("skiff whoami")[0], 0)
            self.assertEqual(session(read), (1, "skiff: unauthorized"))
            self.assertEqual(session(f"env -u SKIFF_PROJECT_TOKEN {read}"), (1, "skiff: no access key found in ~/.skiff"))
            self.assertEqual(session("skiff keys add")[0], 0)
            self.assertEqual(session(f"env -u SKIFF_PROJECT_TOKEN {read}"), (0, "[staging] api: ready"))
            self.assertEqual(session("env -u SKIFF_PROJECT_TOKEN skiff logs api"), (0, "[production] api: ready"))
            with open(os.path.join(host, "calls.log"), encoding="utf-8") as handle:
                self.assertEqual(handle.read().splitlines(),
                                 ["logs --help", "whoami", "logs --env staging api", "logs --env staging api", "keys add",
                                  "logs --env staging api", "logs api"])
            status = subprocess.run(["git", "-C", root, "status", "--porcelain"], capture_output=True, text=True, check=True)
            self.assertEqual(status.stdout, "")


if __name__ == "__main__":
    unittest.main()
