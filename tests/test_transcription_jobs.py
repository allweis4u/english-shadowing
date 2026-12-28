import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

with patch("os.makedirs"):
    from app import server


class TranscriptionJobTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "tmp").mkdir()
        self.ids = [f"{i:012x}" for i in range(4)]
        sources = {eid: dict(title=f"Episode {i}", show="Test show", art="cover.png",
                             pub="2026-01-01", duration=80, desc="private description",
                             audio="https://example.invalid/test.mp3?token=private")
                   for i, eid in enumerate(self.ids)}
        self.pool, self.analyzer = Mock(), Mock()
        mocks = patch.multiple(
            server, LIB=root, TMP=root / "tmp", AUDIO_DIR=root / "audio", jobs={},
            _transcription_sources={}, _known=sources, _transcriptions=self.pool, _downloads=Mock(),
            analyzer=self.analyzer, episode_status=Mock(return_value={}))
        mocks.start()
        self.addCleanup(mocks.stop)

    def test_get_returns_only_pending_podcasts_in_queue_order(self):
        failed, first, second, active = self.ids
        for eid in self.ids:
            server.prepare_episode(eid)
        server.prepare_episode(first)
        self.assertEqual(self.pool.submit.call_count, 4)
        server.jobs[failed].update(state="error", msg="Traceback /private/path")
        server.jobs[active].update(state="transcribing", progress=.82)
        server.jobs["zh-" + active] = {"state":"error"}
        server.jobs["999999999999"] = {"state":"queued", "id":"999999999999"}
        handler = object.__new__(server.Handler)
        handler.path = "/api/transcriptions"
        handler._send = Mock()
        handler.do_GET()
        code, rows = handler._send.call_args.args
        self.assertEqual(code, 200)
        self.assertEqual([r["id"] for r in rows], [active, first, second, failed])
        self.assertEqual(rows[0], dict(id=active, title="Episode 3", show="Test show", art="cover.png",
                                       pub="2026-01-01", duration=80, state="transcribing", progress=.82))
        self.assertIn("重試", rows[-1]["msg"])
        self.assertNotIn("private", json.dumps(rows))
        self.assertNotIn("audio", json.dumps(rows))

    def test_refresh_does_not_replace_queued_source_and_completion_removes_row(self):
        eid = self.ids[0]
        server.prepare_episode(eid)
        original = server._known[eid]["audio"]
        server._known[eid].update(title="Replaced", audio="https://example.invalid/new.mp3")

        def download(url, path, job):
            self.assertEqual(url, original)
            Path(path).touch()
            job["progress"] = .35
            self.assertEqual(server.transcription_jobs()[0]["progress"], .35)
            self.assertEqual(server.transcription_jobs()[0]["state"], "downloading")

        model = Mock()
        model.transcribe.return_value = ([], None)
        with patch.object(server, "_download", download), patch.object(server, "_decode", return_value=[0]), \
                patch.object(server, "_load_model", return_value=model):
            server.process(eid)
        self.assertEqual(server.jobs[eid]["state"], "done")
        self.assertEqual(json.loads(Path(server.transcript_path(eid)).read_text(encoding="utf-8"))["title"], "Episode 0")
        self.assertEqual(server.transcription_jobs(), [])
        self.assertNotIn(eid, server._transcription_sources)
        self.analyzer.request.assert_not_called()

    def test_failed_episode_can_retry_at_end_without_refreshing_the_show(self):
        first, second = self.ids[:2]
        server.prepare_episode(first)
        server.prepare_episode(second)
        with patch.object(server, "_download", side_effect=OSError("private download error")):
            server.process(first)
        self.assertEqual(server.transcription_jobs()[-1]["state"], "error")
        server._known.clear()
        server.prepare_episode(first)
        rows = server.transcription_jobs()
        self.assertEqual([r["id"] for r in rows], [second, first])
        self.assertEqual(rows[-1]["state"], "queued")
        self.assertNotIn("msg", rows[-1])
        self.assertEqual(self.pool.submit.call_count, 3)
        self.analyzer.request.assert_not_called()


class CancelTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "tmp").mkdir()
        self.eid = "a" * 12
        sources = {self.eid: dict(title="Episode", show="Test show", art="", pub="2026-01-01",
                                  duration=80, desc="", audio="https://example.invalid/t.mp3")}
        mocks = patch.multiple(
            server, LIB=self.root, TMP=self.root / "tmp", AUDIO_DIR=self.root / "audio", jobs={},
            _transcription_sources={}, _known=sources, _transcriptions=Mock(), _downloads=Mock(),
            analyzer=Mock(), episode_status=Mock(return_value={}))
        mocks.start()
        self.addCleanup(mocks.stop)

    def test_queued_job_cancelled_before_its_turn_never_downloads(self):
        server.prepare_episode(self.eid)
        self.assertTrue(server.cancel_transcription(self.eid))
        with patch.object(server, "_download") as download:
            server.process(self.eid)
        download.assert_not_called()
        self.assertEqual(server.jobs, {})
        self.assertEqual(server._transcription_sources, {})
        self.assertEqual(server.transcription_jobs(), [])

    def test_cancelling_mid_download_stops_reading_and_clears_the_partial_file(self):
        server.prepare_episode(self.eid)
        reads = []
        outer = self

        class Response:
            headers = {"Content-Length": "999999999"}
            def read(self, n):
                reads.append(n)
                if len(reads) == 2:
                    server.cancel_transcription(outer.eid)
                return b"x" * n
            def __enter__(self): return self
            def __exit__(self, *args): return False

        with patch("urllib.request.urlopen", return_value=Response()):
            server.process(self.eid)
        self.assertEqual(len(reads), 2)   # 第三圈進迴圈就被攔下來，沒有一路讀到底
        self.assertEqual(server.jobs, {})
        self.assertEqual(list((self.root / "tmp").iterdir()), [])

    def test_cancelling_mid_transcription_keeps_no_half_written_transcript(self):
        server.prepare_episode(self.eid)
        model, outer = Mock(), self

        def segments():
            for start in range(10):
                if start == 2:
                    server.cancel_transcription(outer.eid)
                yield Mock(start=start, end=start + 1, text="hi", words=[])

        model.transcribe.return_value = (segments(), None)
        with patch.object(server, "_download", lambda url, path, job: Path(path).touch()), \
                patch.object(server, "_decode", return_value=[0] * 16000), \
                patch.object(server, "_load_model", return_value=model), patch.object(server, "llm_unload"):
            server.process(self.eid)
        self.assertEqual(server.jobs, {})
        self.assertFalse(Path(server.transcript_path(self.eid)).exists())

    def test_cancelling_a_failed_row_just_drops_it(self):
        server.prepare_episode(self.eid)
        with patch.object(server, "_download", side_effect=OSError("boom")):
            server.process(self.eid)
        self.assertEqual(server.transcription_jobs()[0]["state"], "error")
        self.assertTrue(server.cancel_transcription(self.eid))
        self.assertEqual(server.transcription_jobs(), [])

    def test_cancelling_something_that_already_finished_says_so(self):
        self.assertFalse(server.cancel_transcription(self.eid))
        server.jobs[self.eid] = {"state": "done", "progress": 1}
        self.assertFalse(server.cancel_transcription(self.eid))


class ListenEarlyTests(unittest.TestCase):
    setUp = CancelTests.setUp

    def download(self, url, path, job):
        self.assertEqual(server.early_audio(self.eid), "")   # 下載到一半不能播
        Path(path).write_bytes(b"sound")

    def get(self, path):
        handler = object.__new__(server.Handler)
        handler.path = path
        handler._send = Mock()
        handler.do_GET()
        return handler._send.call_args.args

    def test_audio_is_playable_while_an_earlier_episode_is_still_transcribing(self):
        server.prepare_episode(self.eid)
        server._downloads.submit.assert_called_once_with(server.prefetch, self.eid)
        self.assertEqual(self.get("/api/playback/" + self.eid)[0], 404)
        with patch.object(server, "_download", self.download):
            server.prefetch(self.eid)
        row = server.transcription_jobs()[0]
        self.assertEqual(row["state"], "queued")
        code, body = self.get("/api/playback/" + self.eid)
        self.assertEqual((code, body), (200, {"audio": row["localAudio"], "segments": []}))
        self.assertEqual(Path(server.media_path(self.eid + ".mp3")).read_bytes(), b"sound")

    def test_transcription_reuses_the_download_and_keeps_the_address_working(self):
        server.prepare_episode(self.eid)
        with patch.object(server, "_download", self.download):
            server.prefetch(self.eid)
        model = Mock()
        model.transcribe.return_value = ([], None)
        with patch.object(server, "_download") as again, patch.object(server, "_decode", return_value=[0]), \
                patch.object(server, "_load_model", return_value=model), patch.object(server, "llm_unload"):
            server.process(self.eid)
        again.assert_not_called()
        self.assertEqual(server.jobs[self.eid]["state"], "done")
        self.assertEqual(Path(server.media_path(self.eid + ".mp3")), self.root / "audio" / (self.eid + ".mp3"))

    def test_failed_prefetch_waits_for_its_turn_and_failed_transcription_stays_playable(self):
        server.prepare_episode(self.eid)
        with patch.object(server, "_download", side_effect=OSError("boom")):
            server.prefetch(self.eid)
        self.assertEqual(server.jobs[self.eid]["state"], "queued")
        with patch.object(server, "_download", self.download), patch.object(server, "_decode", side_effect=OSError("bad")):
            server.process(self.eid)
        self.assertEqual(server.jobs[self.eid]["state"], "error")
        self.assertTrue(server.transcription_jobs()[0]["localAudio"])
        server.cancel_transcription(self.eid)
        self.assertEqual(list((self.root / "tmp").iterdir()), [])

    def test_cancelled_waiting_episode_disappears_and_can_be_asked_for_again(self):
        server.prepare_episode(self.eid)
        server.cancel_transcription(self.eid)
        self.assertEqual(server.transcription_jobs(), [])
        server.prepare_episode(self.eid)
        self.assertEqual(server.transcription_jobs()[0]["state"], "queued")
        self.assertEqual(server._transcriptions.submit.call_count, 1)


class BridgeStateTests(unittest.TestCase):
    def test_page_is_told_when_the_windows_helper_is_not_answering(self):
        with patch.object(server, "CODEX_BRIDGE", ""):
            self.assertEqual(server.bridge_state(), "unused")
        with patch.object(server, "CODEX_BRIDGE", "http://bridge.invalid"), \
                patch("urllib.request.urlopen", side_effect=OSError):
            self.assertEqual(server.bridge_state(), "down")
        with patch.object(server, "CODEX_BRIDGE", "http://bridge.invalid"), \
                patch("urllib.request.urlopen", return_value=MagicMock()):
            self.assertEqual(server.bridge_state(), "up")
