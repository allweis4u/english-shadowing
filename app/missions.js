// 每關只保留這個分頁的對話。切換站內頁面時，尚未回來的回答仍屬於原關卡。
const MissionGame = (() => {
  const sessions = new Map();
  let speaking = null;
  const synth = window.speechSynthesis;
  function voice() {
    return synth?.getVoices().find(v => v.localService && /^en\b/i.test(v.lang));
  }
  function stopVoice() {
    if (!speaking) return;
    speaking.button.setAttribute('aria-pressed','false');
    speaking = null;
    synth.cancel();
  }
  function listen(button) {
    const current = speaking?.button === button;
    stopVoice();
    const local = voice();
    if (current || !local) return;
    const line = new SpeechSynthesisUtterance(button.previousElementSibling.textContent);
    line.voice = local;
    line.lang = local.lang;
    line.rate = .92;
    line.onend = line.onerror = () => {
      if (speaking?.line !== line) return;
      button.setAttribute('aria-pressed','false');
      speaking = null;
    };
    $('libraryAudio')?.pause();
    speaking = {button,line};
    button.setAttribute('aria-pressed','true');
    synth.speak(line);
  }
  window.addEventListener('hashchange', stopVoice);
  window.addEventListener('pagehide', stopVoice);
  synth?.addEventListener('voiceschanged', () => {
    const log = $('missionLog');
    if (log) log.classList.toggle('can-read', !!voice());
  });
  const limit = 12;
  const key = id => 'dialogue-v1-' + id;
  const validGoals = values => Array.isArray(values) && values.length === 3 && values.every(v => typeof v === 'boolean');
  function game(id) {
    if (sessions.has(id)) return sessions.get(id);
    const state = {turns:[], draft:'', pending:false, error:''};
    try {
      const saved = JSON.parse(sessionStorage.getItem(key(id)));
      if (Array.isArray(saved?.turns) && saved.turns.length <= limit &&
          saved.turns.every(t => t && [t.user,t.reply,t.tip].every(v => typeof v==='string') && validGoals(t.achieved))) {
        state.turns = saved.turns;
        if (typeof saved.draft === 'string') state.draft = saved.draft;
      }
    } catch { /* 瀏覽器限制暫存時，仍可在當前頁遊玩。 */ }
    sessions.set(id, state);
    return state;
  }
  function save(id, {turns,draft}) {
    try { sessionStorage.setItem(key(id), JSON.stringify({turns,draft})); } catch {}
  }
  const cleared = state => state.turns.at(-1)?.achieved.every(Boolean);
  const scene = {
    cafe:`<path d="M43 43h44v9q0 23-22 23T43 52z" fill="currentColor"/>
      <path d="M87 48h4a9 9 0 0 1 0 18h-7M38 79h58M56 35c-9-8 7-10 0-18m17 18c-9-8 7-10 0-18" stroke="currentColor" stroke-width="4"/>
      <path d="M56 54q4-5 9 0 5-5 9 0 3 4-9 12-12-8-9-12" fill="#20222b"/>`,
    train:`<path d="M44 66 34 82m51-16 10 16m-54-7h47" stroke="currentColor" stroke-width="4"/>
      <rect x="38" y="15" width="54" height="53" rx="11" fill="currentColor"/>
      <path d="M59 22h12" stroke="#20222b" stroke-width="3"/><rect x="44" y="29" width="42" height="20" rx="4" fill="#20222b"/>
      <path d="M65 30v18" stroke="currentColor" stroke-width="3"/><circle cx="50" cy="58" r="4" fill="#20222b"/><circle cx="80" cy="58" r="4" fill="#20222b"/>`,
    mystery:`<g transform="rotate(-11 62 46)"><rect x="38" y="15" width="45" height="60" rx="5" fill="currentColor"/>
      <path d="M47 16v58m8-46h18m-18 8h11" stroke="#20222b" stroke-width="3"/></g>
      <path d="M84 63 102 81" stroke="#20222b" stroke-width="14"/><path d="M84 63 102 81" stroke="currentColor" stroke-width="8"/>
      <circle cx="75" cy="54" r="19" stroke="#20222b" stroke-width="7" fill="#20222b"/><circle cx="75" cy="54" r="16" stroke="currentColor" stroke-width="4"/>
      <path d="M67 54q1-7 8-8" stroke="#fafafa" stroke-width="3"/>`,
    deal:`<g stroke="currentColor" stroke-width="4"><circle cx="35" cy="61" r="16"/><circle cx="98" cy="61" r="16"/>
      <path d="M35 61 52 38h34L64 61H35m29 0L48 27m-8 0h17m41 34L81 21h12q8 0 5 7"/></g><circle cx="64" cy="61" r="5" fill="currentColor"/>`
  };
  function illustration(id) {
    return `<svg class="scene" aria-hidden="true" viewBox="0 0 132 96" fill="none" stroke-linecap="round" stroke-linejoin="round">
      <circle cx="66" cy="47" r="45" fill="currentColor" opacity=".09"/>
      <path d="M19 21v10m-5-5h10m88 11v6m-3-3h6" stroke="currentColor" stroke-width="2" opacity=".6"/>
      <ellipse cx="66" cy="84" rx="42" ry="4" fill="currentColor" opacity=".18"/>${scene[id] || ''}</svg>`;
  }

  function gallery(list, completed) {
    const passed = m => completed.includes(m.id) || cleared(game(m.id));
    $('view').innerHTML = `<div class="study missions">
      <div class="section"><h2>AI 對話任務</h2><a href="#games">← 遊戲室</a></div>
      <div class="mission-intro">選一個情境，用英文和 AI 交談，在 ${limit} 回合內完成三個目標。<span>已通關 ${list.filter(passed).length} / ${list.length}</span></div>
      <div class="mission-grid">${list.map(m => {
        const state = game(m.id), n = state.turns.length;
        const action = state.pending || (n && !cleared(state) && n < limit) ? '繼續對話' : n ? '查看結果' : '開始任務';
        return `<a class="mission-card panel ${esc(m.id)}" href="#mission/${esc(m.id)}">
          <div><span class="mission-level">${esc(m.level)}</span> <small lang="en">${esc(m.role)}</small>
          <h3>${esc(m.title)}</h3><p>${esc(m.brief)}</p>
          <strong>${action} →</strong>${passed(m) ? '<span class="mission-pass">✓ 已通關</span>' : ''}</div>
          ${illustration(m.id)}</a>`;
      }).join('')}</div>
      <p class="mission-note">開啟關卡和查看提示不會使用額度。每次送出會透過 Claude Code 傳送本局對話，請用虛構資料。</p>
    </div>`;
  }

  async function send(m, state) {
    const message = state.draft.trim();
    if (!message || state.pending || cleared(state) || state.turns.length >= limit) return;
    if (!/[a-z]/i.test(message)) {
      state.error = '試著用英文回覆，也可以先看句型提示。';
      state.paint(true);
      return;
    }
    state.pending = true;
    state.error = '';
    save(m.id, state);
    state.paint(false);
    try {
      const history = state.turns.map(({user,reply}) => ({user,reply}));
      const data = await studyPost('mission', {id:m.id, history, message});
      if (!validGoals(data.achieved) || data.complete !== data.achieved.every(Boolean) ||
          ![data.reply,data.tip].every(s => typeof s === 'string' && s.trim())) {
        throw Error('AI 回覆不完整，請再試一次。');
      }
      state.turns.push({user:message, reply:data.reply, tip:data.tip, achieved:data.achieved});
      state.draft = '';
      save(m.id, state);
    } catch (e) {
      state.error = e instanceof TypeError ? '連線中斷，內容已保留，請稍後再送出。' : e.message;
    } finally {
      state.pending = false;
      state.paint(true);
    }
  }

  function play(my, list, m) {
    const state = game(m.id);
    const next = list[list.indexOf(m)+1];
    state.paint = focus => {
      if (my !== route) return;
      const {turns, pending, draft, error} = state;
      const achieved = turns.at(-1)?.achieved || m.goals.map(() => false);
      const done = cleared(state), ended = done || turns.length >= limit;
      const score = achieved.filter(Boolean).length;
      const user = text => `<div class="mission-user" lang="en">${esc(text)}</div>`;
      stopVoice();
      const ai = text => `<div class="mission-line"><div class="mission-ai" lang="en">${esc(text)}</div>
        <button type="button" aria-pressed="false" aria-label="朗讀或停止這句英文" title="朗讀這句英文（本機語音）">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M3 9h4l5-4v14l-5-4H3zM16 9a5 5 0 010 6m3-9a9 9 0 010 12"/></svg>
        </button></div>`;
      $('view').innerHTML = `<div class="study missions ${esc(m.id)}">
        <div class="section"><a href="#mission">← 全部任務</a><a href="#games">遊戲室</a></div>
        <div class="mission-play">
          <aside class="panel mission-brief">
            <div class="mission-title"><div><span class="mission-level">${esc(m.level)}</span><h2>${esc(m.title)}</h2></div>${illustration(m.id)}</div>
            <p>${esc(m.brief)}</p>
            <div class="round"><b>任務目標</b><span id="goalCount" role="status">${score} / ${m.goals.length}</span></div>
            <ol>${m.goals.map((g,i) => `<li class="${achieved[i]?'met':''}"><span aria-label="${achieved[i]?'已完成':'待完成'}">${achieved[i]?'✓':i+1}</span>${esc(g)}</li>`).join('')}</ol>
          </aside>
          <section class="panel mission-chat" aria-label="英文對話">
            <div class="mission-header"><strong lang="en">${esc(m.role)} <small>AI</small></strong>
            <small>回合 ${turns.length + Number(pending)} / ${limit}</small>
            ${!ended && turns.length ? '<button id="restartMission" '+(pending?'disabled':'')+'>重新開始</button>' : ''}</div>
            <div id="missionLog" role="log" aria-label="對話紀錄" tabindex="0">
              ${ai(m.opening)}
              ${turns.map((t,i) => user(t.user) + ai(t.reply) +
                `<details ${ended && i===turns.length-1?'open':''}><summary>用語建議</summary><span data-content>${esc(t.tip)}</span></details>`).join('')}
              ${pending ? user(draft) + '<div class="mission-wait" role="status">AI 正在回覆…</div>' : ''}
            </div>
            ${ended ? `<div class="mission-result" role="status">
              <strong>${done?'✓ 任務完成！':'回合結束'} </strong>
              <span>${done?`用 ${turns.length} 回合達成全部目標`:`完成 ${score} / 3 個目標，再試一次吧。`}</span>
              <div><button id="restartMission">再玩一次</button>
              <a class="primary" href="${done && next?'#mission/'+esc(next.id):'#mission'}">${done && next?'下一關 →':'選其他任務'}</a></div>
            </div>` : `<form id="missionForm">
              <details class="mission-hint"><summary>句型提示</summary><span lang="en">${esc(m.hints[achieved.indexOf(false)])}</span></details>
              ${error ? `<p role="alert">${esc(error)}</p>` : ''}
              <div><textarea id="missionInput" aria-label="用英文回覆" lang="en" rows="2" maxlength="400"
                placeholder="用英文回覆…" ${pending?'disabled':''}></textarea>
              <button class="primary" type="submit" disabled>送出</button></div>
              <small>送出會使用 Claude 額度，請勿提供個資。<span>Enter 送出，Shift + Enter 換行</span></small>
            </form>`}
          </section>
        </div>
      </div>`;
      const log = $('missionLog');
      log.classList.toggle('can-read', !!voice());
      log.onclick = event => {
        const button = event.target.closest('.mission-line button');
        if (button) listen(button);
      };
      log.scrollTop = log.scrollHeight;
      if ($('restartMission')) $('restartMission').onclick = () => {
        if (state.pending || (!ended && !confirm('重新開始會清除這一局的對話，確定要重來嗎？'))) return;
        state.turns = [];
        state.error = state.draft = '';
        save(m.id, state);
        state.paint(true);
      };
      if (focus) {
        document.querySelector('.mission-result, #missionForm').scrollIntoView({block:'nearest'});
      }
      if (ended || pending) return;
      const form = $('missionForm'), input = $('missionInput');
      input.value = draft;
      input.oninput = () => {
        state.draft = input.value;
        form.querySelector('button').disabled = !input.value.trim();
      };
      input.oninput();
      input.onkeydown = e => {
        if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
          e.preventDefault();
          form.requestSubmit();
        }
      };
      form.onsubmit = e => { e.preventDefault(); send(m,state); };
      if (focus) input.focus({preventScroll:true});
    };
    state.paint(false);
  }
  async function open(my, id, completed) {
    const list = await getJSON('/api/missions');
    if (my !== route) return;
    const m = list.find(item => item.id === id);
    if (m) play(my, list, m);
    else gallery(list, completed);
  }
  return {open};
})();
