import json
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, call, patch

with patch("os.makedirs"):
    from app import server


class TodayChannelsTests(unittest.TestCase):
    def setUp(self):
        now = datetime.fromisoformat("2026-12-23T00:06:00+08:00")
        clock = Mock(wraps=datetime)
        clock.now.side_effect = lambda tz: now.astimezone(tz)
        self.checked = int(now.timestamp() * 1000)
        self.lookup = Mock(return_value=[{"id": 1}, {"id": 2}, {"id": 3}])
        self.feed = Mock(return_value=([], False))
        self.timestamp = Mock(return_value=self.checked)
        patches = patch.multiple(server, datetime=clock, cached_lookup=self.lookup,
                                 feed_episodes=self.feed, feed_checked_at=self.timestamp)
        patches.start()
        self.addCleanup(patches.stop)

    def test_taiwan_midnight_and_latest_published_only(self):
        latest = dict(title="Now", pub="2026-12-22T16:06:00+00:00", duration=120)
        self.feed.return_value = ([
            dict(latest, pub="2026-12-22T16:06:01+00:00"),
            dict(latest, audio="https://example.invalid/private.mp3", desc="private"),
            dict(latest, pub="2026-12-22T16:00:00+00:00"),
            dict(latest, pub="2026-12-22T15:59:59+00:00"),
        ], False)
        self.assertEqual(server.today_channels("1"), [
            dict(id=1, checkedAt=self.checked, count=2, latest=latest, stale=False)])
        self.feed.assert_called_once_with({"id": 1}, refresh=False)

    def test_empty_missing_and_failed_feeds_are_distinguishable(self):
        old = dict(title="Cached", pub="2026-12-22T16:00:00+00:00", duration=60)
        self.feed.side_effect = lambda show, refresh: {
            1: ([], False), 2: ([], True), 3: ([old], True)}[show["id"]]
        self.timestamp.side_effect = {1: self.checked, 2: None, 3: self.checked - 60000}.get
        self.assertEqual(server.today_channels("3,4,2,1"), [
            dict(id=3, checkedAt=self.checked - 60000, count=1, latest=old, stale=True),
            dict(id=4, stale=True),
            dict(id=2, stale=True),
            dict(id=1, checkedAt=self.checked, count=0, latest=None, stale=False)])

    def test_manual_refresh_only_once_per_requested_channel(self):
        rows = server.today_channels("2,1,2", refresh=True)
        self.assertEqual([r["id"] for r in rows], [2, 1])
        self.lookup.assert_called_once_with([2, 1])
        self.assertCountEqual(self.feed.call_args_list, [
            call({"id": 2}, refresh=True), call({"id": 1}, refresh=True)])

    def test_reject_invalid_ids_before_lookup(self):
        for ids in ("", "0", "-1", "1,", "1,,2", "1234567890123", "1,abc", "1," * 18 + "2"):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                server.today_channels(ids)
        self.lookup.assert_not_called()
        self.feed.assert_not_called()


class RecentChannelsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.con = sqlite3.connect(":memory:")
        self.con.row_factory = sqlite3.Row
        self.addCleanup(self.con.close)
        patches = patch.multiple(server, LIB=self.root, APP=self.root, db=lambda: self.con)
        patches.start()
        self.addCleanup(patches.stop)
        self.addCleanup(server._source_info.cache_clear)
        server.db_init()

    def episode(self, number, channel, pos=10):
        eid = f"{number:012x}"
        info = dict(title=eid, channel=channel, show=f"Podcast {number}", art=f"{number}.jpg",
                    segments=[{"end": 50}], audio="https://example.invalid/episode.mp3")
        (self.root / (eid + ".json")).write_text(json.dumps(info), encoding="utf-8")
        if pos is not None:
            self.con.execute("INSERT INTO progress VALUES(?,?,?)", (eid, pos, f"2026-12-{number:02d}"))

    def test_only_listened_channels_in_order_with_latest_metadata(self):
        self.episode(3, 12)
        self.episode(2, 35)
        self.episode(1, 12)
        self.episode(4, 67, pos=0)
        self.episode(5, 89, pos=None)
        self.episode(6, None)
        self.episode(7, "novel")
        self.assertEqual(server.study_home()["recentChannels"], [
            dict(id=12, name="Podcast 3", art="3.jpg"),
            dict(id=35, name="Podcast 2", art="2.jpg")])

    def test_max_eight_distinct_recent_channels(self):
        for number in range(1, 11):
            self.episode(number, number)
        self.episode(11, 10)
        rows = server.study_home()["recentChannels"]
        self.assertEqual([r["id"] for r in rows], list(range(10, 2, -1)))
