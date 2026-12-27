import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

with patch("os.makedirs"):  # 匯入時避免在正式資料夾建立 library/tmp
    from app import server


class ManualDifficultyTests(unittest.TestCase):
    eid = "123456abcdef"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "tmp").mkdir()
        self.transcript = root / (self.eid + ".json")
        self.analyzer = Mock()
        self.download = Mock(side_effect=lambda url, path, job: Path(path).touch())
        model = Mock()
        model.transcribe.return_value = ([], None)
        meta = {"audio": "https://example.invalid/test.mp3", "title": "Test", "show": "Test", "pub": ""}
        # 同步執行排入的工作，確認手動批次分析的選項也會傳給轉錄函式。
        pool = Mock(submit=lambda fn, *args, **kwargs: fn(*args, **kwargs))
        patches = patch.multiple(
            server, LIB=root, TMP=root / "tmp", AUDIO_DIR=root / "audio", jobs={},
            _known={self.eid: meta}, _transcriptions=pool, analyzer=self.analyzer,
            _download=self.download, _decode=Mock(return_value=[0]), _load_model=Mock(return_value=model),
            episode_status=Mock())
        patches.start()
        self.addCleanup(patches.stop)

    def test_existing_transcript_requires_explicit_analysis(self):
        self.transcript.write_text("{}", encoding="utf-8")
        server.prepare_episode(self.eid)
        self.analyzer.request.assert_not_called()
        server.prepare_episode(self.eid, analyze=True)
        self.analyzer.request.assert_called_once_with(self.eid)
        self.download.assert_not_called()

    def test_new_transcription_is_not_graded_by_default(self):
        server.prepare_episode(self.eid)
        self.assertTrue(self.transcript.is_file())
        self.analyzer.request.assert_not_called()

    def test_worker_defaults_to_transcription_only(self):
        server.jobs[self.eid] = {"state": "queued"}
        server.process(self.eid)
        self.assertEqual(server.jobs[self.eid]["state"], "done")
        self.analyzer.request.assert_not_called()

    def test_batch_analysis_after_new_transcription(self):
        server.prepare_episode(self.eid, analyze=True)
        self.assertTrue(self.transcript.is_file())
        self.analyzer.request.assert_called_once_with(self.eid)
