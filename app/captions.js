// 跟讀頁和擷取清單共用桌面字幕，只使用已有的逐字稿和音訊時間。
const DesktopCaptions = (() => {
  // 每個字對應固定的一句。沿用跟讀頁的字序，轉錄片段跨句時也能正確跳轉。
  function sentences(segments, starts) {
    const lines = [];
    let text = '', lastEnd = 0, first = 0;
    const finish = () => {
      if (!text) return;
      lines.fill(text, first);
      first = lines.length;
      text = '';
    };
    for (const seg of segments) {
      if (seg.p) finish();
      for (const word of seg.words || []) {
        starts?.push(word.s);
        const part = word.w.trim().replace(/\s+/g, ' ');
        if (!part) { lines.push(lines.at(-1) || ''); continue; }
        const joined = /^[,.:;!?…)}\]]|^['’](?:s|ve|d|m|re|ll|t)\b|^n['’]t\b/i.test(part);
        // 長句優先在逗號等位置換句，沒有標點時依停頓或長度分段。
        if (word.s - lastEnd > 1.5 || text.length + part.length >= 140 ||
            (text.length >= 75 && /[,;:—]$/.test(text))) finish();
        text += (text && !joined ? ' ' : '') + part.slice(0, 500);
        lines.push('');
        lastEnd = word.e;
        if (/[.?!…]["'”’)\]]*$/.test(part) && !/^(?:Mr|Mrs|Ms|Dr|Prof|e\.g|i\.e)\.$/i.test(part)) finish();
      }
    }
    finish();
    return lines;
  }

  function post(body, options) {
    return fetch('/api/captions', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body), ...options
    });
  }
  function close(session) {
    post({op: 'close', session}, {keepalive: true}).catch(() => {});
  }

  function attach(audio, button, status, segments, findIdx) {
    let lines, current, heartbeat, busy = false, revision = 0, trackDuration = 0;
    const reconnecting = I18n.t('桌面字幕連線中斷，正在自動重連…');   // 後面會拿來比對，要先翻好
    button.hidden = false;
    button.disabled = !segments;
    function reset() {
      clearInterval(heartbeat);
      current = null;
      if (status.textContent === reconnecting) status.textContent = '';
      button.classList.remove('on');
      button.setAttribute('aria-pressed', 'false');
    }
    function stop() {
      if (current) close(current.session);
      reset();
    }

    // 讓 Windows 按鈕直接喚醒背景分頁，不必等下一次換句或輪詢計時器。
    async function listen(state) {
      if (state.listening) return;
      state.listening = true;
      try {
        while (state === current) {
          const res = await post({op:'wait', session:state.session}, {signal:AbortSignal.timeout(18000)});
          if (!res.ok) return;
          const data = await res.json();
          if (state !== current) return;
          if (data.active === false) return reset();
          if (data.active !== true) return;
          // 背景分頁的計時器可能被節流。利用仍在收取按鍵的連線補送最新播放時間。
          if (!data.action && performance.now() - state.lastSync >= 10000) sync(true);
          if (data.action === 'rewind' || data.action === 'forward' || data.action === 'seek') {
            const target = data.action === 'seek' ? data.position :
              audio.currentTime + (data.action === 'rewind' ? -30 : 30);
            if (!Number.isFinite(target)) continue;
            audio.currentTime = Math.max(0, Math.min(duration() || Infinity, target));
            sync.onSeek?.();
            revision++;
            sync();
          }
          if (data.action === 'pause') audio.pause();
          if (data.action === 'play') {
            try {
              await audio.play();
              status.textContent = '';
            } catch {
              if (state === current) status.textContent = '瀏覽器限制背景播放，請在網頁按一次播放。';
            }
          }
        }
      } catch {
        // 連線短暫中斷時，由下一次成功的字幕同步重新連線。
      } finally {
        state.listening = false;
      }
    }

    function duration() {
      return Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : trackDuration;
    }

    function retry(state) {
      // 保留原本的 session，重試只送 update，避免把使用者關掉的浮窗重新打開。
      // 播放中由音訊事件觸發，暫停時由定期同步觸發。長時間斷線最多每 8 秒重試一次。
      state.delay = Math.min((state.delay || 250) * 2, 8000);
      state.retryAt = performance.now() + state.delay;
      if (state.delay >= 1000) status.textContent = reconnecting;
    }

    // 浮窗自行推算兩次同步間的時間。跳播即使沒換句也要校正，逐幀更新則不送出。
    async function sync(force = false) {
      if (!current || busy) return;
      const state = current;
      if (state.retryAt && performance.now() < state.retryAt) return;
      const text = lines[Math.max(0, findIdx(audio.currentTime))];
      const playing = !audio.paused && !audio.ended;
      const total = duration(), version = revision;
      const rate = playing && audio.readyState < 3 ? 0 : audio.playbackRate ?? 1;
      if (!force && !state.retryAt && text === state.text && playing === state.playing &&
          version === state.version && total === state.duration && rate === state.rate) return;
      const op = state.text === undefined ? 'open' : 'update';
      busy = true;
      try {
        const res = await post({op, session: state.session, text, playing,
          position: audio.currentTime, duration: total, rate}, {signal: AbortSignal.timeout(8000)});
        const data = await res.json();
        if (state !== current) {
          if (op === 'open' && data.active) close(state.session);
        } else if (!res.ok && op === 'update' && (res.status >= 500 || res.status === 408 || res.status === 429)) {
          retry(state);
        } else if (!res.ok) {
          status.textContent = data.error || '桌面字幕暫時無法使用。';
          reset();
        } else if (data.active === false) {
          reset(); // 浮窗已關閉，或另一個分頁接手。
        } else if (data.active !== true) {
          throw new Error('字幕回應不完整');
        } else {
          Object.assign(state, {text, playing, version, duration:total, rate, lastSync:performance.now(), retryAt:0, delay:0});
          if (status.textContent === reconnecting) status.textContent = '';
          listen(state);
        }
      } catch {
        if (state === current && op === 'update') {
          retry(state);
        } else if (state === current) {
          status.textContent = '無法連線到桌面字幕，請確認服務已啟動後再試。';
          stop();
        }
      } finally {
        busy = false;
        if (current && !current.retryAt) sync();
      }
    }

    // 清單沿用同一個播放器和浮窗。換集只替換時間軸，未完成的請求會在 finally 同步最新一句。
    sync.setTrack = (next, seconds = 0) => {
      trackDuration = Number.isFinite(seconds) && seconds > 0 ? seconds : 0;
      revision++;
      const starts = [];
      lines = sentences(next, starts);
      status.textContent = '';
      button.disabled = !lines[0];
      if (button.disabled) return stop();
      findIdx = t => {
        let lo = 0, hi = starts.length;
        while (lo < hi) {
          const mid = (lo + hi) >> 1;
          if (starts[mid] <= t) lo = mid + 1;
          else hi = mid;
        }
        return lo - 1;
      };
      return sync();
    };
    sync.stop = stop;
    button.onclick = () => {
      if (button.disabled) return;
      if (current) return stop();
      status.textContent = '';
      lines ??= sentences(segments);
      if (!lines[0]) {
        status.textContent = '目前沒有可顯示的英文逐字稿。';
        return;
      }
      const bytes = crypto.getRandomValues(new Uint8Array(16));
      current = {session: Array.from(bytes, n => n.toString(16).padStart(2, '0')).join('')};
      button.classList.add('on');
      button.setAttribute('aria-pressed', 'true');
      heartbeat = setInterval(() => sync(true), 2500);
      sync();
    };
    // 背景分頁的動畫可能被暫停，仍需用音訊事件同步。
    audio.addEventListener('seeked', () => { revision++; sync(); });
    for (const event of ['timeupdate', 'play', 'pause', 'seeking', 'playing', 'waiting', 'durationchange', 'ratechange', 'ended']) {
      audio.addEventListener(event, () => sync());
    }
    window.addEventListener('pagehide', stop);
    return sync;
  }
  return {attach};
})();
