"""Run inside the stopped bot's container; import configured feeds without sending messages."""
from datetime import datetime
import json
from pathlib import Path
import time

import bot


def main():
    config = bot.Config.read()
    sources = json.loads(Path('/app/rsshub-feeds.json').read_text(encoding='utf-8'))
    if not hasattr(bot, 'trusted_rsshub_feed'):
        raise SystemExit('Apply integrate_bot.py and rebuild the bot first.')
    if not sources or any(not bot.trusted_rsshub_feed(s['url']) for s in sources):
        raise SystemExit('Import contains untrusted URLs or no sources.')
    service = bot.Services(config)
    db = bot.database(config.database)
    failures = 0
    try:
        for index, source in enumerate(sources):
            if index:
                time.sleep(5)
            try:
                message = bot.add_source(db, service, datetime.now(bot.UTC), config, source['url'])
                present = db.execute('SELECT 1 FROM feeds WHERE url=?', (source['url'],)).fetchone()
                if not present:
                    failures += 1
                    print(f"FAILED {source['name']}: source limit or import failure", flush=True)
                else:
                    print(f"OK {source['name']}", flush=True)
            except (ValueError, RuntimeError):
                failures += 1
                print(f"FAILED {source['name']}: check RSSHub authentication and availability", flush=True)
    finally:
        db.close()
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
