// The queue follows the visible order, even after the list view has been replaced.
function libraryNeighbor(queue, current, mode, direction = 1, automatic = false) {
  if (automatic && mode === 'stop') return null;
  if (automatic && mode === 'one') return current;
  if (!queue.length) return null;
  const index = queue.findIndex(e => e.id === current?.id);
  const next = index === -1 ? (direction > 0 ? 0 : queue.length - 1) : index + direction;
  return queue[next] || (mode === 'loop' ? queue[(next + queue.length) % queue.length] : null);
}

const LibraryPlayer = (() => {
  const dock = $('libraryPlayer'), audio = $('libraryAudio'), mode = $('afterPlay');
  const seek = $('libSeek'), speed = $('libSpeed'), cc = $('libCaptions'), toggle = $('libToggle');
  const captions = DesktopCaptions.attach(audio, cc, $('libCaptionStatus'));
  const icons = {
    play:'M7 4v16l13-8z', pause:'M6 4h4v16H6zM14 4h4v16h-4z',
    prev:'M5 5h2v14H5zM19 5v14L8 12z', next:'M17 5h2v14h-2zM5 5v14l11-7z'
  };
  const icon = name => '<svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="'+icons[name]+'"/></svg>';
  let queue = [], current, pending, wantPlay = false, ready = false, started = false;
  let inLibrary = false, savedPos = 0, query = '';
  trackListening(audio);
  $('libPrev').innerHTML = icon('prev');
  $('libNext').innerHTML = icon('next');
  if (['stop','next','loop','one'].includes(localStorage.libraryEnd)) mode.value = localStorage.libraryEnd;
  mode.onchange = () => { localStorage.libraryEnd = mode.value; renderControls(); };
  speed.onchange = () => { audio.defaultPlaybackRate = audio.playbackRate = Number(speed.value); };

  function time() {
    const total = ready && Number.isFinite(audio.duration) ? audio.duration : current?.duration || 0;
    const pos = ready ? audio.currentTime : current?.pos || 0;
    seek.max = total || 1;
    seek.value = pos;
    seek.style.setProperty('--played', (total ? Math.min(100, 100 * pos / total) : 0) + '%');
    $('libTime').textContent = fmtT(pos) + ' / ' + fmtT(total);
  }

  function neighbor(direction) {
    const target = libraryNeighbor(queue, current, mode.value, direction);
    return target?.id === current?.id ? null : target;
  }

  function renderControls() {
    const playing = pending ? wantPlay : ready && !audio.paused;
    const action = playing ? '暫停' : '播放';
    toggle.innerHTML = icon(playing ? 'pause' : 'play');
    toggle.setAttribute('aria-label', action);
    toggle.title = action;
    toggle.disabled = !current;
    seek.disabled = !ready;
    $('libPrev').disabled = !neighbor(-1);
    $('libNext').disabled = !neighbor(1);
    $('libTitle').textContent = current?.title || '從清單選一集播放';
    $('libTitle').title = current?.title || '';
    $('libState').textContent = pending ? '載入中' : playing ? '播放中' : audio.ended && ready ? '已播完' : started ? '已暫停' : '準備播放';
    dock.classList.toggle('playing', !!playing);
    // 還在轉文字的集數也是正式播放，按鈕一樣在播放和暫停之間切換
    for (const button of document.querySelectorAll('[data-listen]')) {
      button.innerHTML = Episodes.listenLabel(button.dataset.listen);
      button.setAttribute('aria-label', button.textContent + ' ' + button.dataset.title);
    }
    if (inLibrary) for (const button of document.querySelectorAll('[data-lib-play]')) {
      const selected = current?.id === button.dataset.libPlay;
      const pause = selected && playing;
      const label = pause ? '暫停' : '播放';
      button.innerHTML = icon(pause ? 'pause' : 'play') + label;
      button.setAttribute('aria-label', label + ' ' + button.closest('.ep').querySelector('.title').textContent);
      button.closest('.ep').classList.toggle('selected-ep', selected && started);
    }
    time();
  }

  Episodes.listenLabel = id => {
    const pause = current?.id === id && (pending ? wantPlay : ready && !audio.paused);
    return icon(pause ? 'pause' : 'play') + (pause ? '暫停' : '播放');
  };

  function save(force = false) {
    if (!ready || !started || !current || audio.readyState < 1) return;
    const pos = Math.round(audio.currentTime * 10) / 10;
    if (pos < 0 || Math.abs(pos - savedPos) < (force ? .05 : 5)) return;
    savedPos = current.pos = pos;
    current.listened = new Date().toISOString();
    localStorage['pos-' + current.id] = pos;
    fetch('/api/progress/' + current.id, {method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({pos}),keepalive:true}).catch(()=>{});
    const bar = inLibrary && $('ep-'+current.id)?.querySelector('.lp');
    if (bar) bar.outerHTML = progHTML(current);
  }

  function fail(note) {
    pending = null;
    ready = wantPlay = false;
    audio.pause();
    captions.setTrack([]);
    $('libError').textContent = note;
    renderControls();
  }

  async function play() {
    $('libError').textContent = '';
    try { await audio.play(); }
    catch (err) {
      if (err.name === 'NotAllowedError') $('libError').textContent = '請按播放鍵繼續。';
      else if (err.name !== 'AbortError') fail('音檔無法播放，請檢查後再試。');
    }
  }

  async function select(e, autoplay, restart = false) {
    if (!e) return;
    save(true);
    pending?.abort();
    const request = pending = new AbortController();
    ready = false;
    audio.pause();
    current = e;
    started = wantPlay = autoplay;
    dock.hidden = false;
    $('libError').textContent = '';
    renderControls();
    try {
      const res = await fetch('/api/playback/'+e.id, {signal:request.signal});
      const data = await res.json();
      if (pending !== request) return;
      if (!res.ok) throw Error(data.error || '無法讀取音檔。');
      audio.preload = data.audio.startsWith('/audio/') ? 'metadata' : 'none';
      audio.src = data.audio;
      savedPos = !restart && e.pos && e.pos < e.duration * .97 ? e.pos : 0;
      audio.currentTime = savedPos;
      audio.playbackRate = Number(speed.value);
      captions.setTrack(data.segments, e.duration);
      pending = null;
      ready = true;
      renderControls();
      if (wantPlay) play();
    } catch (err) {
      if (pending === request) fail(err.message);
    }
  }

  function togglePlayback() {
    if (pending) {
      wantPlay = !wantPlay;
      started = wantPlay;
      renderControls();
    } else if (!ready) select(current,true);
    else if (audio.paused) play();
    else audio.pause();
  }

  toggle.onclick = togglePlayback;
  $('libPrev').onclick = () => select(neighbor(-1),true);
  $('libNext').onclick = () => select(neighbor(1),true);
  // 尚未按過播放時也能先在浮窗定位。自動預載本身不算收聽。
  captions.onSeek = () => {
    if (!ready) return;
    started = true;
    renderControls();
  };
  seek.oninput = () => {
    if (!ready) return;
    started = true;
    audio.currentTime = Number(seek.value);
  };
  audio.onplay = () => {
    started = true;
    stopAll();
    Episodes.stopPreview();
    renderControls();
  };
  audio.onpause = () => { save(true); renderControls(); };
  audio.onloadedmetadata = time;
  audio.ontimeupdate = () => { time(); save(); };
  audio.onseeked = () => { time(); save(true); };
  audio.onerror = () => { if (ready) fail('無法播放這一集，請確認音檔是否存在。'); };
  audio.onended = () => {
    if (!ready || !audio.ended) return;
    save(true);
    const next = libraryNeighbor(queue,current,mode.value,1,true);
    if (next?.id === current.id) { audio.currentTime = 0; play(); }
    else if (next) select(next,true,true);
    else renderControls();
  };

  function clear() {
    save(true);
    pending?.abort();
    pending = current = null;
    ready = started = wantPlay = false;
    captions.setTrack([]);
    audio.pause();
    audio.removeAttribute('src');
    audio.load();
    $('libError').textContent = '';
    dock.hidden = true;
  }
  $('libClose').onclick = clear;
  window.addEventListener('pagehide', () => { save(true); audio.pause(); });
  document.addEventListener('visibilitychange', () => { if (document.hidden) save(true); });
  document.addEventListener('click', event => {
    const early = event.target.closest('button[data-listen]');
    if (early) {
      const {listen:id, title, duration} = early.dataset;
      if (current?.id === id) togglePlayback();
      else select({id, title, duration:Number(duration), pos:Number(localStorage['pos-'+id]) || 0, early:true},true);
      return;
    }
    const row = event.target.closest('button[data-lib-play]');
    if (row) {
      const e = queue.find(e=>e.id===row.dataset.libPlay);
      if (e && current?.id === e.id) togglePlayback();
      else select(e,true);
      return;
    }
    // 正在播放這一集時，進入跟讀頁後從同一個位置接著播。
    const a = event.target.closest('a[href^="/ep/"]');
    if (!a || audio.paused || event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const url = new URL(a.href);
    if (url.pathname !== '/ep/'+current?.id || url.searchParams.has('t')) return;
    url.searchParams.set('t',audio.currentTime.toFixed(1));
    url.searchParams.set('play','1');
    event.preventDefault();
    location.href = url.href;
  });

  function setList(episodes, filter) {
    queue = episodes;
    query = filter;
    const match = queue.find(e => e.id === current?.id);
    if (match) {
      // 先聽的那集轉錄好了：播放不中斷，只補上字幕。
      if (current.early) fetch('/api/playback/'+match.id).then(r => r.json()).then(data => {
        if (current?.id === match.id && ready) captions.setTrack(data.segments || [], match.duration);
      }).catch(()=>{});
      current = match;
    }
    if (!started && !match) {
      if (queue.length) return select(queue[0],false);
      clear();
    }
    renderControls();
  }
  function route(tab) {
    inLibrary = tab === 'library';
    if (!inLibrary && current && !started && cc.getAttribute('aria-pressed') !== 'true') clear();
  }
  return {setList, route, get query() { return query; }};
})();

// 轉錄工作屬於本機服務。離開清單後仍更新導覽列，只有工作完成時才重讀可播放集數。
const CaptureQueue = (() => {
  let jobs = [], timer, version = 0;
  const rendered = new WeakMap();
  const running = job => job.state !== 'error';
  function row(job) {
    const title = esc(job.title || '未命名集數');
    const failed = !running(job);
    const {label, pct} = failed ? {label:'音檔轉文字失敗'} : Episodes.progress(job);
    const progress = failed || job.state === 'queued' ? '' :
      `<progress aria-label="${title} ${label}" max="100" ${!pct && job.state === 'downloading' ? '' : 'value="'+pct+'"'}></progress>`;
    return `<article class="capture-job${failed ? ' failed' : ''}">
      <div><strong>${title}</strong><small>${esc(job.show)}</small>${Brief.html(job.id, false)}</div>
      <div class="lib-actions">${Episodes.listen(job)}<button class="lib-del"
        data-cancel-job="${esc(job.id)}">${failed ? '移除' : '取消'}</button><div class="capture-state">${label}${failed ? `<button data-retry-job="${esc(job.id)}" title="把英文音檔轉成英文逐字稿，不會翻譯成中文">重試音檔轉文字</button>` : ''}</div></div>
      ${progress}</article>`;
  }
  function paint(error = '') {
    const badge = $('captureBadge'), active = jobs.filter(running);
    badge.hidden = !jobs.length;
    if (jobs.length) {
      const job = active[0];
      badge.textContent = !job ? '!' : job.state === 'transcribing' ? Episodes.progress(job).pct + '%' : active.length;
      badge.title = job ? `擷取中 ${active.length} 集 · ${Episodes.progress(job).label}` : '有音檔轉文字失敗的集數';
    }
    const panel = $('captureJobs');
    if (!panel) return;
    panel.hidden = !jobs.length && !error;
    const html = panel.hidden ? '' : `<h2>擷取進度</h2>${error ? '<div role="status">'+esc(error)+'</div>' : ''}${jobs.map(row).join('')}`;
    if (rendered.get(panel) !== html) {
      panel.innerHTML = html;
      rendered.set(panel, html);
    }
    panel.onclick = async event => {
      const cancel = event.target.closest('[data-cancel-job]');
      if (cancel && !cancel.disabled && cancel.dataset.cancelJob) {
        // 長的集數要轉很久，按錯就得從頭來，所以先問；失敗的那種已經停了，移除不用問。
        const job = jobs.find(item => item.id === cancel.dataset.cancelJob);
        if (job && running(job) && !confirm(`確定要取消「${job.title || '未命名集數'}」嗎？\n\n`
            + `已下載的音檔和目前的轉文字進度都會丟掉，要重新開始。`)) return;
        cancel.disabled = true;
        try {
          const r = await fetch('/api/transcription/' + encodeURIComponent(cancel.dataset.cancelJob), {method: 'DELETE'});
          if (!r.ok) throw new Error();
          await refresh();   // 轉錄中的要等它自己收尾，下一輪輪詢才會從清單消失
        } catch {
          cancel.disabled = false;
          paint('取消失敗，請稍後再試。');
        }
        return;
      }
      const button = event.target.closest('[data-retry-job]');
      if (!button || button.disabled) return;
      button.disabled = true;
      try {
        await Episodes.retryTranscription(button.dataset.retryJob);
        await refresh();
      } catch {
        paint('重試失敗，請稍後再試。');
      } finally {
        button.disabled = false;
      }
    };
  }
  async function refresh() {
    const request = ++version;
    clearTimeout(timer);
    try {
      const next = await getJSON('/api/transcriptions');
      if (request !== version) return;
      const ids = new Set(next.map(job => job.id));
      const completed = jobs.some(job => !ids.has(job.id));
      jobs = next;
      paint();
      if (completed) CaptureQueue.onComplete?.();
    } catch {
      if (request === version) paint('暫時無法更新擷取進度，正在重新連線。');
    } finally {
      if (request === version && (jobs.some(running) || $('captureJobs'))) {
        timer = setTimeout(refresh, jobs.some(running) ? 1600 : 8000);
      }
    }
  }
  return {refresh, onComplete:null};
})();
