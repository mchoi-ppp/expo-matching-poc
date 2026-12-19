import tempfile
import unittest
from pathlib import Path

from deploy_cloudflare import SETTING_NAMES, load_settings


COMPLETE = ("CLOUDFLARE_ACCOUNT_ID=account-1\n"
            "GATEWAY_WORKER_NAME=worker-1\n"
            "GATEWAY_HOST=worker-1.example.workers.dev\n"
            "ACCESS_TEAM_DOMAIN=team.example.cloudflareaccess.com\n"
            "ACCESS_AUD=aud-tag-1\n")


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
                   'GATEWAY_HOST="worker-1.example.workers.dev"\n'
                   "ACCESS_TEAM_DOMAIN=team.example.cloudflareaccess.com\n"
                   "ACCESS_AUD=aud-tag-1\n")
        settings = load_settings(self.env_file, environ={})
        self.assertEqual(settings, {
            "CLOUDFLARE_ACCOUNT_ID": "account-1",
            "GATEWAY_WORKER_NAME": "worker-1",
            "GATEWAY_HOST": "worker-1.example.workers.dev",
            "ACCESS_TEAM_DOMAIN": "team.example.cloudflareaccess.com",
            "ACCESS_AUD": "aud-tag-1",
        })

    def test_environment_variables_override_the_file(self):
        self.write(COMPLETE.replace("account-1", "from-file"))
        settings = load_settings(self.env_file, environ={"CLOUDFLARE_ACCOUNT_ID": "from-env"})
        self.assertEqual(settings["CLOUDFLARE_ACCOUNT_ID"], "from-env")

    def test_missing_values_stop_the_deploy_and_name_the_gaps(self):
        self.write("CLOUDFLARE_ACCOUNT_ID=account-1\n")
        with self.assertRaises(SystemExit) as stopped:
            load_settings(self.env_file, environ={})
        message = str(stopped.exception)
        for name in ("GATEWAY_WORKER_NAME", "GATEWAY_HOST", "ACCESS_TEAM_DOMAIN", "ACCESS_AUD"):
            self.assertIn(name, message)
        self.assertNotIn("CLOUDFLARE_ACCOUNT_ID", message)

    def test_access_verification_values_are_required(self):
        self.write(COMPLETE.replace("ACCESS_AUD=aud-tag-1\n", "ACCESS_AUD=\n"))
        with self.assertRaises(SystemExit) as stopped:
            load_settings(self.env_file, environ={})
        self.assertIn("ACCESS_AUD", str(stopped.exception))

    def test_no_env_file_and_no_environment_is_an_error(self):
        with self.assertRaises(SystemExit):
            load_settings(self.env_file, environ={})

    def test_only_known_names_are_returned(self):
        self.write(COMPLETE + "EXTRA=d\n")
        self.assertEqual(tuple(load_settings(self.env_file, environ={})), SETTING_NAMES)


if __name__ == "__main__":
    unittest.main()
