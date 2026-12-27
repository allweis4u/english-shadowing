import gc
import os
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from app import desktop_captions as captions


OPEN = {"op": "open", "session": "a" * 32, "text": "Listen carefully.", "playing": True}


class RequestTests(unittest.TestCase):
    def test_normalize_one_line_and_keep_close_minimal(self):
        data = dict(OPEN, text="  Listen\n\tcarefully. ", extra="ignored")
        self.assertEqual(captions.check_request(data), OPEN)
        close = {"op": "close", "session": OPEN["session"]}
        self.assertEqual(captions.check_request(close), close)
        wait = dict(close, op="wait")
        self.assertEqual(captions.check_request(dict(wait, action="play")), wait)
        for op in ("open", "update"):
            for rate in (0, 1.25, 16):
                timed = dict(OPEN, op=op, position=32.75, duration=3600.8, rate=rate)
                self.assertEqual(captions.check_request(timed), timed)

    def test_invalid_playback_times_and_rates(self):
        for key in ("position", "duration", "rate"):
            for value in (-0.1, None, "1", True, float("nan"), float("inf"), 10 ** 400):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    captions.check_request({**OPEN, key: value})
        with self.assertRaises(ValueError):
            captions.check_request(dict(OPEN, rate=16.01))

    def test_malformed_commands(self):
        for fields in ({"op": "show"}, {"session": "a" * 31}, {"session": "z" * 32},
                       {"text": None}, {"text": " \t"}, {"text": "hi\0"}, {"text": "a" * 501},
                       {"text": "\udabc"}, {"playing": 1}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                captions.check_request({**OPEN, **fields})


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.window = Mock()
        self.service = captions.Captions(self.window)
        self.update = dict(OPEN, op="update")
        self.close = {"op": "close", "session": OPEN["session"]}

    def test_old_tab_cannot_replace_or_close_new_tab(self):
        self.assertTrue(self.service.apply(OPEN))
        new_tab = dict(OPEN, session="b" * 32, text="Next sentence.")
        self.assertTrue(self.service.apply(new_tab))
        self.assertFalse(self.service.apply(self.update))
        self.assertFalse(self.service.apply(self.close))
        self.window.show.assert_called_with("Next sentence.", True)
        self.window.hide.assert_not_called()
        self.assertTrue(self.service.apply(dict(new_tab, op="update", playing=False)))
        self.window.show.assert_called_with("Next sentence.", False)

    def test_close_from_window_or_page_requires_explicit_reopen(self):
        self.assertFalse(self.service.apply(self.update))
        self.service.apply(OPEN)
        self.service.close()
        self.assertFalse(self.service.apply(self.update))
        self.assertTrue(self.service.apply(OPEN))
        self.assertFalse(self.service.apply(self.close))
        self.assertFalse(self.service.apply(self.update))
        self.assertEqual(self.window.show.call_count, 2)
        self.assertEqual(self.window.hide.call_count, 2)

    def test_button_uses_confirmed_state_and_delivers_once(self):
        self.service.apply(OPEN)
        session = OPEN["session"]
        self.window.on_playback()
        self.window.on_playback()
        self.assertEqual(self.service.wait(session, 0), {"active": True, "action": "pause"})
        self.assertEqual(self.service.wait(session, 0), {"active": True, "action": None})
        self.service.apply(dict(self.update, playing=False))
        self.window.on_playback()
        self.assertEqual(self.service.wait(session, 0), {"active": True, "action": "play"})
        self.window.on_playback()
        self.service.apply(self.update)
        self.assertIsNone(self.service.wait(session, 0)["action"])

    def test_controls_preserve_repeated_skips_and_order(self):
        self.service.apply(OPEN)
        for action in ("forward", "forward", None, "rewind", None):
            self.window.on_playback(action)
        actions = [self.service.wait(OPEN["session"], 0)["action"] for _ in range(5)]
        self.assertEqual(actions, ["forward", "forward", "pause", "rewind", None])

    def test_time_sync_and_seek_preserve_fractional_seconds(self):
        self.service.apply(dict(OPEN, position=42.5, duration=600, rate=1.5))
        self.window.set_time.assert_called_once_with(42.5, 600, 1.5, True)
        self.window.on_playback("seek", 123.75)
        self.window.on_playback("forward")
        self.service.apply(dict(self.update, position=43.5, duration=600, rate=0))
        self.window.set_time.assert_called_with(43.5, 600, 0, False)
        self.window.show.assert_called_once_with(OPEN["text"], True)
        self.assertEqual(self.service.wait(OPEN["session"], 0),
                         {"active": True, "action": "seek", "position": 123.75})
        self.assertEqual(self.service.wait(OPEN["session"], 0), {"active": True, "action": "forward"})
        self.service.apply(dict(self.update, position=43.5, duration=600, rate=1.5, playing=False))
        self.window.set_time.assert_called_with(43.5, 600, 0, False)

    def test_invalid_and_stale_commands_are_ignored(self):
        self.service.apply(OPEN)
        self.window.on_playback("seek", 0)
        self.assertIsNone(self.service.wait(OPEN["session"], 0)["action"])
        self.service.apply(dict(self.update, duration=100))
        for target in (None, -1, 101, float("nan")):
            self.window.on_playback("seek", target)
        self.assertIsNone(self.service.wait(OPEN["session"], 0)["action"])
        self.window.on_playback("seek", 78)
        self.window.on_playback()
        self.window.on_playback("forward")
        self.service.apply(dict(self.update, duration=180, playing=False))
        self.assertEqual(self.service.wait(OPEN["session"], 0)["action"], "forward")
        self.assertIsNone(self.service.wait(OPEN["session"], 0)["action"])
        self.window.on_playback("seek", 33)
        self.service.apply(dict(OPEN, session="b" * 32, duration=180))
        self.assertIsNone(self.service.wait("b" * 32, 0)["action"])
        self.window.on_playback("rewind")
        self.service.close()
        self.service.apply(OPEN)
        self.assertIsNone(self.service.wait(OPEN["session"], 0)["action"])

    def test_wait_wakes_on_button_tab_change_or_close(self):
        self.service.apply(OPEN)
        session = OPEN["session"]
        waiting = threading.Event()
        wait = self.service.controls.wait

        def record_wait(timeout):
            waiting.set()
            return wait(timeout)

        with patch.object(self.service.controls, "wait", side_effect=record_wait), ThreadPoolExecutor(1) as pool:
            def pending():
                waiting.clear()
                result = pool.submit(self.service.wait, session, 2)
                self.assertTrue(waiting.wait(1))
                return result

            first = pending()
            self.service.apply(dict(self.update, text="Keep listening."))
            self.window.on_playback()
            self.assertEqual(first.result(1), {"active": True, "action": "pause"})
            old = pending()
            self.service.apply(dict(OPEN, session="b" * 32, playing=False))
            self.window.on_playback()
            self.assertEqual(old.result(1), {"active": False, "action": None})
            self.assertFalse(self.service.wait(session, 0)["active"])
            session = "b" * 32
            self.assertEqual(self.service.wait(session, 0)["action"], "play")
            closing = pending()
            self.window.on_close()
            self.assertEqual(closing.result(1), {"active": False, "action": None})

    @patch.object(captions.time, "monotonic")
    def test_heartbeat_extends_timeout_without_redrawing(self, now):
        now.return_value = 0
        self.service.apply(OPEN)
        now.return_value = 60
        self.assertTrue(self.service.apply(self.update))
        now.return_value = 120
        self.service.poll()
        self.window.hide.assert_not_called()
        self.window.show.assert_called_once_with(OPEN["text"], True)
        now.return_value = 151
        self.service.poll()
        self.window.hide.assert_called_once()
        self.assertFalse(self.service.apply(self.update))


class PositionTests(unittest.TestCase):
    def test_default_bottom_left_and_wrapping_above_taskbar(self):
        area = (0, 0, 1920, 1040)
        self.assertEqual(captions.fit(area, None, 448, 80, 20), (20, 940))
        self.assertEqual(captions.fit(area, (20, 1020), 448, 140, 20), (20, 880))

    def test_clamp_to_secondary_monitor_with_negative_coordinates(self):
        area = (-1280, -100, 0, 900)
        self.assertEqual(captions.fit(area, (-1500, -50), 448, 80, 20), (-1280, -100))
        self.assertEqual(captions.fit(area, (300, 1200), 448, 80, 20), (-448, 820))


@unittest.skipUnless(sys.platform == "win32" and os.getenv("TEST_CAPTION_WINDOW") == "1",
                     "設 TEST_CAPTION_WINDOW=1 可在 Windows 短暫顯示測試浮窗")
class WindowTests(unittest.TestCase):
    def tearDown(self):
        # 在建立 Tk 的執行緒回收視窗與回呼的循環參照，避免後續測試的工作執行緒釋放 Tcl。
        gc.collect()

    @patch.object(captions.time, "monotonic")
    def test_timeline_progress_rate_buffer_pause_and_unknown_duration(self, now):
        with tempfile.TemporaryDirectory() as tmp:
            window = captions.CaptionWindow(Path(tmp) / "prefs.json")
            service = captions.Captions(window)
            try:
                now.return_value = 100
                service.apply(dict(OPEN, position=3599, duration=3661, rate=1.5))
                window.root.update()
                self.assertEqual(window.clock["text"], "59:59 / 1:01:01")
                self.assertTrue(window.timeline.winfo_ismapped())
                self.assertGreater(window.timeline.winfo_width(), window.px(200))
                self.assertGreaterEqual(window.clock.winfo_width(), window.clock.winfo_reqwidth())
                pos = window.position
                now.return_value = 102
                window.draw_time()
                self.assertEqual(window.clock["text"], "1:00:02 / 1:01:01")
                now.return_value = 150
                window.draw_time()
                self.assertEqual(window.clock["text"], "1:01:01 / 1:01:01")
                for playing, rate in ((True, 0), (False, 1.5)):
                    service.apply(dict(OPEN, op="update", position=80, duration=3661, playing=playing, rate=rate))
                    now.return_value += 5
                    window.draw_time()
                    self.assertEqual(window.clock["text"], "1:20 / 1:01:01")
                    self.assertEqual(window.position, pos)
                service.apply(dict(OPEN, op="update", position=18, duration=0, playing=False))
                window.root.update()
                self.assertEqual(window.clock["text"], "0:18 / --:--")
                self.assertEqual(window.timeline.itemcget(window.thumb, "state"), "hidden")
                window.timeline.event_generate("<ButtonPress-1>", x=5, y=5)
                window.timeline.event_generate("<ButtonRelease-1>", x=80, y=5)
                self.assertIsNone(service.wait(OPEN["session"], 0)["action"])
            finally:
                window.root.destroy()

    def test_timeline_click_drag_and_cancel_without_moving_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefs = Path(tmp) / "prefs.json"
            window = captions.CaptionWindow(prefs)
            service = captions.Captions(window)
            try:
                command = dict(OPEN, position=30, duration=600, playing=False)
                service.apply(command)
                window.root.update()
                timeline = window.timeline
                pos = window.position
                width, inset = timeline.winfo_width(), window.px(5)
                target = (width // 3 - inset) / (width - 2 * inset) * 600
                timeline.event_generate("<ButtonPress-1>", x=0, y=5)
                timeline.event_generate("<B1-Motion>", x=width // 3, y=5)
                service.apply(dict(command, op="update", position=35))
                self.assertEqual(window.clock["text"], f"{captions.clock(target)} / 10:00")
                self.assertIsNone(service.wait(OPEN["session"], 0)["action"])
                timeline.event_generate("<ButtonRelease-1>", x=width // 3, y=5)
                self.assertEqual(service.wait(OPEN["session"], 0),
                                 {"active": True, "action": "seek", "position": target})
                for x, seconds in ((0, 0), (width - 1, 600)):
                    timeline.event_generate("<ButtonPress-1>", x=x, y=5)
                    timeline.event_generate("<ButtonRelease-1>", x=x, y=5)
                    self.assertEqual(service.wait(OPEN["session"], 0)["position"], seconds)
                timeline.event_generate("<ButtonPress-1>", x=10, y=5)
                service.apply(dict(command, session="b" * 32))
                timeline.event_generate("<B1-Motion>", x=80, y=5)
                timeline.event_generate("<ButtonRelease-1>", x=80, y=5)
                self.assertIsNone(service.wait("b" * 32, 0)["action"])
                self.assertEqual(window.position, pos)
                self.assertIsNone(window.drag)
                self.assertFalse(prefs.exists())
            finally:
                window.root.destroy()

    def test_all_controls_fit_one_row_and_send_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            window = captions.CaptionWindow(Path(tmp) / "prefs.json")
            service = captions.Captions(window)
            root = window.root
            try:
                service.apply(OPEN)
                buttons = [window.rewind, window.playback, window.forward]
                for playing in (True, False):
                    service.apply(dict(OPEN, op="update", playing=playing))
                    root.update()
                    bar = window.playback.master
                    self.assertEqual(len(bar.winfo_children()), 7)
                    self.assertLessEqual(bar.winfo_reqwidth(), bar.winfo_width())
                    for button in bar.winfo_children():
                        self.assertTrue(button.winfo_ismapped())
                        self.assertGreaterEqual(button.winfo_width(), button.winfo_reqwidth())
                    self.assertEqual([b.winfo_x() for b in buttons], sorted(b.winfo_x() for b in buttons))
                    for button in buttons:
                        button.invoke()
                    actions = [service.wait(OPEN["session"], 0)["action"] for _ in buttons]
                    self.assertEqual(actions, ["rewind", "pause" if playing else "play", "forward"])
            finally:
                root.destroy()

    def test_drag_during_sentence_change_and_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefs = Path(tmp) / "captions.json"
            window = captions.CaptionWindow(prefs)
            service = captions.Captions(window)
            root = window.root
            try:
                service.apply(OPEN)
                root.update()
                self.assertTrue(root.attributes("-topmost"))
                self.assertTrue(window.playback.winfo_ismapped())
                self.assertIn("暫停", window.playback["text"])
                window.playback.invoke()
                self.assertEqual(service.wait(OPEN["session"], 0)["action"], "pause")
                service.apply(dict(OPEN, op="update", playing=False))
                self.assertIn("播放", window.playback["text"])
                window.playback.invoke()
                self.assertEqual(service.wait(OPEN["session"], 0)["action"], "play")
                x, y = window.position
                window.line.event_generate("<Button-1>", x=5, y=5)
                window.line.event_generate("<B1-Motion>", x=85, y=-75)
                root.update()
                moved = (x + 80, y - 80)
                self.assertEqual(window.position, moved)
                service.apply(dict(OPEN, op="update", text=OPEN["text"] * 6))
                root.update()
                self.assertEqual(root.winfo_height(), root.winfo_reqheight())
                self.assertEqual(window.position, moved)
                window.line.event_generate("<ButtonRelease-1>", x=5, y=5)
                window.resize(2)
                window.close()
                root.update()
                self.assertFalse(root.winfo_ismapped())
                self.assertNotIn(OPEN["text"], prefs.read_text())
            finally:
                root.destroy()
            restored = captions.CaptionWindow(prefs)
            try:
                restored.show(OPEN["text"], True)
                self.assertEqual((restored.position, restored.size), (moved, 22))
                restored.reset()
                self.assertEqual(restored.position, (x, y))
            finally:
                restored.root.destroy()
