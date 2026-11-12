"""Manage a private RSSHub service using Python 3.10+ (no pip dependencies)."""
import argparse
import getpass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "accounts.json"


def username(value):
    value = value.strip()
    if "://" in value:
        parsed = urlsplit(value)
        if parsed.scheme not in ("http", "https") or parsed.netloc.lower() not in ("x.com", "www.x.com", "twitter.com", "www.twitter.com"):
            raise ValueError("Use an x.com profile URL or a username.")
        value = parsed.path.strip("/")
    value = value.removeprefix("@")
    if not re.fullmatch(r"[A-Za-z0-9_]{1,15}", value):
        raise ValueError("Invalid username: use 1-15 letters, digits or underscores.")
    return value


def base_url(value):
    p = urlsplit(value)
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password or p.query or p.fragment:
        raise ValueError("Base URL must be an HTTP(S) URL without credentials, query or fragment.")
    return value.rstrip("/")


def load_config():
    cfg = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    base_url(cfg["base_url"])
    for account in cfg["accounts"]:
        username(account)
    for list_id in cfg["lists"]:
        if not re.fullmatch(r"[0-9]+", list_id):
            raise ValueError("List IDs must be numeric strings.")
    for flag in ("include_home", "include_replies", "include_retweets"):
        if type(cfg[flag]) is not bool:
            raise ValueError(f"{flag} must be true or false.")
    return cfg


def save_config(cfg):
    temp = CONFIG.with_suffix(".tmp")
    temp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(CONFIG)


def feeds(cfg):
    base = base_url(cfg["base_url"])
    options = f"includeRts={int(cfg['include_retweets'])}&readable=1&showAuthorInTitle=1"
    user_options = f"includeReplies={int(cfg['include_replies'])}&{options}"
    result = [(f"@{a}", f"{base}/twitter/user/{username(a)}/{user_options}") for a in cfg["accounts"]]
    if cfg["include_home"]:
        result.append(("Following timeline (token account)", f"{base}/twitter/home/{options}"))
    result.extend((f"X List {i}", f"{base}/twitter/list/{i}/{options}") for i in cfg["lists"])
    return result


def export(cfg):
    output = ROOT / "exports"
    output.mkdir(exist_ok=True)
    entries = feeds(cfg)
    (output / "feeds.txt").write_text("\n".join(url for _, url in entries) + "\n", encoding="utf-8")
    (output / "feeds.json").write_text(json.dumps([{"name": name, "url": url} for name, url in entries], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    bot_cfg = {**cfg, "base_url": "http://rsshub:1200", "include_home": False,
               "accounts": [a for a in cfg["accounts"] if a.lower() != cfg.get("owner", "").lower()]}
    (output / "bot-feeds.json").write_text(json.dumps(
        [{"name": name, "url": url} for name, url in feeds(bot_cfg)],
        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    opml = ET.Element("opml", version="2.0")
    ET.SubElement(ET.SubElement(opml, "head"), "title").text = "YEMNEWS X feeds"
    group = ET.SubElement(ET.SubElement(opml, "body"), "outline", text="X / Twitter")
    for name, url in entries:
        ET.SubElement(group, "outline", text=name, title=name, type="rss", xmlUrl=url)
    ET.indent(opml)
    ET.ElementTree(opml).write(output / "subscriptions.opml", encoding="utf-8", xml_declaration=True)
    print(f"Exported {len(entries)} feeds to exports/ (TXT, JSON, OPML).")


def parse_token(raw):
    raw = raw.strip()
    raw = re.sub(r"^(?:auth_token|TWITTER_AUTH_TOKEN)\s*=\s*", "", raw)
    raw = raw.strip("\"'")
    tokens = [t.strip() for t in raw.split(",")]
    if not tokens or any(not re.fullmatch(r"[0-9a-fA-F]{40}", t) for t in tokens):
        raise ValueError("Invalid token format. Expected auth_token cookie: 40 hex characters per token. Value not displayed.")
    return ",".join(tokens)


def init_env(token_file):
    env = ROOT / ".env"
    if env.exists():
        print(".env already exists; preserved. Edit it locally to rotate the token.")
        return
    source = Path(token_file) if token_file else ROOT / "athu_token.txt"
    raw = source.read_text(encoding="utf-8-sig") if source.exists() else getpass.getpass("X auth_token (hidden): ")
    token = parse_token(raw)
    template = (ROOT / ".env.example").read_text(encoding="utf-8")
    text = template.replace("TWITTER_AUTH_TOKEN=\n", f"TWITTER_AUTH_TOKEN={token}\n")
    # Create exclusively, with restrictive permissions on Unix.
    fd = os.open(env, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
        stream.write(text)
    print("Created .env; token was not displayed. Authentication still needs a live feed check.")


def compose(*args):
    if not shutil.which("docker"):
        raise ValueError("Docker is not installed or not on PATH. Install Docker Desktop (Windows) or Docker Engine + Compose plugin (Linux).")
    return subprocess.call(["docker", "compose", *args], cwd=ROOT)


def check(cfg, delay):
    failures = 0
    entries = feeds(cfg)
    if not entries:
        raise ValueError("No feeds configured.")
    for index, (name, url) in enumerate(entries):
        if index:
            time.sleep(delay)
        try:
            with urlopen(url, timeout=90) as response:
                data = response.read(10 * 1024 * 1024 + 1)
            if len(data) > 10 * 1024 * 1024:
                raise ValueError("Response exceeds 10 MiB.")
            root = ET.fromstring(data)
            if root.tag == "rss" and root.find("channel") is not None:
                items = root.findall("./channel/item")
            elif root.tag == "{http://www.w3.org/2005/Atom}feed":
                items = root.findall("{http://www.w3.org/2005/Atom}entry")
            else:
                raise ValueError("Response is not RSS or Atom (possibly HTML error page).")
            if not items:
                failures += 1
                print(f"WARN {name}: valid feed, but empty; check account activity and filters.")
            else:
                newest = items[0].findtext("pubDate") or items[0].findtext("{http://www.w3.org/2005/Atom}updated") or "unknown"
                print(f"OK {name}: {len(items)} items; first item date: {newest}")
        except HTTPError as exc:
            failures += 1
            print(f"FAIL {name}: HTTP {exc.code}; check token, X limits and service logs locally.")
        except (URLError, TimeoutError, OSError, ET.ParseError, ValueError):
            failures += 1
            print(f"FAIL {name}: unavailable or invalid XML; ensure service is running and URL is correct.")
    return 1 if failures else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init").add_argument("--token-file")
    sub.add_parser("add").add_argument("accounts", nargs="+")
    sub.add_parser("remove").add_argument("accounts", nargs="+")
    sub.add_parser("add-list").add_argument("list_id")
    sub.add_parser("set-base-url").add_argument("url")
    for cmd in ("export", "list", "start", "stop", "status"):
        sub.add_parser(cmd)
    sub.add_parser("check").add_argument("--delay", type=float, default=5)
    args = parser.parse_args()
    try:
        if args.command == "init":
            init_env(args.token_file)
            return 0
        if args.command in ("start", "stop", "status"):
            command = {"start": ["up", "-d", "--wait", "--wait-timeout", "180"], "stop": ["stop"], "status": ["ps"]}[args.command]
            return compose(*command)
        cfg = load_config()
        if args.command in ("add", "remove"):
            accounts = [username(a) for a in args.accounts]
            if args.command == "add":
                known = {a.lower() for a in cfg["accounts"]}
                for account in accounts:
                    if account.lower() not in known:
                        cfg["accounts"].append(account)
                        known.add(account.lower())
            else:
                remove = {a.lower() for a in accounts}
                cfg["accounts"] = [a for a in cfg["accounts"] if a.lower() not in remove]
            save_config(cfg)
            export(cfg)
        elif args.command == "add-list":
            list_id = args.list_id.strip()
            if not re.fullmatch(r"[0-9]+", list_id):
                raise ValueError("Supply the numeric list ID from x.com/i/lists/ID.")
            if list_id not in cfg["lists"]:
                cfg["lists"].append(list_id)
            save_config(cfg)
            export(cfg)
        elif args.command == "set-base-url":
            cfg["base_url"] = base_url(args.url)
            save_config(cfg)
            export(cfg)
        elif args.command == "export":
            export(cfg)
        elif args.command == "list":
            for name, url in feeds(cfg):
                print(f"{name}\n  {url}")
        elif args.command == "check":
            if not 3 <= args.delay <= 60:
                raise ValueError("Delay must be between 3 and 60 seconds.")
            return check(cfg, args.delay)
        return 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        # Never echo file contents, token values or upstream response bodies.
        if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError):
            print(f"Error: {exc}", file=sys.stderr)
        else:
            print("Error reading/writing configuration; check file format and permissions.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
