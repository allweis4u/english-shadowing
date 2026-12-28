"""本機跟讀字幕。Docker 只驗證請求，視窗由 Windows 轉接程式管理。"""
import json
import queue
import re
import sys
import threading
import time
from collections import deque
from concurrent.futures import Future


def check_request(data):
    if (not isinstance(data, dict) or data.get("op") not in ("open", "update", "close", "wait")
            or not isinstance(data.get("session"), str)
            or not re.fullmatch(r"[a-f0-9]{32}", data["session"])):
        raise ValueError("桌面字幕請求格式錯誤。")
    cmd = {"op": data["op"], "session": data["session"]}
    if cmd["op"] in ("open", "update"):
        text = data.get("text")
        if (not isinstance(text, str) or not text.strip() or len(text) > 500
                or re.search(r"[\x00\ud800-\udfff]", text) or type(data.get("playing")) is not bool):
            raise ValueError("字幕內容或播放狀態有誤。")
        cmd.update(text=" ".join(text.split()), playing=data["playing"])
        for key in ("position", "duration", "rate"):
            if key in data:
                value = data[key]
                limit = 16 if key == "rate" else sys.float_info.max
                if type(value) not in (int, float) or not 0 <= value <= limit:
                    raise ValueError("字幕播放時間或速度有誤。")
                cmd[key] = value
    return cmd


class Captions:
    """在 Tk 主執行緒依序處理指令。只有 open 可取得視窗控制權。"""
    def __init__(self, window):
        self.window = window
        window.on_close = self.close
        window.on_playback = self.playback
        self.pending = queue.Queue(maxsize=32)
        self.controls = threading.Condition()
        self.actions = deque(maxlen=32)
        self.enabled = set()
        self.session = self.last = None
        self.duration = 0
        self.expires = 0

    def submit(self, command):
        reply = Future()
        self.pending.put_nowait((command, reply))
        try:
            return reply.result(timeout=3)
        finally:
            reply.cancel()

    def wait(self, session, timeout=10):
        """只讓 HTTP 執行緒等待按鍵，Tk 仍可即時更新字幕。"""
        with self.controls:
            self.controls.wait_for(lambda: self.session != session or self.actions, timeout)
            if self.session != session:
                return {"active": False, "action": None}
            action, position = self.actions.popleft() if self.actions else (None, None)
            if action == "seek":
                return {"active": True, "action": action, "position": position}
            return {"active": True, "action": action}

    def playback(self, action=None, position=None):
        with self.controls:
            if not self.session:
                return
            if action is None:
                # 播放／暫停依網頁確認的狀態去重。每一次快轉、倒退則分別執行。
                action = "pause" if self.last[1] else "play"
                if (action, None) in self.actions:
                    return
            if action == "seek" and (position is None or not 0 <= position <= self.duration):
                return
            if action in self.enabled and len(self.actions) < self.actions.maxlen:
                self.actions.append((action, position))
                self.controls.notify()

    def close(self):
        with self.controls:
            self.session = self.last = None
            self.actions.clear()
            self.enabled.clear()
            self.controls.notify_all()
        self.window.hide()

    def apply(self, cmd):
        if cmd["op"] != "open" and self.session != cmd["session"]:
            return False
        if cmd["op"] == "close":
            self.close()
            return False
        state = (cmd["text"], cmd["playing"])
        duration = cmd.get("duration", 0)
        new_track = self.session != cmd["session"] or duration != self.duration
        enabled = {"rewind", "forward", "pause" if cmd["playing"] else "play"}
        if duration:
            enabled.add("seek")
        rate = cmd.get("rate", 1) if cmd["playing"] and "position" in cmd else 0
        self.window.set_time(cmd.get("position", 0), duration, rate, new_track)
        if state != self.last:
            self.window.show(*state)
        with self.controls:
            if self.session != cmd["session"]:
                self.actions.clear()
                self.controls.notify_all()
            elif self.enabled != enabled or new_track:
                # 保留有效指令，換集時捨棄對上一集的跳播。
                self.actions = deque((item for item in self.actions if item[0] in enabled
                                      and not (new_track and item[0] == "seek")), maxlen=self.actions.maxlen)
            self.enabled = enabled
            self.last = state
            self.duration = duration
            self.session = cmd["session"]
        # 暫停後瀏覽器可能將背景分頁的計時器限制為每分鐘一次。
        self.expires = time.monotonic() + 90
        return True

    def poll(self):
        while not self.pending.empty():
            cmd, reply = self.pending.get_nowait()
            if not reply.set_running_or_notify_cancel():
                continue
            try:
                reply.set_result(self.apply(cmd))
            except Exception as e:
                reply.set_exception(e)
        if self.session and time.monotonic() >= self.expires:
            self.close()
        elif self.session:
            self.window.draw_time()
        self.window.root.after(40 if self.session else 150, self.poll)


def work_area(x, y):
    """游標所在或最近的螢幕，排除工作列。座標可為負數。"""
    import ctypes as c
    from ctypes import wintypes as w

    class MonitorInfo(c.Structure):
        _fields_ = [("size", w.DWORD), ("screen", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]

    api = c.windll.user32
    api.MonitorFromPoint.argtypes = (w.POINT, w.DWORD)
    api.MonitorFromPoint.restype = w.HANDLE
    info = MonitorInfo(c.sizeof(MonitorInfo))
    monitor = api.MonitorFromPoint(w.POINT(x, y), 2)
    if not api.GetMonitorInfoW(w.HANDLE(monitor), c.byref(info)):
        raise c.WinError()
    r = info.work
    return r.left, r.top, r.right, r.bottom


def fit(area, anchor, width, height, margin):
    left, top, right, bottom = area
    x, y = anchor or (left + margin, bottom - margin)
    return max(left, min(x, right - width)), max(top, min(y, bottom) - height)


def clock(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


class CaptionWindow:
    def __init__(self, settings):
        import ctypes as c
        import tkinter as tk

        self.settings = settings
        self.anchor = self.drag = None
        self.size = 20
        try:
            prefs = json.loads(settings.read_text(encoding="utf-8"))
            x, y, size = prefs["x"], prefs["bottom"], prefs["size"]
            if all(type(n) is int and abs(n) < 100000 for n in (x, y, size)):
                self.size = max(16, min(size, 32))
                self.anchor = (x, y)
        except (OSError, ValueError, KeyError, TypeError):
            pass

        api = c.windll.user32
        api.SetProcessDPIAware()
        root = self.root = tk.Tk()
        root.withdraw()
        # 浮窗跟著 Windows 的顯示語言，不跟網頁：它在瀏覽器外面，同時可能開著兩種語言的分頁
        chinese = c.windll.kernel32.GetUserDefaultUILanguage() & 0x3ff == 4
        self.play, self.pause = ("▶  播放", "Ⅱ  暫停") if chinese else ("▶  Play", "Ⅱ  Pause")
        seconds = "秒" if chinese else "s"
        root.title("跟讀桌面字幕" if chinese else "Desktop captions")
        root.overrideredirect(True)
        root.attributes("-topmost", True, "-toolwindow", True, "-alpha", 0.96)
        root.configure(bg="#19191f", highlightbackground="#45454f", highlightthickness=1)
        self.scale = root.winfo_fpixels("1i") / 96
        p = self.px
        bar = tk.Frame(root, bg=root["bg"])
        bar.pack(fill="x", padx=p(10), pady=(p(5), 0))

        def control(text, action=None):
            btn = tk.Button(bar, text=text, cursor="hand2", font=("Microsoft JhengHei UI", -p(13), "bold"),
                            bd=0, relief="flat", padx=p(9), pady=p(4), bg="#2b2b34", fg="#e8e8ed",
                            activebackground="#ffe39a", activeforeground="#19191f",
                            command=lambda: self.on_playback(action))
            btn.pack(side="left", padx=p(2))
            return btn

        self.rewind = control(f"−30 {seconds}", "rewind")
        self.playback = control(self.play)
        self.forward = control(f"+30 {seconds}", "forward")
        self.line = tk.Label(root, bg=root["bg"], fg="#fafafc", anchor="w", justify="left",
                             wraplength=p(414), padx=0, pady=0)
        self.line.pack(fill="x", padx=p(16), pady=(p(3), p(2)))
        footer = tk.Frame(root, bg=root["bg"])
        footer.pack(fill="x", padx=p(16), pady=(0, p(6)))
        self.clock = tk.Label(footer, bg=root["bg"], fg="#c7c7d2", font=("Consolas", -p(12)),
                              padx=0, pady=0, anchor="e", width=13)
        self.clock.pack(side="right", padx=(p(6), 0))
        self.timeline = tk.Canvas(footer, height=p(22), width=1, bd=0, highlightthickness=0, bg=root["bg"])
        self.timeline.pack(side="left", fill="x", expand=True)
        self.track = self.timeline.create_line(0, 0, 0, 0, fill="#484852", width=p(3), capstyle="round")
        self.played = self.timeline.create_line(0, 0, 0, 0, fill="#f5c542", width=p(3), capstyle="round")
        self.thumb = self.timeline.create_oval(0, 0, 0, 0, fill="#f5c542", outline="")
        self.offset = self.duration = self.rate = self.synced = 0
        self.scrub = self.drawn = None
        self.timeline.bind("<Configure>", lambda event: self.draw_time())
        self.timeline.bind("<ButtonPress-1>", self.preview_seek)
        self.timeline.bind("<B1-Motion>", lambda event: self.preview_seek(event) if self.scrub is not None else None)
        self.timeline.bind("<ButtonRelease-1>", self.finish_seek)
        for symbol, action in (("×", self.close), ("↙", self.reset),
                               ("+", lambda: self.resize(2)), ("−", lambda: self.resize(-2))):
            btn = tk.Label(bar, text=symbol, bg=root["bg"], fg="#c7c7d2", cursor="hand2",
                           width=2, bd=0, font=("Segoe UI Symbol", -p(18)))
            btn.pack(side="right", padx=p(2))
            btn.bind("<Button-1>", lambda e, fn=action: fn())
            btn.bind("<Enter>", lambda e: e.widget.configure(bg="#383841", fg="#ffffff"))
            btn.bind("<Leave>", lambda e: e.widget.configure(bg=root["bg"], fg="#c7c7d2"))
        for widget in (bar, self.line):
            widget.configure(cursor="fleur")
            widget.bind("<ButtonPress-1>", self.start_drag)
            widget.bind("<B1-Motion>", self.move)
            widget.bind("<ButtonRelease-1>", self.drop)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.update_idletasks()
        # WS_EX_NOACTIVATE 避免字幕出現時搶走目前程式的鍵盤焦點。
        api.GetAncestor.restype = c.c_void_p
        hwnd = c.c_void_p(api.GetAncestor(c.c_void_p(root.winfo_id()), 2))
        api.SetWindowLongW(hwnd, -20, api.GetWindowLongW(hwnd, -20) | 0x08000000)

    def px(self, n):
        return round(n * self.scale)

    def save(self):
        x, bottom = self.position
        data = {"x": x, "bottom": bottom, "size": self.size}
        try:
            self.settings.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            print("無法儲存桌面字幕位置。", flush=True)

    def place(self, point=None):
        # 以左下角為錨點，換行時向上延伸，不會被工作列遮住。
        anchor_pixel = (self.anchor[0], self.anchor[1] - 1) if self.anchor else (0, 0)
        area = work_area(*(point or anchor_pixel))
        width = min(self.px(448), area[2] - area[0])
        # 只有滑鼠移動可沿用尺寸。拖曳途中也可能剛好換句。
        if point is None or width != self.root.winfo_width():
            self.line.configure(wraplength=width - self.px(34),
                                font=("Segoe UI Semibold", -self.px(self.size)))
            self.root.update_idletasks()
        height = self.root.winfo_reqheight()
        x, y = fit(area, self.anchor, width, height, self.px(20))
        self.position = (x, y + height)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def set_time(self, position, duration, rate, new_track):
        if new_track:
            self.scrub = None
            self.timeline.configure(cursor="hand2" if duration else "arrow")
            self.clock.configure(width=max(13, len(clock(duration)) * 2 + 3))
        self.offset, self.duration, self.rate = position, duration, rate
        self.synced = time.monotonic()
        self.draw_time()

    def draw_time(self):
        # 兩次網頁回報之間只推進時間條，拖曳預覽期間保留游標指向的時間。
        seconds = self.scrub
        if seconds is None:
            seconds = self.offset + (time.monotonic() - self.synced) * self.rate
        if self.duration:
            seconds = min(seconds, self.duration)
        width = self.timeline.winfo_width()
        radius, y = self.px(5), self.px(11)
        fraction = seconds / self.duration if self.duration else 0
        x = radius + round(max(0, width - 2 * radius) * fraction)
        stamp = (width, x, int(seconds), self.duration)
        if stamp == self.drawn:
            return
        self.drawn = stamp
        total = clock(self.duration) if self.duration else "--:--"
        self.clock.configure(text=f"{clock(seconds)} / {total}")
        self.timeline.coords(self.track, radius, y, width - radius, y)
        self.timeline.coords(self.played, radius, y, x, y)
        self.timeline.coords(self.thumb, x - radius, y - radius, x + radius, y + radius)
        for item in (self.played, self.thumb):
            self.timeline.itemconfigure(item, state="normal" if self.duration else "hidden")

    def preview_seek(self, event):
        if not self.duration:
            return
        inset = self.px(5)
        width = max(1, self.timeline.winfo_width() - 2 * inset)
        self.scrub = max(0, min(1, (event.x - inset) / width)) * self.duration
        self.draw_time()

    def finish_seek(self, event):
        if self.scrub is None:
            return
        self.preview_seek(event)
        self.offset, self.scrub = self.scrub, None
        self.synced = time.monotonic()
        self.on_playback("seek", self.offset)

    def show(self, text, playing):
        self.playback.configure(text=self.pause if playing else self.play,
                                bg="#35353e" if playing else "#f5c542",
                                fg="#f5c542" if playing else "#19191f")
        self.line.configure(text=text)
        self.place()
        if self.root.state() == "withdrawn":
            self.root.deiconify()

    def hide(self):
        self.root.withdraw()
        self.line.configure(text="")
        self.drag = self.scrub = None

    def close(self):
        self.on_close()

    def start_drag(self, event):
        x, bottom = self.position
        self.drag = (event.x_root - x, event.y_root - bottom)

    def move(self, event):
        if self.drag:
            self.anchor = (event.x_root - self.drag[0], event.y_root - self.drag[1])
            self.place((event.x_root, event.y_root))

    def drop(self, event):
        if self.drag:
            self.drag = None
            self.anchor = self.position
            self.save()

    def resize(self, delta):
        self.size = max(16, min(32, self.size + delta))
        self.place()
        self.save()

    def reset(self):
        self.anchor = None
        self.place()
        self.save()


def create(settings):
    if sys.platform != "win32":
        return None
    try:
        window = CaptionWindow(settings)
    except Exception as e:
        print("桌面字幕無法初始化", type(e).__name__, flush=True)
        return None
    captions = Captions(window)
    captions.poll()
    return captions
