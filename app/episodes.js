// 擷取清單每集標題下方的「英文摘要 ▾」，和內文頁的浮動視窗。按了才請 AI 寫，寫好存起來，之後打開不再用額度。
const Brief = (() => {
  const opened = new Set(), data = {};
  let modal;
  const safe = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

  const clock = t => { t = Math.floor(t); const m = Math.floor(t / 60) % 60, s = String(t % 60).padStart(2, '0');
    return t >= 3600 ? `${Math.floor(t / 3600)}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`; };

  function body(id) {
    const d = data[id];
    if (!d || d.state === 'loading') return '<p class="brief-note">讀取中…</p>';
    if (d.state === 'running') return '<p class="brief-note">AI 正在讀完整集寫摘要…</p>';
    if (d.state === 'waiting') return (d.intro ? `<p lang="en">${safe(d.intro)}</p>` : '')
      + `<p class="brief-note">${d.intro ? '這是節目自己寫的簡介。' : '節目沒有提供簡介。'}音檔轉成文字後可以看完整摘要。</p>`;
    if (d.state === 'done') return (d.paragraphs || [d.overview]).map(p => `<p lang="en">${safe(p)}</p>`).join('')
      + '<h3 class="brief-points-title">重點</h3><ol class="brief-points">' + d.sections.map(s => `<li><div lang="en"><b>${safe(s.title)}</b> ${safe(s.text)}</div>${
        s.start === null ? '' : `<a href="/ep/${safe(id)}?t=${Number(s.start)}&play=1" title="從這裡開始聽">▶ ${clock(s.start)}</a>`}</li>`).join('') + '</ol>';
    return `<p class="brief-note bad">${safe(d.msg || '摘要讀取失敗。')} <button data-brief-retry="${safe(id)}">重試</button></p>`;
  }
  // ready：已經轉錄好。轉錄途中打開看的是節目簡介，完成後要重新來過才會換成摘要。
  function html(id, ready = true) {
    if (ready && data[id]?.state === 'waiting') { delete data[id]; opened.delete(id); }
    const open = opened.has(id);
    return `<div class="brief" data-brief-box="${safe(id)}"><button data-brief="${safe(id)}" aria-expanded="${open}">英文摘要 ${open ? '▴' : '▾'}</button>${
      open ? `<div class="brief-body">${body(id)}</div>` : ''}</div>`;
  }
  function paint(id) {
    for (const text of document.querySelectorAll(`[data-brief-text="${id}"]`)) text.innerHTML = body(id);
    for (const box of document.querySelectorAll(`[data-brief-box="${id}"]`)) {
      const focused = box.contains(document.activeElement);
      box.outerHTML = html(id, data[id]?.state !== 'waiting');
      if (focused) document.querySelector(`[data-brief="${id}"]`)?.focus();
    }
  }
  async function call(id, method) {
    const r = await fetch('/api/brief/' + encodeURIComponent(id), {method});
    const d = await r.json().catch(() => ({error:'英文服務重新啟動後才能使用摘要。'}));   // 舊服務沒有這個網址，回的不是 JSON
    if (!r.ok) throw new Error(d.error);
    return d;
  }
  async function load(id) {
    if (['loading', 'running'].includes(data[id]?.state)) return;
    data[id] = {state:'loading'};
    paint(id);
    try {
      let d = await call(id, 'GET');
      if (d.state === 'idle' || d.state === 'error') d = await call(id, 'POST');
      while (d.state === 'running') {
        data[id] = d;
        paint(id);
        await new Promise(done => setTimeout(done, 2000));
        d = await call(id, 'GET');
      }
      data[id] = d;
    } catch (err) {
      data[id] = {state:'error', msg:err.message};
    }
    paint(id);
  }
  document.addEventListener('click', event => {
    const retry = event.target.closest('button[data-brief-retry]');
    if (retry) return load(retry.dataset.briefRetry);
    const button = event.target.closest('button[data-brief]');
    if (!button) return;
    const id = button.dataset.brief;
    if (opened.delete(id)) return paint(id);
    opened.add(id);
    if (data[id] && data[id].state !== 'error') paint(id); else load(id);
  });
  // 內文頁：按鈕打開浮動視窗。沒寫過的，打開時才請 AI 寫。
  function reader(button, id, title, seek) {
    button.hidden = false;
    button.onclick = () => {
      modal = document.createElement('dialog');
      modal.className = 'grammar brief-dialog';
      modal.setAttribute('aria-label', '英文摘要');
      modal.innerHTML = `<div class="heading"><strong><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6"/></svg>英文摘要</strong><button aria-label="關閉">×</button></div>
        <div class="brief-page"><h2>${safe(title)}</h2><div class="brief-text" data-brief-text="${safe(id)}">${body(id)}</div></div>`;
      document.body.append(modal);
      modal.querySelector('button').onclick = () => modal.close();
      modal.onclose = () => { modal.remove(); button.focus(); };
      modal.onclick = event => {
        if (event.target === modal) return modal.close();
        const link = event.target.closest('a[href*="?t="]');
        if (!link || event.ctrlKey || event.metaKey || event.shiftKey) return;
        event.preventDefault();
        modal.close();
        seek(Number(new URL(link.href).searchParams.get('t')));
      };
      modal.showModal();
      if (!data[id] || data[id].state === 'error') load(id);
    };
  }
  return {html, reader};
})();

// 頻道、最新集數、擷取清單及跟讀頁共用單集評級與工作狀態。
const Episodes = (() => {
  const bands = {learn:'初級 A1–A2', npr:'中級 B1–B2', news:'進階 C1–C2'};
  const levels = ['A1','A2','B1','B2','C1','C2'];
  const stages = {queued:'排隊中',downloading:'下載音檔',transcribing:'音檔轉文字中'};
  const byId = id => document.getElementById(id);
  const escape = s => String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const gradeClass = level => ['learn','npr','news'][Math.floor(levels.indexOf(level)/2)] || '';
  const active = e => !!stages[e.state] || ['queued','running'].includes(e.difficulty?.state);
  const eligible = e => !active(e) && !e.pending && e.difficulty?.state !== 'done';
  const records = new Map();
  let channelRefresh, leaveChannel, timer, generation = 0;
  function reset() {
    clearTimeout(timer); timer=null;
    leaveChannel?.();
    leaveChannel=null;
    records.clear();
    generation++;
    channelRefresh = null;
    stopPreview();
  }
  function labels(show, source) {
    const matches = (show.levels||[]).filter(k=>Object.hasOwn(bands,k));
    const selected = matches.includes(source) ? [source] : matches;
    return selected.map(k=>`<span class="band ${k}">${bands[k]}</span>`).join(' ');
  }

  function details(e) {
    const d=e.difficulty;
    if (d?.state!=='done') return;
    const dialog=document.createElement('dialog');
    dialog.className='grammar rating-modal';
    dialog.setAttribute('aria-label','單集難度分析');
    dialog.innerHTML=`<div class="heading"><strong>單集難度 · Claude 估計</strong><button aria-label="關閉">×</button></div>
      <div class="grammar-body">
      <h2><span class="band ${gradeClass(d.level)}">${escape(d.level)}</span> ${escape(e.title)}</h2>
      <p data-content>${escape(d.summary)}</p>
      <div class="speed-stats"><span>全集平均 <b>${d.wpm}</b> 詞／分</span><span>扣除長停頓 <b>${d.speech_wpm}</b> 詞／分</span></div>
      <h3>語速與停頓</h3><p data-content>${escape(d.pace)}</p>
      <h3>字彙與片語</h3><p data-content>${escape(d.vocabulary)}</p>
      <h3>文法與句型</h3><p data-content>${escape(d.grammar)}</p>
      <small>全篇約 ${d.words.toLocaleString()} 個英文單字。${d.sampled?'長篇分段抽樣分析，語速仍按全片計算。':'以完整逐字稿分析。'}語速另排除首尾空白及超過 2 秒的停頓。CEFR 為聽力難度估計，可能受到逐字稿辨識誤差影響。</small></div>`;
    dialog.querySelector('button').onclick=()=>dialog.close();
    dialog.onclick=ev=>{if(ev.target===dialog) dialog.close();};
    dialog.onclose=()=>dialog.remove();
    document.body.append(dialog);
    dialog.showModal();
  }
  function rating(e) {
    const d=e.difficulty;
    if (!e.done || !d) return '';
    if (d.state==='done') return `<button class="rate-detail ${gradeClass(d.level)}" data-inspect="${e.id}" title="查看單集難度分析"><b>${escape(d.level)}</b> ${d.wpm} 詞／分 <span>分析 ›</span></button>`;
    if (e.pending || d.state==='queued'||d.state==='running') return `<span class="assessing">${d.state==='running'?'Claude 評級中':'等待評級'}</span>`;
    if (d.state==='error') return `<span class="rating-error">${escape(d.msg)}</span> <button class="rate-retry" data-prepare="${e.id}" data-analyze>重試評級</button>`;
    return `<button class="rate-retry" data-prepare="${e.id}" data-analyze>分析難度</button>`;
  }
  function progress(e) {
    const pct = Math.min(99, Math.floor((e.progress || 0) * 100));
    const unknown = e.state === 'queued' || (e.state === 'downloading' && !pct);
    if (e.state === 'queued' && e.localAudio) return {label:'等待音檔轉文字', pct:0};
    return {label:stages[e.state] + (unknown ? '' : ' ' + pct + '%'), pct};
  }
  // 音檔下載好就能聽，不必等轉錄。播放交給頁面上方的播放列，切換分頁也不會停。
  function listen(e) {
    return e.localAudio ? `<button class="lib-play" data-listen="${escape(e.id)}" data-title="${escape(e.title)}" data-duration="${Number(e.duration)||0}">${Episodes.listenLabel?.(e.id) || '播放'}</button>` : '';
  }
  function action(e) {
    if (e.done) return `<a href="/ep/${e.id}">開啟跟讀 →</a>`;
    if (e.pending) return '<span class="st">送出中…</span>';
    if (stages[e.state]) {
      const {label,pct}=progress(e);
      return `${listen(e)}<a class="capture-link" href="#library" title="查看擷取清單"><div class="st">${label} ↗</div><div class="prog"><i style="width:${pct}%"></i></div></a>`;
    }
    const failed=e.state==='error';
    return `${failed?`<div class="err">${escape(e.msg)}</div>${listen(e)}`:''}<button data-prepare="${e.id}" title="把英文音檔轉成英文逐字稿，不會翻譯成中文">${failed?'重試音檔轉文字':'音檔轉文字'}</button>`;
  }
  function remember(e) {
    records.set(e.id,e);
    if (active(e)) schedule();
  }
  function update(e) {
    const row=byId('ep-'+e.id);
    if (row) {
      row.querySelector('.act').innerHTML=action(e);
      row.querySelector('.rating').innerHTML=rating(e);
    }
    const reader=byId('episode-rating');
    if (reader) reader.innerHTML=rating(e);
  }
  async function request(ids,submit,analyze=false) {
    const url='/api/episodes';
    const res = submit ? await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids,analyze})})
                       : await fetch(url+'?ids='+ids.join(','));
    const data=await res.json();
    if(!res.ok) throw Error(data.error||'無法取得單集狀態。');
    return data;
  }
  function apply(data) {
    let changed=false;
    for(const [id,state] of Object.entries(data)) {
      const e=records.get(id);
      if (!e) continue;
      if(e.done!==state.done || e.difficulty?.state!==state.difficulty.state || active(e)!==active(state)) changed=true;
      Object.assign(e,{localAudio:''},state,{pending:false});
      update(e);
    }
    if(changed) channelRefresh?.();
  }
  function schedule() {
    if(timer) return;
    const current=generation;
    timer=setTimeout(async()=>{
      const ids=[...records.values()].filter(e=>active(e)&&!e.pending).map(e=>e.id);
      try {
        for(let i=0;i<ids.length;i+=40) {
          const data=await request(ids.slice(i,i+40),false);
          if(current!==generation) return;
          apply(data);
        }
      } catch(err) { console.warn('評級進度暫時無法更新',err); }
      finally {
        if(current===generation) {
          timer=null;
          if([...records.values()].some(active)) schedule();
        }
      }
    },1800);
  }
  async function prepare(list,analyze) {
    const batch=list.filter(eligible);
    if (!batch.length) return false;
    const current=generation;
    for(const e of batch) { e.pending=true; update(e); }
    try {
      const data=await request(batch.map(e=>e.id),true,analyze);
      if (batch.some(e=>!e.done)) window.dispatchEvent(new Event('transcriptionstart'));
      if(current!==generation) return false;
      apply(data);
      schedule();
      return true;
    } catch(err) {
      if(current!==generation) return false;
      for(const e of batch) {e.pending=false;update(e);}
      alert(err.message);
      return false;
    }
  }
  document.addEventListener('click',event=>{
    const btn=event.target.closest('button[data-inspect],button[data-prepare]');
    if (!btn) return;
    const e=records.get(btn.dataset.inspect||btn.dataset.prepare);
    if (!e) return;
    if(btn.dataset.inspect) details(e); else prepare([e],btn.hasAttribute('data-analyze'));
  });
  async function reader() {
    const badge=byId('episode-rating');
    if(!badge) return;
    const id=badge.dataset.ep, e={id,title:document.title,done:true,difficulty:{state:'idle'}};
    remember(e);
    try {
      const status=(await request([id],false))[id];
      Object.assign(e,status);
      if(active(e)) schedule();
    } catch { /* 可以手動重試 */ }
    update(e);
  }

  const preview = new Audio();
  let playing = '';
  const playIcon = '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true"><path d="M7 4L21 12L7 20Z"/></svg>';
  const pauseIcon = '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true"><path d="M6 4h4v16H6zm8 0h4v16h-4z"/></svg>';
  function previewButton(id) {
    const on=playing===id, label=on?'停止試聽':'試聽前 30 秒';
    return `<button type="button" class="preview${on?' sounding':''}" data-preview="${id}" title="${label}" aria-label="${label}">${on?pauseIcon:playIcon}</button>`;
  }
  function stopPreview() {
    if(!playing) return;
    const id=playing;
    playing='';
    preview.pause();
    preview.removeAttribute('src'); preview.load();
    const button=byId('ep-'+id)?.querySelector('.preview');
    if(button) button.outerHTML=previewButton(id);
  }
  preview.ontimeupdate=()=>{ if(preview.currentTime>=30) stopPreview(); };
  preview.onended=stopPreview;
  window.addEventListener('pagehide',stopPreview);
  function togglePreview(e) {
    const stop=playing===e.id;
    stopPreview();
    if(stop) return;
    byId('libraryAudio')?.pause();
    playing=e.id;
    byId('ep-'+playing).querySelector('.preview-note')?.remove();
    byId('ep-'+playing).querySelector('.preview').outerHTML=previewButton(playing);
    preview.src=e.done&&e.localAudio?e.localAudio:e.audio;
    preview.play().catch(()=>{
      if(playing!==e.id) return;
      stopPreview();
      const host=byId('ep-'+e.id)?.querySelector('.sample-btn');
      if(host && !host.querySelector('.preview-note')) host.insertAdjacentHTML('beforeend','<small class="preview-note">無法試聽</small>');
    });
  }

  function row(e,bulk,chosen) {
    const date=ChannelData.isToday(e.pub) ? '今天 '+ChannelData.time(e.pub)
      : new Date(e.pub).toLocaleDateString(I18n.locale,{timeZone:'Asia/Taipei'});
    const teaser=e.difficulty?.summary||e.intro;
    const duration=e.duration?fmtT(Math.round(e.duration)):'時長未知';
    const expand = teaser&&!bulk?' role="button" tabindex="0" aria-expanded="false"':'';
    const checkbox=bulk?`<input type="checkbox" data-select="${e.id}" aria-label="選擇 ${escape(e.title)}" ${eligible(e)?'':'disabled'} ${chosen.has(e.id)?'checked':''}>`:'';
    return `<article class="pick" id="ep-${e.id}">
      ${checkbox}<div class="sample-btn">${previewButton(e.id)}</div>
      <div class="pick-text"${expand}><div class="pick-title">${escape(e.title)}</div>
      ${teaser?`<div class="teaser" title="${escape(teaser)}">${escape(teaser)}</div>`:''}</div>
      <div class="pick-meta"><span class="length">${duration}</span><time>${date}</time></div>
      <div class="rating">${rating(e)}</div><div class="act">${action(e)}</div></article>`;
  }

  async function channel(my,id,source) {
    const view=byId('view');
    const current=generation;
    const isCurrent=()=>my===route&&current===generation;
    const url='/api/show/'+encodeURIComponent(id);
    const fromToday=source==='today';
    const back=fromToday?'#today':source==='updates'?'#channels/today':'#channels';
    view.innerHTML='<div class="empty">正在讀取頻道…</div>';
    try {
      const first=await getJSON(url);
      if(!isCurrent()) return;
      const {show}=first;
      let episodes=first.episodes;
      episodes.forEach(remember);
      const band=labels(show,source);
      const known=show.levels?.includes(source);
      const sorts=[...SORT_EP,['easy','難度由淺到深'],['slow','語速由慢到快']];
      const sort=sorts.some(x=>x[0]===localStorage.sortCh)?localStorage.sortCh:'new';
      view.innerHTML=`<div class="channel">
        <div class="channel-nav">
          <a class="back" href="${known?'#today':back}">← ${fromToday?'回首頁':known?'回推薦頻道':'回頻道列表'}</a>
          <div class="channel-check"><small id="channelChecked" role="status"></small><button id="refreshChannel">重新整理</button></div>
        </div>
        <div class="showhead"><img src="${escape(show.art)}" alt="" onerror="this.hidden=true">
          <div class="show-info"><div class="byline">${escape(show.author)} · 最近 <span id="channelCount"></span> 集</div>
          <h1>${escape(show.name)}</h1>
          <div class="recommended">頻道推薦 ${band||'<span>尚未分級</span>'}</div></div>
          <div class="coverage"><b id="graded"></b> 集已評級<small>手動分析時由 Claude 依逐字稿、語速和文法估計</small></div>
        </div>
        <div class="filters">
          <label class="find"><svg viewBox="0 0 24 24" width="19" height="19" stroke="currentColor" stroke-width="2" fill="none" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="M15 15l6 6"/></svg>
            <input type="search" id="topic" placeholder="搜尋集名或內容…" aria-label="搜尋集名或內容"></label>
          <select id="duration" aria-label="單集長度">${opts([['','全部時長'],['short','10 分鐘內'],['medium','10–30 分鐘'],['long','超過 30 分鐘']],'')}</select>
          <select id="difficulty" aria-label="單集難度">${opts([['','全部難度'],...levels.map(l=>[l,l]),['unknown','尚未評級']],'')}</select>
          <select id="sort" aria-label="排序">${opts(sorts,sort)}</select>
          <button id="bulkMode" aria-pressed="false">批次分析</button>
        </div>
        <div class="pick-tools"><div id="availability">
          <button data-filter="all">全部</button><button data-filter="today">今天</button><button data-filter="ready">可跟讀</button><button data-filter="todo">還沒有逐字稿</button>
        </div><span class="helper">按 ▶ 試聽 30 秒</span></div>
        <p class="helper">「音檔轉文字」會產生英文逐字稿，不會翻譯。要看中文，開啟跟讀後按「中英對照」。</p>
        <div id="bulkBar" hidden>
          <label><input type="checkbox" id="checkAll"> 全選篩選結果</label>
          <div><strong id="selectedCount"></strong><small>僅處理勾選的集數，逐字稿會交給 Claude 並使用帳號額度。</small></div>
          <button id="runBatch">開始分析</button>
        </div>
        <div id="list"></div></div>`;
      const chosen=new Set();
      let filter=fromToday||source==='updates'?'today':'all', visible=[], bulk=false;
      const toggle=byId('bulkMode'), all=byId('checkAll'), start=byId('runBatch');
      const search=byId('topic'), length=byId('duration'), level=byId('difficulty'), order=byId('sort');
      const list=byId('list');
      const page=Pager(list,20,()=>paint()), refilter=()=>{ page.reset(); paint(); };
      const refreshButton=byId('refreshChannel'), status=byId('channelChecked');
      const retryDelay=60000;
      let checkTimer, nextCheck, nextPaint, stale;
      const nextMidnight=now=>Date.parse(ChannelData.day(now)+'T00:00:00+08:00')+86400000;
      function checked(data) {
        const now=Date.now();
        stale=!data||data.stale;
        const at=stale?now:data.checkedAt??now;
        nextCheck=Math.min(at+(stale?retryDelay:ChannelData.ttl),nextMidnight(at));
        if(stale) {
          status.textContent=episodes.length?'檢查失敗，保留上次結果':'檢查失敗，請稍後重試';
          return;
        }
        status.textContent='上次檢查 '+ChannelData.time(at);
        ChannelData.rememberShow(data.show,data.episodes,at);
      }
      async function refresh(force) {
        if(refreshButton.disabled) return;
        clearTimeout(checkTimer);
        refreshButton.disabled=true;
        status.textContent='檢查中…';
        try {
          const data=await getJSON(url+(force?'?refresh=1':''));
          if(!isCurrent()) return;
          if(!data.stale) {
            episodes=data.episodes.map(e=>{
              const old=records.get(e.id);
              return old&&(old.pending||active(old))?old:e;
            });
            records.clear();
            episodes.forEach(remember);
          }
          checked(data);
          // 若伺服器與瀏覽器時鐘有落差，避免同一份過期資料觸發連續請求。
          if(nextCheck<=Date.now()) nextCheck=Date.now()+retryDelay;
        } catch {
          if(!isCurrent()) return;
          checked(null);
        }
        refreshButton.disabled=false;
        paint();
        watch();
      }
      function watch() {
        clearTimeout(checkTimer);
        if(!isCurrent()||document.hidden||refreshButton.disabled) return;
        const now=Date.now();
        if(now>=nextPaint) paint();
        if(filter==='today'&&now>=nextCheck) return refresh(false);
        const due=filter==='today'?Math.min(nextCheck,nextPaint):nextPaint;
        checkTimer=setTimeout(watch,Math.max(1,due-now));
      }
      function selectFilter(value) {
        filter=value;
        refilter();
        watch();
      }
      function batchInfo() {
        const available=visible.filter(eligible);
        const selected=episodes.filter(e=>chosen.has(e.id)&&eligible(e));
        all.disabled=!available.length;
        all.checked=!!available.length&&available.every(e=>chosen.has(e.id));
        all.indeterminate=!all.checked&&available.some(e=>chosen.has(e.id));
        const hidden=selected.filter(e=>!visible.includes(e)).length;
        byId('selectedCount').textContent=`已選 ${selected.length} 集，需下載並轉成文字 ${selected.filter(e=>!e.done).length} 集`+(hidden?`（含 ${hidden} 集不在目前篩選內）`:'');
        start.disabled=!selected.length;
      }
      function paint() {
        const query=search.value.toLowerCase().trim();
        const now=Date.now();
        nextPaint=nextMidnight(now);
        const published=episodes.filter(e=>{
          const at=Date.parse(e.pub);
          if(at>now) nextPaint=Math.min(nextPaint,at);
          return !Number.isFinite(at)||at<=now;
        });
        const matches=published.filter(e=>{
          if(query&&![e.title,e.intro,e.difficulty?.summary].some(t=>t?.toLowerCase().includes(query))) return false;
          if(length.value && (!e.duration || length.value!==(e.duration<=600?'short':e.duration<=1800?'medium':'long'))) return false;
          return !level.value || (e.difficulty?.level||'unknown')===level.value;
        });
        byId('channelCount').textContent=published.length;
        byId('graded').textContent=published.filter(e=>e.difficulty?.level).length+' / '+published.length;
        const today=matches.filter(e=>ChannelData.isToday(e.pub));
        const ready=matches.filter(e=>e.done).length;
        const names={all:'全部 '+matches.length,today:'今天 '+today.length,ready:'可跟讀 '+ready,todo:'還沒有逐字稿 '+(matches.length-ready)};
        byId('availability').querySelectorAll('button').forEach(b=>{
          b.textContent=names[b.dataset.filter];
          b.setAttribute('aria-pressed',String(b.dataset.filter===filter));
        });
        visible=filter==='today'?today:matches.filter(e=>filter==='all'||e.done===(filter==='ready'));
        if(order.value==='easy'||order.value==='slow'){
          const value=e=>order.value==='easy' ? (e.difficulty?.level?levels.indexOf(e.difficulty.level):9) : e.difficulty?.wpm||Infinity;
          visible.sort((a,b)=>value(a)-value(b));
        } else visible=sortEps(visible,order.value);
        const here=page.slice(visible);
        if(playing&&!here.some(e=>e.id===playing)) stopPreview();
        list.classList.toggle('batch',bulk);
        const empty=filter==='today'&&!query&&!level.value&&!length.value
          ? (stale?'暫時無法確認今天的更新。':'今天還沒有新集數。')+'<button id="clearFilters">查看全部</button>'
          : episodes.length?'目前沒有符合條件的集數。<button id="clearFilters">清除篩選</button>':'暫時讀取不到集數，請稍後重試。';
        list.innerHTML=here.map(e=>row(e,bulk,chosen)).join('')||`<div class="empty">${empty}</div>`;
        if(byId('clearFilters')) byId('clearFilters').onclick=()=>{
          search.value=level.value=length.value=''; selectFilter('all');
        };
        if(bulk) batchInfo();
      }
      channelRefresh=paint;
      search.oninput=length.onchange=level.onchange=refilter;
      order.onchange=()=>{ localStorage.sortCh=order.value; refilter(); };
      byId('availability').onclick=ev=>{
        if(ev.target.dataset.filter) selectFilter(ev.target.dataset.filter);
      };
      toggle.onclick=()=>{
        bulk=!bulk; chosen.clear();
        toggle.textContent=bulk?'取消選取':'批次分析';
        toggle.setAttribute('aria-pressed',String(bulk));
        byId('bulkBar').hidden=!bulk;
        paint();
      };
      all.onchange=()=>{
        for(const e of visible.filter(eligible)) {
          if(all.checked) chosen.add(e.id); else chosen.delete(e.id);
        }
        paint();
      };
      list.onchange=ev=>{
        const id=ev.target.dataset.select;
        if(!id) return;
        if(ev.target.checked) chosen.add(id); else chosen.delete(id);
        batchInfo();
      };
      start.onclick=async()=>{
        start.disabled=true;
        const todo=episodes.filter(e=>chosen.has(e.id)).sort((a,b)=>visible.indexOf(a)-visible.indexOf(b));
        if(await prepare(todo,true)) {if(bulk) toggle.click();}
        else if(isCurrent()) batchInfo();
      };
      list.onkeydown=ev=>{
        if(ev.target.matches('.pick-text[role=button]')&&['Enter',' '].includes(ev.key)){
          ev.preventDefault(); ev.target.click();
        }
      };
      list.onclick=ev=>{
        const btn=ev.target.closest('button[data-preview]');
        if(btn) return togglePreview(records.get(btn.dataset.preview));
        if(ev.target.closest('button,a,input')) return;
        const article=ev.target.closest('.pick');
        if(!article) return;
        if(bulk) article.querySelector('[data-select]')?.click();
        else if(article.querySelector('.teaser')) {
          article.querySelector('.pick-text').setAttribute('aria-expanded',String(article.classList.toggle('expanded')));
        }
      };
      refreshButton.onclick=()=>refresh(true);
      checked(first);
      paint();
      document.addEventListener('visibilitychange',watch);
      leaveChannel=()=>{
        clearTimeout(checkTimer);
        document.removeEventListener('visibilitychange',watch);
      };
      watch();
    } catch(e) {
      if(isCurrent()) view.innerHTML=`<a class="back" href="${back}">← ${fromToday?'回首頁':'回頻道列表'}</a><div class="empty">${escape(e.message)}</div>`;
    }
  }
  return {bands,labels,channel,reset,remember,action,listen,rating,reader,stopPreview,progress,
    retryTranscription:id=>request([id],true,false)};
})();
