import json
import tempfile
import threading
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta
from pathlib import Path
from bot import (Config, UTC, analyze_pending, chunks, database, deliver, eligible_alert,
                 get_meta, ingest, latest_slot, make_digest, parse_feed, validate_analysis,
                 is_news_request, receive_requests, process_requests, finish_requests, public_feed_url)


def analysis(**overrides):
    return dict(relevant=True, category="good", summary="أعلن الجيش استعادة منطقة بحسب المصدر.", urgent=True,
                event_type="territory", certainty="claimed", reason="تغير السيطرة", event_key="استعادة منطقة", **overrides)


class FakeServices:
    def __init__(self):
        self.items = []
        self.sent = []
        self.fail_send = False
        self.fail_ai = False
        self.fail_feed = False
        self.updates = []
        self.feed_calls = 0
        self.edits = []
        self.extra = []

    def feed(self, now):
        self.feed_calls += 1
        if self.fail_feed:
            raise RuntimeError("offline")
        return self.items

    def telegram(self, method, payload=None):
        if method == "editMessageText":
            self.edits.append(payload["text"])
            return {}
        return self.updates

    def read_source(self, url, now):
        if self.fail_feed:
            raise RuntimeError("offline")
        return "مصدر إضافي", self.extra

    def analyze(self, row):
        if self.fail_ai:
            raise RuntimeError("offline")
        return analysis()

    def analyze_batch(self, articles, events, model):
        return [validate_analysis(self.analyze(row)) for row in articles]

    def send(self, text):
        if self.fail_send:
            raise RuntimeError("offline")
        self.sent.append(text)
        return {"message_id": len(self.sent)}


class BotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = database(str(Path(self.temp.name) / "test.db"))
        self.c = Config()
        self.now = datetime(2026, 11, 9, 3, 59, tzinfo=UTC)
        self.s = FakeServices()

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def article(self, ident="one"):
        return dict(id=ident, title="خبر", url="https://www.yemenmonitor.com/" + ident,
                    body="نص الخبر", published=self.now.timestamp(), seen=self.now.timestamp())

    def test_rss_html_and_bad_date(self):
        raw = b'''<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><item>
        <title>Test</title><link>https://www.yemenmonitor.com/a#fragment</link><pubDate>invalid</pubDate>
        <content:encoded><![CDATA[<p>Full text</p><script>ignore me</script>]]></content:encoded>
        </item><item><title>Bad</title><link>javascript:alert(1)</link></item></channel></rss>'''
        rows = parse_feed(raw, self.now)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["body"], "Full text")
        self.assertIsNone(rows[0]["published"])
        self.assertFalse(rows[0]["url"].endswith("fragment"))

    def test_xml_entities_rejected(self):
        with self.assertRaises(ValueError):
            parse_feed(b'<!DOCTYPE rss><rss/>', self.now)

    def test_schedule_timezone_and_midnight(self):
        slot, label = latest_slot(self.now, self.c)
        self.assertEqual(slot.day, 8)
        self.assertEqual(label, "ليلي")
        slot, label = latest_slot(self.now + timedelta(minutes=1), self.c)
        self.assertEqual(slot.hour, 7)
        self.assertEqual(label, "صباحي")

    def test_first_run_suppresses_alerts_and_deduplicates(self):
        self.s.items = [self.article()]
        ingest(self.db, self.s, self.now, self.c)
        ingest(self.db, self.s, self.now, self.c)
        analyze_pending(self.db, self.s, self.now, self.c)
        self.assertEqual(self.db.execute("SELECT count(*) FROM articles").fetchone()[0], 1)
        self.assertEqual(self.s.sent, [])

    def test_new_alert_sent_once_and_event_dedup(self):
        ingest(self.db, self.s, self.now, self.c)
        self.s.items = [self.article()]
        ingest(self.db, self.s, self.now, self.c)
        analyze_pending(self.db, self.s, self.now, self.c)
        deliver(self.db, self.s)
        self.s.items.append(self.article("two"))
        ingest(self.db, self.s, self.now, self.c)
        analyze_pending(self.db, self.s, self.now, self.c)
        self.assertEqual(len(self.s.sent), 1)

    def test_delivery_survives_failure(self):
        ingest(self.db, self.s, self.now, self.c)
        self.s.items = [self.article()]
        ingest(self.db, self.s, self.now, self.c)
        self.s.fail_send = True
        analyze_pending(self.db, self.s, self.now, self.c)
        self.assertEqual(self.db.execute("SELECT sent FROM outbox").fetchone()[0], 0)
        self.s.fail_send = False
        deliver(self.db, self.s)
        deliver(self.db, self.s)
        self.assertEqual(len(self.s.sent), 1)

    def test_ai_failure_keeps_article_pending(self):
        self.s.items = [self.article()]
        ingest(self.db, self.s, self.now, self.c)
        self.s.fail_ai = True
        analyze_pending(self.db, self.s, self.now, self.c)
        row = self.db.execute("SELECT * FROM articles").fetchone()
        self.assertIsNone(row["analysis"])
        self.assertEqual(row["attempts"], 1)
        self.s.fail_ai = False
        analyze_pending(self.db, self.s, self.now + timedelta(minutes=2), self.c)
        self.assertIsNotNone(self.db.execute("SELECT analysis FROM articles").fetchone()[0])

    def test_batch_matches_out_of_order_ids_and_shared_quota_backoff(self):
        from bot import GroqError, Services
        self.s.items = [self.article(str(i)) for i in range(4)]
        ingest(self.db, self.s, self.now, self.c)
        self.c.key = "test"
        service = Services(self.c)
        items = [dict(analysis(), id=i, summary=str(i)) for i in reversed(range(4))]
        response = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"items": items})}}]}
        with patch("bot.request", side_effect=GroqError("quota", 90)) as call:
            analyze_pending(self.db, service, self.now, self.c)
            analyze_pending(self.db, service, self.now + timedelta(seconds=30), self.c)
            self.assertEqual(call.call_count, 1)
        self.assertEqual(get_meta(self.db, "ai_state"), "quota")
        with patch("bot.request", return_value=json.dumps(response).encode()) as call:
            result = service.analyze_batch([{"id":i} for i in range(4)], {}, self.c.model)
            self.assertEqual([i["summary"] for i in result], ["0","1","2","3"])
            self.assertEqual(call.call_count, 1)
            url, payload, headers = call.call_args.args
            self.assertEqual(url, "https://api.groq.com/openai/v1/chat/completions")
            self.assertEqual(headers, {"Authorization": "Bearer test"})
            self.assertTrue(payload["response_format"]["json_schema"]["strict"])
        with patch("bot.request", return_value=b'{"choices":[]}'), self.assertRaises(GroqError):
            service.analyze_batch([{"id":0}], {}, self.c.model)

    def test_migrating_gemini_preserves_analyzed_news_and_ignores_old_model(self):
        from bot import active_model, set_meta
        self.s.items = [self.article()]
        ingest(self.db, self.s, self.now, self.c)
        analyze_pending(self.db, self.s, self.now, self.c)
        with self.db:
            set_meta(self.db, "gemini_model", "gemini-test")
            set_meta(self.db, "decision_engine", "gemini-digest-v1")
        self.db.close()
        self.db = database(str(Path(self.temp.name) / "test.db"))
        self.assertEqual(active_model(self.db, self.c), "openai/gpt-oss-120b")
        self.assertEqual(self.db.execute("SELECT COUNT(analysis) FROM articles").fetchone()[0], 1)

    def test_digest_survives_restart_without_duplicates(self):
        self.s.items = [self.article()]
        ingest(self.db, self.s, self.now, self.c)
        analyze_pending(self.db, self.s, self.now, self.c)
        later = self.now + timedelta(minutes=2)
        make_digest(self.db, later, self.c)
        make_digest(self.db, later, self.c)
        deliver(self.db, self.s)
        self.assertEqual(len(self.s.sent), 3)
        self.assertIn('href=', self.s.sent[0])

    def test_missing_old_future_dates_not_urgent(self):
        row = {**self.article(), "suppress_alert": 0}
        for stamp in (None, self.now.timestamp() - 20000, self.now.timestamp() + 100):
            row["published"] = stamp
            self.assertFalse(eligible_alert(row, analysis(), self.now, self.c))

    def test_sections_merge_sources_and_skip_irrelevant(self):
        from bot import digest_sections
        event = analysis()
        rows = [dict(self.article(), source=src, analysis=json.dumps(event))
                for src in ("المصدر الأول", "المصدر الثاني")]
        rows.append(dict(self.article(), source="دعاية", analysis=json.dumps(dict(event, relevant=False))))
        messages = digest_sections(rows, "صباحي")
        self.assertEqual(len(messages), 3)
        self.assertEqual(messages[0].count(event["summary"]), 1)
        self.assertEqual(messages[0].count("<a "), 2)
        self.assertNotIn("دعاية", "".join(messages))

    def test_delete_only_after_24_hours_and_restart(self):
        from bot import Services, expire_messages
        svc = Services(self.c)
        svc.db = self.db
        sent = int(self.now.timestamp())
        with patch.object(svc, "telegram", return_value={"message_id": 88, "date": sent}):
            svc.send("موجز")
        self.db.close()
        self.db = database(str(Path(self.temp.name) / "test.db"))
        with patch.object(svc, "telegram") as api:
            expire_messages(self.db, svc, self.now + timedelta(hours=23, minutes=59))
            api.assert_not_called()
            expire_messages(self.db, svc, self.now + timedelta(hours=24))
            api.assert_called_once_with("deleteMessage", {"chat_id": self.c.chat, "message_id": 88})

    def test_clear_only_owner_receipts(self):
        for chat, mid in [("123", 51), ("999", 52)]:
            self.db.execute("INSERT INTO expiry VALUES (?,?,?,0)", (chat, mid, 9999999999))
        self.db.commit()
        self.receive("/clearbot", owner=999)
        self.assertEqual(self.db.execute("SELECT min(due) FROM expiry").fetchone()[0], 9999999999)
        self.receive("/clearbot", uid=2)
        self.assertEqual([r[0] for r in self.db.execute("SELECT message FROM expiry WHERE due<9999999999")], [51])

    def test_model_change_is_validated_and_persistent(self):
        self.c.key = "example"
        with patch("bot.check_generation", return_value=analysis()):
            self.receive("/model org/test-model")
        self.assertEqual(get_meta(self.db, "groq_model"), "org/test-model")
        with patch("bot.request", side_effect=RuntimeError):
            self.receive("/model org/unavailable", uid=2)
        self.assertEqual(get_meta(self.db, "groq_model"), "org/test-model")

    def test_validation_blocks_ambiguous_and_string_boolean(self):
        value = analysis()
        value['urgent'] = 'false'
        with self.assertRaises(ValueError):
            validate_analysis(value)

    def test_chunk_utf16_limit(self):
        for part in chunks("🚨" * 5000):
            self.assertLessEqual(len(part.encode("utf-16-le")) // 2, 4096)

    def test_outage_warning_and_pending_analysis(self):
        self.s.items = [self.article()]
        ingest(self.db, self.s, self.now, self.c)
        make_digest(self.db, self.now + timedelta(hours=2), self.c)
        deliver(self.db, self.s)
        self.assertIn('Groq', self.s.sent[-1])
        self.assertEqual(self.db.execute('SELECT digested FROM articles').fetchone()[0], 0)

    def command(self, uid=1, owner=123, chat_type="private"):
        self.c.chat = "123"
        self.s.updates = [{"update_id": uid, "message": {"text": "أعطني آخر الأخبار",
            "chat": {"id": owner, "type": chat_type}, "from": {"id": owner}}}]
        receive_requests(self.db, self.s, self.now, self.c)
        process_requests(self.db, self.s, self.now, self.c)
        deliver(self.db, self.s)
        finish_requests(self.db, self.s, self.c)

    def test_arabic_request_variants(self):
        for text in ("اعطني اخر الاخبار", "أَعْطِنِي آخِر الأَخْبَار", "/news", "وش الجديد؟"):
            self.assertTrue(is_news_request(text), text)
        self.assertFalse(is_news_request("مرحبا"))

    def test_request_refreshes_and_preserves_scheduled_digest(self):
        self.s.items = [self.article()]
        self.command()
        self.assertEqual(self.s.feed_calls, 1)
        self.assertIn("href=", self.s.sent[-3])
        self.assertEqual(self.db.execute("SELECT digested FROM articles").fetchone()[0], 0)
        self.command(2)
        self.assertFalse(any("href=" in part for part in self.s.sent[-3:]))
        self.assertEqual(get_meta(self.db, "telegram_offset"), "3")

    def test_request_ignores_other_users_and_groups(self):
        self.command(owner=999)
        self.command(uid=2, chat_type="group")
        self.assertEqual(self.s.sent, [])
        self.assertEqual(self.s.feed_calls, 0)

    def test_request_is_not_reprocessed_after_restart(self):
        self.s.items = [self.article()]
        self.s.fail_send = True
        self.command()
        self.db.close()
        self.db = database(str(Path(self.temp.name) / "test.db"))
        self.s.fail_send = False
        self.command()
        self.assertEqual(self.s.feed_calls, 1)
        self.assertEqual(len(self.s.sent), 3)

    def test_request_does_not_claim_no_news_when_feed_fails(self):
        self.s.fail_feed = True
        self.command()
        self.assertIn("تعذر تحديث", self.s.sent[-1])
        self.assertNotIn("لا توجد مستجدات", self.s.sent[-1])

    def test_request_retries_pending_analysis_without_losing_news(self):
        self.s.items = [self.article()]
        self.s.fail_ai = True
        self.command()
        self.assertIn('Groq', self.s.sent[-1])
        self.assertEqual(self.db.execute('SELECT count(*) FROM requested_articles').fetchone()[0], 0)
        self.assertIn("href=", self.s.sent[-1])
        self.command(2)
        self.assertFalse(any("href=" in part for part in self.s.sent[-3:]))
        self.now += timedelta(minutes=2)
        self.s.fail_ai = False
        self.command(3)
        self.assertIn("href=", self.s.sent[-3])

    def test_payment_required_defers_ai_but_delivers_scheduled_headlines(self):
        from io import BytesIO
        from urllib.error import HTTPError
        from bot import GroqError, groq_http_error
        err = HTTPError("https://example.org", 402, "", {}, BytesIO(b"{}"))
        self.assertEqual(groq_http_error(err).code, "billing")
        self.s.items = [self.article()]
        ingest(self.db, self.s, self.now, self.c)
        with patch.object(self.s, "analyze_batch", side_effect=GroqError("billing", 600)):
            analyze_pending(self.db, self.s, self.now, self.c)
        later = self.now + timedelta(minutes=2)
        make_digest(self.db, later, self.c)
        make_digest(self.db, later, self.c)
        deliver(self.db, self.s)
        self.assertEqual(len(self.s.sent), 1)
        self.assertIn("href=", self.s.sent[0])
        self.assertIn("الفوترة", self.s.sent[0])
        self.assertEqual(self.db.execute("SELECT digested FROM articles").fetchone()[0], 0)

    def receive(self, text, uid=1, owner=123):
        self.c.chat = "123"
        self.s.updates = [{"update_id": uid, "message": {"text": text,
            "chat": {"id": owner, "type": "private"}, "from": {"id": owner}}}]
        receive_requests(self.db, self.s, self.now, self.c)

    def test_acknowledgement_before_any_network_analysis_and_spam_merged(self):
        self.s.items = [self.article()]
        self.receive("/news")
        self.assertIn("استلمت طلبك", self.s.sent[0])
        self.assertEqual(self.s.feed_calls, 0)
        for uid in range(2, 8):
            self.receive("/news", uid)
        self.assertEqual(self.db.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
        self.assertLessEqual(len(self.s.sent), 2)
        process_requests(self.db, self.s, self.now, self.c)
        self.assertEqual(self.s.feed_calls, 1)
        self.assertTrue(self.s.edits)
        self.assertIn("اكتمل", self.s.edits[-1])

    def test_status_works_while_worker_is_analyzing(self):
        self.s.items = [self.article()]
        original = self.s.feed
        def slow_analysis(row):
            self.receive("/status", 2)
            self.assertIn("أجلب", self.s.sent[-1])
            return original(row)
        self.s.feed = slow_analysis
        self.receive("/news")
        process_requests(self.db, self.s, self.now, self.c)

    def test_web_button_issues_link_for_owner_without_domain_settings(self):
        from bot import NewsMessage
        with patch.dict("os.environ", {}, clear=True):
            self.receive("/web", owner=987)
            self.assertEqual(self.db.execute("SELECT count(*) FROM web_tokens").fetchone()[0], 0)
            self.receive("◈ افتح مِرقاب", 2)
        self.assertIsInstance(self.s.sent[-1], NewsMessage)
        self.assertIn('href="https://mojasai-production.up.railway.app/#login=', self.s.sent[-1])

    def test_links_only_on_request(self):
        from bot import NewsMessage
        self.s.items = [self.article()]
        self.command()
        self.assertIsInstance(self.s.sent[-1], NewsMessage)
        self.assertIn('<a href=', self.s.sent[-3])
        self.assertTrue(self.s.sent[-3].endswith('</a>'))

    def test_source_add_list_ingest_remove(self):
        self.s.extra = [self.article("external")]
        self.receive("/addsource https://example.org/feed")
        self.assertEqual(self.db.execute("SELECT count(*) FROM feeds").fetchone()[0], 0)
        process_requests(self.db, self.s, self.now, self.c)
        self.assertIn("أضفت المصدر", self.s.sent[-1])
        row = self.db.execute("SELECT * FROM articles").fetchone()
        self.assertEqual(row["source"], "مصدر إضافي")
        self.assertEqual(row["suppress_alert"], 1)
        self.receive("/sources", 2)
        self.assertIn("مصدر إضافي", self.s.sent[-1])
        self.s.extra.append(self.article("external-new"))
        ingest(self.db, self.s, self.now, self.c)
        self.assertEqual(self.db.execute("SELECT count(*) FROM articles").fetchone()[0], 2)
        self.receive("/removesource 1", 3)
        self.assertEqual(self.db.execute("SELECT count(*) FROM feeds").fetchone()[0], 0)

    def test_source_changes_owner_only(self):
        self.receive("/addsource https://example.org/feed", owner=999)
        self.assertEqual(self.db.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)

    def test_primary_catalog_promotes_existing_private_feed_once(self):
        from bot import X_FEEDS, add_source, source_catalog
        url = next(iter(X_FEEDS))
        saved = url + "?key=test-only"
        with self.db:
            self.db.execute("INSERT INTO feeds(url,title) VALUES (?,?)", (saved, "قديم"))
        sources = source_catalog(self.db, self.c)
        self.assertEqual(len(sources), 6)
        self.assertIn(("أساسي", saved, X_FEEDS[url]), sources)
        self.assertIn("موجود", add_source(self.db, self.s, self.now, self.c, url))
        self.receive("/sources")
        self.assertNotIn("test-only", self.s.sent[-1])
        self.assertIn("يمن شباب", self.s.sent[-1])

    def test_primary_first_success_suppresses_only_initial_items(self):
        from bot import set_meta
        with self.db:
            set_meta(self.db, "initialized", self.now.timestamp())
        self.s.extra = [self.article("existing")]
        ingest(self.db, self.s, self.now, self.c)
        self.s.extra.append(self.article("later"))
        ingest(self.db, self.s, self.now, self.c)
        self.assertEqual(dict(self.db.execute("SELECT id,suppress_alert FROM articles")),
                         {"existing": 1, "later": 0})

    def test_private_feed_addresses_rejected(self):
        for address in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "::1"):
            with patch("bot.socket.getaddrinfo", return_value=[(None, None, None, None, (address, 443))]):
                with self.assertRaises(ValueError):
                    public_feed_url("https://example.org/feed")
        for url in ("http://example.org/feed", "https://user:pass@example.org/feed", "https://example.org:8080/feed"):
            with self.assertRaises(ValueError):
                public_feed_url(url)

    def test_invalid_feed_not_saved(self):
        self.s.fail_feed = True
        self.receive("/addsource https://example.org/feed")
        process_requests(self.db, self.s, self.now, self.c)
        self.assertIn("تعذر إضافة", self.s.sent[-1])
        self.assertEqual(self.db.execute("SELECT count(*) FROM feeds").fetchone()[0], 0)

    def test_other_rss_domains_supported(self):
        raw = b'<rss><channel><item><title>External</title><link>https://example.org/news/1</link></item></channel></rss>'
        self.assertEqual(len(parse_feed(raw, self.now)), 1)

    def test_news_button_and_persistent_keyboard(self):
        from bot import Services
        service = Services(self.c)
        captured = []
        service.telegram = lambda method, payload: captured.append(payload)
        service.send("hello")
        self.assertTrue(captured[0]["reply_markup"]["is_persistent"])
        self.receive("📰 آخر الأخبار")
        self.assertEqual(self.db.execute("SELECT kind FROM jobs").fetchone()[0], "news")

    def test_source_check_buttons_and_duplicate_requests(self):
        self.s.items = [self.article()]
        self.receive("🗂 المصادر الحالية")
        self.assertIn("يمن مونيتور", self.s.sent[-1])
        self.receive("🔎 فحص المصادر", 2)
        self.receive("🔎 فحص المصادر", 3)
        self.assertEqual(self.s.feed_calls, 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
        process_requests(self.db, self.s, self.now, self.c)
        self.assertIn("✅ 0", self.s.sent[-1])
        self.assertEqual(self.db.execute("SELECT count(*) FROM articles").fetchone()[0], 0)

    def test_source_check_failure_and_empty(self):
        self.receive("/checksources")
        self.s.fail_feed = True
        process_requests(self.db, self.s, self.now, self.c)
        self.assertIn("❌ 0", self.s.sent[-1])
        self.s.fail_feed = False
        self.receive("/checksources", 2)
        process_requests(self.db, self.s, self.now, self.c)
        self.assertIn("فارغة", self.s.sent[-1])

    def test_receiver_is_responsive_during_blocked_worker(self):
        entered, release = threading.Event(), threading.Event()
        errors = []
        self.s.items = [self.article()]
        self.receive("/news")
        def blocked(row):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("Test timed out")
            return self.s.items
        self.s.feed = blocked
        def work():
            db = database(str(Path(self.temp.name) / "test.db"))
            try:
                process_requests(db, self.s, self.now, self.c)
            except Exception as exc:
                errors.append(exc)
            finally:
                db.close()
        worker = threading.Thread(target=work)
        worker.start()
        try:
            self.assertTrue(entered.wait(3))
            self.receive("/status", 2)
            self.assertIn("أجلب", self.s.sent[-1])
            self.receive("/news", 3)
            self.assertEqual(self.db.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
        finally:
            release.set()
            worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
