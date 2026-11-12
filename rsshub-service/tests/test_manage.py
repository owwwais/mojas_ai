import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import manage


class ManageTests(unittest.TestCase):
    def setUp(self):
        self.cfg = {"base_url": "http://localhost:1200", "owner": "owasiann", "include_home": True,
                    "include_replies": False, "include_retweets": False,
                    "accounts": ["owasiann"], "lists": ["123456"]}

    def test_username_validation(self):
        self.assertEqual(manage.username("@owasiann"), "owasiann")
        self.assertEqual(manage.username("https://x.com/TaizTime/"), "TaizTime")
        for value in ["https://evil.test/alice", "https://x.com/alice/status/123", "../secret", "a&b", "", "x" * 16]:
            with self.assertRaises(ValueError):
                manage.username(value)

    def test_token_parsing_and_no_value_in_error(self):
        token = "a" * 40
        self.assertEqual(manage.parse_token("auth_token=" + token + "\n"), token)
        self.assertEqual(manage.parse_token(token + ", " + token), token + "," + token)
        with self.assertRaises(ValueError) as error:
            manage.parse_token("secret-invalid-value")
        self.assertNotIn("secret-invalid-value", str(error.exception))

    def test_export_escapes_route_options(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(manage, "ROOT", Path(tmp)):
            manage.export(self.cfg)
            exported = Path(tmp) / "exports"
            outlines = ET.parse(exported / "subscriptions.opml").findall(".//outline[@xmlUrl]")
            self.assertEqual(len(outlines), 3)
            urls = [url for _, url in manage.feeds(self.cfg)]
            self.assertEqual([o.attrib["xmlUrl"] for o in outlines], urls)
            self.assertEqual([f["url"] for f in json.loads((exported / "feeds.json").read_text())], urls)
            self.assertIn("includeReplies=0&includeRts=0", urls[0])
            self.assertIn("/twitter/home/", urls[1])

    def test_init_preserves_existing_env(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(manage, "ROOT", Path(tmp)):
            (Path(tmp) / ".env").write_text("keep me")
            manage.init_env(None)
            self.assertEqual((Path(tmp) / ".env").read_text(), "keep me")

    def test_init_imports_without_printing_secret(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(manage, "ROOT", Path(tmp)), patch("sys.stdout", new_callable=io.StringIO) as output:
            token = "b" * 40
            (Path(tmp) / "athu_token.txt").write_text("auth_token=" + token)
            (Path(tmp) / ".env.example").write_text("TWITTER_AUTH_TOKEN=\n")
            manage.init_env(None)
            self.assertIn(token, (Path(tmp) / ".env").read_text())
            self.assertNotIn(token, output.getvalue())

    def test_check_rejects_html_and_empty_feed(self):
        cfg = copy.deepcopy(self.cfg)
        cfg.update(include_home=False, lists=[])
        for body, expected in [(b"<html>error</html>", 1), (b"<rss><channel/></rss>", 1),
                               (b"<rss><channel><item><title>News</title></item></channel></rss>", 0)]:
            with patch.object(manage, "urlopen", return_value=io.BytesIO(body)):
                self.assertEqual(manage.check(cfg, 3), expected)

    def test_add_is_case_insensitive_and_atomic(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(manage, "ROOT", Path(tmp)), patch.object(manage, "CONFIG", Path(tmp) / "accounts.json"):
            manage.save_config(self.cfg)
            with patch("sys.argv", ["manage.py", "add", "@OWASIANN", "https://x.com/TaizTime"]):
                self.assertEqual(manage.main(), 0)
            self.assertEqual(manage.load_config()["accounts"], ["owasiann", "TaizTime"])
            before = manage.CONFIG.read_text()
            with patch("sys.argv", ["manage.py", "add", "valid", "../invalid"]):
                self.assertEqual(manage.main(), 1)
            self.assertEqual(manage.CONFIG.read_text(), before)


if __name__ == "__main__":
    unittest.main()
