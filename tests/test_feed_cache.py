import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest.mock import Mock, call, patch

with patch("os.makedirs"):
    from app import server


def shows(ids):
    return [dict(id=cid, name=f"Show {cid}", rank=i, feed=f"feed-{cid}",
                 author="Author", art="icon", levels=["demo"], genre="News")
            for i, cid in enumerate(ids, 1)]


def rss(*episodes):
    items = "".join(
        f"<item><title>{name}</title><pubDate>{format_datetime(pub)}</pubDate>"
        f'<enclosure url="{name}.mp3"/><description>Hello</description></item>'
        for name, pub in episodes)
    return f"<rss><channel>{items}</channel></rss>".encode()


class FeedCacheTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 23, 2, tzinfo=timezone.utc)

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return self.now.astimezone(tz)

        clock = Mock()
        clock.time.side_effect = clock.monotonic.side_effect = lambda: self.now.timestamp()
        self.http = Mock(return_value=rss())
        self.lookup = Mock(side_effect=shows)
        patches = [
            patch.multiple(server, datetime=Clock, time=clock, _lookup=self.lookup, http_get=self.http,
                           episode_status=Mock(return_value={"done": False}), _known={}, _cache={},
                           _catalog={}, LISTS={"demo": ("Demo", [1, 2])}),
            patch.object(server.study, "datetime", Clock),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        server._feed.cache_clear()
        self.addCleanup(server._feed.cache_clear)

    def test_source_ranks_and_transcription_status_are_not_cached(self):
        self.http.side_effect = lambda url, timeout: rss((url, self.now))
        first = server.cached_shows("list:demo")[1]
        eps, stale = server.feed_episodes(first)
        self.assertFalse(stale)
        self.assertEqual(eps[0]["rank"], 2)
        eps[0]["title"] = "changed"
        self.assertFalse(server._known)
        latest = server.list_new(src="list:demo")
        self.assertEqual([e["rank"] for e in latest], [1, 2])
        self.assertFalse(latest[1]["done"])
        server.episode_status.return_value = {"done": True}
        detail = server.show_episodes(2)
        self.assertEqual(detail["checkedAt"], int(self.now.timestamp() * 1000))
        self.assertFalse(detail["stale"])
        episode = detail["episodes"][0]
        self.assertEqual((episode["title"], episode["rank"], episode["done"]), ("feed-2", 1, True))
        self.assertNotIn("desc", episode)
        self.assertEqual(episode["intro"], "Hello")
        other = server.cached_lookup([2, 1])[0]
        plain = server.feed_episodes(other)[0][0]
        self.assertEqual(plain["rank"], 1)
        self.assertNotIn("done", plain)
        self.assertNotIn("intro", plain)
        self.lookup.assert_called_once_with([1, 2])
        self.assertEqual(self.http.call_count, 2)

    def test_directory_and_metadata_are_shared_for_six_hours(self):
        with patch.object(server, "_source_ids", return_value=["1", "2"]) as source:
            server.cached_shows(server.DEFAULT_SRC)
            server.cached_lookup([2, 3])
            self.now += timedelta(hours=6, seconds=-1)
            server.cached_shows(server.DEFAULT_SRC)
            self.assertEqual(self.lookup.call_args_list, [call([1, 2]), call([3])])
            self.assertEqual(source.call_count, 1)
            self.now += timedelta(seconds=1)
            server.cached_shows(server.DEFAULT_SRC)
            self.assertEqual((source.call_count, self.lookup.call_count), (2, 3))
            server.cached_shows(server.DEFAULT_SRC, refresh=True)
            self.assertEqual((source.call_count, self.lookup.call_count), (3, 4))

    def test_home_and_channel_share_refresh_time_and_current_taiwan_day(self):
        midnight = self.now.astimezone(server.study.TAIWAN).replace(hour=0)
        self.http.return_value = rss(("today", midnight), ("latest", self.now),
                                     ("yesterday", midnight - timedelta(seconds=1)),
                                     ("future", self.now + timedelta(minutes=3)))
        summary, = server.today_channels("1")
        self.assertEqual(summary["count"], 2)
        self.assertEqual(summary["latest"], {"title": "latest", "pub": self.now.isoformat(), "duration": 0})
        self.assertFalse(server._known)
        server.episode_status.assert_not_called()
        self.now += timedelta(minutes=1)
        detail = server.show_episodes(1)
        self.assertEqual(summary["checkedAt"], detail["checkedAt"])
        self.assertEqual([e["title"] for e in detail["episodes"]], ["latest", "today", "yesterday"])
        self.assertEqual(self.http.call_count, 1)
        self.http.return_value = rss(("updated", self.now))
        updated, = server.today_channels("1", refresh=True)
        self.assertGreater(updated["checkedAt"], detail["checkedAt"])
        self.assertEqual(server.show_episodes(1)["episodes"][0]["title"], "updated")
        self.assertEqual(self.http.call_count, 2)

    def test_even_empty_feeds_expire_in_fifteen_minutes_and_allow_refresh(self):
        self.assertEqual(server.show_episodes(1)["episodes"], [])
        self.http.return_value = rss(("new", self.now))
        self.now += timedelta(seconds=899)
        self.assertEqual(server.show_episodes(1)["episodes"], [])
        self.now += timedelta(seconds=1)
        self.assertEqual(server.show_episodes(1)["episodes"][0]["title"], "new")
        self.http.return_value = rss(("changed", self.now))
        self.assertEqual(server.show_episodes(1, refresh=True)["episodes"][0]["title"], "changed")
        self.assertEqual(self.http.call_count, 3)

    def test_failed_requests_back_off_and_keep_last_success(self):
        show = shows([1])[0]
        self.http.side_effect = [TimeoutError(), rss(("old", self.now)), b"<html/>", rss()]
        self.assertEqual(server.feed_episodes(show), ([], True))
        self.assertIsNone(server.feed_checked_at(1))
        self.now += timedelta(seconds=59)
        self.assertEqual(server.feed_episodes(show), ([], True))
        self.now += timedelta(seconds=1)
        good = server.show_episodes(1)
        self.assertFalse(good["stale"])
        self.now += timedelta(seconds=1)
        failed = server.show_episodes(1, refresh=True)
        self.assertTrue(failed["stale"])
        self.assertEqual(failed["episodes"][0]["title"], "old")
        self.assertEqual(failed["checkedAt"], good["checkedAt"])
        self.assertEqual(server.feed_episodes(show, refresh=True), ([], False))
        self.assertEqual(self.http.call_count, 4)

    def test_scheduled_episodes_and_taiwan_midnight(self):
        self.now = self.now.replace(hour=15, minute=58)
        eastern = timezone(timedelta(hours=-5))
        self.http.return_value = rss(("soon", self.now + timedelta(minutes=1)),
                                     ("tomorrow", self.now + timedelta(minutes=2)),
                                     ("now", self.now.astimezone(eastern)))
        def titles():
            return [e["title"] for e in server.show_episodes(1)["episodes"]]
        self.assertEqual(titles(), ["now"])
        self.now += timedelta(minutes=1)
        self.assertEqual(titles(), ["soon", "now"])
        self.assertEqual(self.http.call_count, 1)
        self.now += timedelta(minutes=1)
        self.assertEqual(titles(), ["tomorrow", "soon", "now"])
        self.assertEqual(self.http.call_count, 2)

    def test_keep_all_recent_episodes_and_bound_older_history(self):
        today = [(f"today-{i}", self.now - timedelta(minutes=i)) for i in range(50)]
        old = [(f"old-{i}", self.now - timedelta(days=i + 8)) for i in range(80)]
        self.http.return_value = rss(*old, ("yesterday", self.now - timedelta(days=1)), *today)
        self.assertEqual(len(server.show_episodes(1)["episodes"]), 50)
        self.assertEqual(len(server.list_new(days=7, src="list:demo")), 51)
        self.http.return_value = rss(*old)
        self.assertEqual(len(server.show_episodes(1, refresh=True)["episodes"]), 40)
        self.assertEqual(len(server.feed_episodes(shows([1])[0])[0]), 40)

    def test_concurrent_refreshes_for_one_channel_share_the_request(self):
        started, waiting, release = threading.Event(), threading.Event(), threading.Event()
        lock = threading.Lock()

        class ProbeLock:
            def __enter__(self):
                if lock.locked():
                    waiting.set()
                lock.acquire()

            def __exit__(self, *args):
                lock.release()

        def download(url, timeout):
            started.set()
            release.wait(5)
            return rss(("episode", self.now))

        self.http.side_effect = download
        server._feed(1).lock = ProbeLock()
        with ThreadPoolExecutor(2) as pool:
            try:
                a = pool.submit(server.feed_episodes, shows([1])[0], True)
                self.assertTrue(started.wait(2))
                b = pool.submit(server.feed_episodes, shows([2, 1])[1], True)
                self.assertTrue(waiting.wait(2))
            finally:
                release.set()
            self.assertEqual(a.result()[0][0]["rank"], 1)
            self.assertEqual(b.result()[0][0]["rank"], 2)
        self.assertEqual(self.http.call_count, 1)
