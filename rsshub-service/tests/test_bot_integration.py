import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

BOT = Path(__file__).resolve().parents[2] / 'bot.py'
spec = importlib.util.spec_from_file_location('yemenbrief_integration', BOT)
bot = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = bot
spec.loader.exec_module(bot)


class IntegrationTests(unittest.TestCase):
    def test_only_explicit_origin_and_routes(self):
        with patch.dict('os.environ', {'RSSHUB_BASE_URL': 'http://rsshub:1200'}):
            for path in ['/twitter/user/TaizTime/includeReplies=0&includeRts=0', '/twitter/home', '/twitter/list/123']:
                self.assertTrue(bot.trusted_rsshub_feed('http://rsshub:1200' + path))
            for url in ['http://rsshub:1200/healthz', 'http://127.0.0.1:1200/twitter/home',
                        'http://rsshub:1200.evil.test/twitter/home', 'http://rsshub:1200/twitter/home?url=http://evil',
                        'http://rsshub:1200/twitter/user/../home', 'http://rsshub:1200/twitter/user/%2e%2e',
                        'http://user@rsshub:1200/twitter/home', 'http://rsshub:1200/twitter/home#fragment']:
                self.assertFalse(bot.trusted_rsshub_feed(url), url)

    def test_disabled_by_default(self):
        with patch.dict('os.environ', {'RSSHUB_BASE_URL': ''}):
            self.assertFalse(bot.trusted_rsshub_feed('http://rsshub:1200/twitter/home'))

    def test_redirects_are_blocked(self):
        with self.assertRaises(ValueError):
            bot.NoRSSHubRedirects().redirect_request(None, None, 302, '', {}, 'http://169.254.169.254/')

    def test_other_private_feeds_still_rejected(self):
        with self.assertRaises(ValueError):
            bot.public_feed_url('http://127.0.0.1/feed')

    def test_bad_origin_rejected(self):
        with patch.dict('os.environ', {'RSSHUB_BASE_URL': 'http://rsshub:1200/path'}):
            with self.assertRaises(ValueError):
                bot.trusted_rsshub_feed('http://rsshub:1200/twitter/home')


if __name__ == '__main__':
    unittest.main()
