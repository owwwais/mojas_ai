"""Apply the narrowly scoped RSSHub integration to the adjacent YemenBrief bot."""
from pathlib import Path

BOT = Path(__file__).resolve().parent.parent / "bot.py"
source = BOT.read_text(encoding="utf-8-sig")
marker = "def trusted_rsshub_feed(url):"
if marker in source:
    print("RSSHub integration already present.")
    raise SystemExit(0)

old_import = "from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler"
old_request = """        if public_feed:
            public_feed_url(url)
            opener = build_opener(FeedRedirects()).open"""
new_request = """        if public_feed:
            if trusted_rsshub_feed(url):
                # A trusted local feed must never redirect to another internal service.
                opener = build_opener(ProxyHandler({}), NoRSSHubRedirects()).open
            else:
                public_feed_url(url)
                opener = build_opener(FeedRedirects()).open"""
helper = '''def trusted_rsshub_feed(url):
    """Allow only X feed routes at the operator-configured RSSHub origin."""
    base = os.getenv("RSSHUB_BASE_URL", "").strip().rstrip("/")
    if not base:
        return False
    origin = urlsplit(base)
    parts = urlsplit(url)
    if (origin.scheme not in ("http", "https") or not origin.hostname
            or origin.username or origin.password or origin.path or origin.query or origin.fragment):
        raise ValueError("RSSHUB_BASE_URL must be an HTTP(S) origin without a path or credentials")
    if (parts.scheme, parts.netloc) != (origin.scheme, origin.netloc):
        return False
    if parts.username or parts.password or parts.query or parts.fragment:
        return False
    return re.fullmatch(
        r"/twitter/(?:user/[A-Za-z0-9_]{1,15}|list/[0-9]+|home)"
        r"(?:/[A-Za-z0-9_=&]+)?", parts.path) is not None


class NoRSSHubRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("RSSHub feed redirects are not allowed")


'''
for expected in (old_import, old_request, "class FeedRedirects(HTTPRedirectHandler):"):
    if source.count(expected) != 1:
        raise SystemExit("Bot has changed; integration aborted without writing.")
source = source.replace(old_import, old_import + ", ProxyHandler")
source = source.replace("class FeedRedirects(HTTPRedirectHandler):", helper + "class FeedRedirects(HTTPRedirectHandler):")
source = source.replace(old_request, new_request)
compile(source, str(BOT), "exec")
BOT.write_text(source, encoding="utf-8")
print("Added private RSSHub origin support; other feeds still require public HTTPS.")
