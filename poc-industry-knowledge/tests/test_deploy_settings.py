import tempfile
import unittest
from pathlib import Path

from deploy_cloudflare import SETTING_NAMES, load_settings


class DeploySettingsTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.env_file = Path(self.directory.name) / ".env"

    def tearDown(self):
        self.directory.cleanup()

    def write(self, text):
        self.env_file.write_text(text, encoding="utf-8")

    def test_reads_values_from_env_file(self):
        self.write("# comment\n"
                   "CLOUDFLARE_ACCOUNT_ID=account-1\n"
                   "GATEWAY_WORKER_NAME='worker-1'\n"
                   'GATEWAY_HOST="worker-1.example.workers.dev"\n')
        settings = load_settings(self.env_file, environ={})
        self.assertEqual(settings, {
            "CLOUDFLARE_ACCOUNT_ID": "account-1",
            "GATEWAY_WORKER_NAME": "worker-1",
            "GATEWAY_HOST": "worker-1.example.workers.dev",
        })

    def test_environment_variables_override_the_file(self):
        self.write("CLOUDFLARE_ACCOUNT_ID=from-file\n"
                   "GATEWAY_WORKER_NAME=worker\nGATEWAY_HOST=host.example\n")
        settings = load_settings(self.env_file, environ={"CLOUDFLARE_ACCOUNT_ID": "from-env"})
        self.assertEqual(settings["CLOUDFLARE_ACCOUNT_ID"], "from-env")

    def test_missing_values_stop_the_deploy_and_name_the_gaps(self):
        self.write("CLOUDFLARE_ACCOUNT_ID=account-1\n")
        with self.assertRaises(SystemExit) as stopped:
            load_settings(self.env_file, environ={})
        message = str(stopped.exception)
        self.assertIn("GATEWAY_WORKER_NAME", message)
        self.assertIn("GATEWAY_HOST", message)
        self.assertNotIn("CLOUDFLARE_ACCOUNT_ID,", message)

    def test_no_env_file_and_no_environment_is_an_error(self):
        with self.assertRaises(SystemExit):
            load_settings(self.env_file, environ={})

    def test_only_known_names_are_returned(self):
        self.write("CLOUDFLARE_ACCOUNT_ID=a\nGATEWAY_WORKER_NAME=b\nGATEWAY_HOST=c\nEXTRA=d\n")
        self.assertEqual(tuple(load_settings(self.env_file, environ={})), SETTING_NAMES)


if __name__ == "__main__":
    unittest.main()
