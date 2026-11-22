import json
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from datetime import datetime, timezone

import bot
import portal


class PortalTests(unittest.TestCase):
    def test_private_login_and_single_use(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)/"test.db"
            db = bot.database(path)
            token = portal.ticket(db)
            db.close()
            server = portal.serve(path, 0)
            base = "http://localhost:" + str(server.server_port)
            try:
                with self.assertRaises(HTTPError) as error:
                    urlopen(base+"/api/news")
                self.assertEqual(error.exception.code, 401)
                login = Request(base+"/api/login", data=token.encode())
                with urlopen(login) as response:
                    cookie = response.headers["Set-Cookie"].split(";")[0]
                with self.assertRaises(HTTPError):
                    urlopen(login)
                with urlopen(Request(base+"/api/news",headers={"Cookie":cookie})) as response:
                    self.assertEqual(json.load(response), [])
            finally:
                server.shutdown()
                server.server_close()

    def test_rss_images_and_text_only(self):
        for markup, image in [
            ('<enclosure type="image/jpeg" url="https://example.org/a.jpg"/>','https://example.org/a.jpg'),
            ('<description><![CDATA[<img src="/news.png">]]></description>','https://example.org/news.png'),
            ('<description>Text</description>',None),
        ]:
            xml = f'<rss><channel><item><title>A</title><link>https://example.org/story</link>{markup}</item></channel></rss>'
            item = bot.parse_feed(xml.encode(),datetime.now(timezone.utc))[0]
            self.assertEqual(item["image_url"],image)
