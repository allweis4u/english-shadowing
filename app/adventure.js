// 單字冒險：AI 用收藏的單字寫一段互動故事，靠看懂情境做選擇。沒有分數，選錯只是走向比較荒謬的發展。
const Adventure = (() => {
  const genres = {mystery:'懸疑', comedy:'荒謬喜劇', scifi:'近未來科幻', mishap:'日常小災難'};
  const endings = {great:'漂亮收場', odd:'奇怪的結局', disaster:'華麗的災難'};
  const DEAL = 6;
  const states = {new:'還沒遇到', shaky:'還不熟', known:'熟了'};
  const results = {ok:'這次懂了', shaky:'還不熟', seen:'這次只是看到'};
  let timer, idea = '';   // 換字重畫時，寫到一半的題材要留著
  const shuffle = list => {
    const a = [...list];
    for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
    return a;
  };
  // 隔了幾天、想學但還不熟的字先抽，最多一半；其餘給新的字。看過就好的字最多一個，熟的和剛玩過的最後才補。
  function deal(words, n = DEAL) {
    const mixed = shuffle(words), want = w => w.want !== 'see';
    const back = mixed.filter(w => want(w) && w.due).slice(0, Math.ceil(n / 2));
    const once = mixed.filter(w => !want(w) && w.state === 'new').slice(0, 1);
    const fresh = mixed.filter(w => want(w) && w.state === 'new');
    return shuffle([...new Set([...back, ...once, ...fresh, ...mixed.filter(want), ...mixed])].slice(0, n));
  }
  const wantButton = w => `<button type="button" data-want="${esc(w.word)}" title="${w.want === 'see' ? '改成想學，之後會再出現' : '改成看過就好，不再追著你'}">${w.want === 'see' ? '看過就好' : w.want ? '想學' : '還沒分類'}</button>`;
  const back = '<div class="section"><h2>單字冒險</h2><a href="#games">← 遊戲室</a></div>';
  const marked = text => esc(text).replace(/\[\[([^\[\]|]+)\|([^\[\]|]+)\]\]/g, '<button type="button" class="adv-word" data-word="$2">$1</button>');
  const plain = text => esc(text).replace(/\[\[([^\[\]|]+)\|[^\[\]|]+\]\]/g, '$1');
  // 選「合理」的次數決定結局，不顯示幾分。
  const ending = picks => { const n = picks.filter(Boolean).length; return n >= 3 ? 'great' : n ? 'odd' : 'disaster'; };

  function load(id, story) {   // 讀到一半離開，回來接著看
    try {
      const saved = JSON.parse(localStorage['adventure-' + id]);
      const ok = Array.isArray(saved.picks) && saved.picks.length <= story.scenes.length && saved.picks.every(n => [0, 1, 2].includes(n));
      if (ok) return {picks:saved.picks, opened:Array.isArray(saved.opened) ? saved.opened : []};
    } catch { /* 沒有進度就從頭開始 */ }
    return {picks:[], opened:[]};
  }
  const save = (id, picks, opened) => { localStorage['adventure-' + id] = JSON.stringify({picks, opened}); };

  function home(my, d, chosen = deal(d.words), genre = pref('adventureGenre', 'comedy')) {
    clearTimeout(timer);
    if (my !== route) return;
    if (!genres[genre]) genre = 'comedy';
    const busy = d.job.state === 'running';
    if (d.words.length < 3) {
      $('view').innerHTML = `<div class="study adventure">${back}<div class="panel"><p>先在跟讀頁點選至少 3 個單字，就能用它們編故事。</p><a class="primary" href="#library">打開擷取清單</a></div></div>`;
      return;
    }
    $('view').innerHTML = `<div class="study adventure">${back}
      <p class="adv-intro">Claude 會用你收藏的單字寫一段四幕小故事，由你決定主角怎麼做。沒有分數，選錯只會更荒謬。</p>
      <div class="panel">
        <div${busy ? ' hidden' : ''}>
        <div class="round"><h2>想看什麼故事？</h2></div>
        <input id="advIdea" maxlength="120" value="${esc(idea)}" placeholder="自己出題，例如：我家的貓當上總統。空著就讓 Claude 想" aria-label="故事題材">
        <div class="adv-genres">${Object.entries(genres).map(([k, name]) => `<button type="button" data-genre="${k}" aria-pressed="${k === genre}">${name}</button>`).join('')}</div>
        <div class="round"><h2>這次抽到的字</h2><button type="button" id="advShuffle">換一批</button></div>
        <p class="adv-note">不想用的點一下就換掉。放不進故事的字，Claude 會自己略過。想學但還不熟的字，隔幾天會優先抽到。</p>
        <div class="adv-deal">${chosen.map(w => `<button type="button" data-swap="${esc(w.id)}" title="換掉這個字">${esc(w.word)} <span aria-hidden="true">×</span></button>`).join('')}</div></div>
        <button type="button" class="primary" id="advStart"${busy ? ' disabled' : ''}>${busy ? '故事編寫中…' : '開始編故事'}</button>
        <p id="feedback" role="status">${busy ? '大約一兩分鐘，可以先去做別的事，寫好會留在下面。' : d.job.state === 'error' ? esc(d.job.msg) : ''}</p>
        <small>每編一篇會使用一次 Claude 額度，看過的故事重玩不用。</small>
      </div>
      <div class="section"><h2>看過的故事</h2></div>
      <div class="records" id="advStories"></div>
      <details class="adv-sort"><summary>哪些字想學，哪些看過就好</summary>
        <p class="adv-note">編故事時 Claude 會順便依常不常用分類，分錯了點一下就能改。看過就好的字不會再追著你，收藏還在。</p>
        <div class="records" id="advWords"></div></details></div>`;
    $('advIdea').oninput = () => { idea = $('advIdea').value; };
    const page = Pager($('advStories'), 10, () => list());
    const list = () => { $('advStories').innerHTML = page.slice(d.stories).map(s => `<a href="#adventure/${s.id}"><b lang="en" data-content>${esc(s.title)}</b><span>${genres[s.genre]}</span><span lang="en">${esc(s.words.join(', '))}</span></a>`).join('')
      || '<div>還沒有故事。</div>'; };
    list();
    const sorted = [...d.words].sort((a, b) => (a.want === 'see') - (b.want === 'see') || a.word.localeCompare(b.word));
    const wordPage = Pager($('advWords'), 20, () => wordList());
    const wordList = () => {
      $('advWords').innerHTML = wordPage.slice(sorted).map(w => `<div><b lang="en" data-content>${esc(w.word)}</b><span data-content>${esc(w.zh)}</span><span>${w.want === 'see' ? '' : states[w.state]}</span>${wantButton(w)}</div>`).join('');
      wire(d.words, wordList);
    };
    wordList();
    for (const b of document.querySelectorAll('[data-genre]')) b.onclick = () => { localStorage.adventureGenre = b.dataset.genre; home(my, d, chosen, b.dataset.genre); };
    $('advShuffle').onclick = () => home(my, d, undefined, genre);
    for (const b of document.querySelectorAll('[data-swap]')) b.onclick = () => {
      const other = deal(d.words.filter(w => !chosen.includes(w)), 1)[0];
      const next = chosen.flatMap(w => w.id !== b.dataset.swap ? [w] : other ? [other] : []);
      if (next.length >= 3) home(my, d, next, genre);
    };
    $('advStart').onclick = async () => {
      $('advStart').disabled = true;
      try { d.job = await studyPost('adventures', {genre, idea, words:chosen.map(w => w.id)}); home(my, d, chosen, genre); }
      catch (e) { if (my === route) { $('feedback').textContent = e.message; $('advStart').disabled = false; } }
    };
    if (busy) watch(my, d, chosen, genre);
  }
  // 改分類或熟悉度：存好再重畫，畫面上的字跟著更新
  function wire(words, redraw) {
    const change = async (b, word, data, more) => {
      b.disabled = true;
      try { Object.assign(words.find(w => w.word === word), pickState(await studyPost('adventures/word', {word, ...data})), more); redraw(); }
      catch (e) { $('feedback').textContent = e.message; b.disabled = false; }
    };
    for (const b of document.querySelectorAll('[data-want]')) b.onclick = () =>
      change(b, b.dataset.want, {want:words.find(w => w.word === b.dataset.want).want === 'see' ? 'learn' : 'see'});
    for (const b of document.querySelectorAll('[data-known]')) b.onclick = () => {
      const known = b.dataset.to === '1';
      change(b, b.dataset.known, {known}, {said:known ? 'ok' : 'shaky'});
    };
  }
  const pickState = w => ({want:w.want, state:w.state, due:w.due});
  function watch(my, d, chosen, genre) {
    timer = setTimeout(async () => {
      let next;
      try { next = await getJSON('/api/adventures'); } catch { next = null; }   // 斷線就下一輪再問
      if (my !== route) return;
      if (!next || next.job.state === 'running') return watch(my, d, chosen, genre);
      if (next.job.state === 'done') idea = '';
      if (next.job.state === 'done') location.hash = 'adventure/' + next.job.id;
      else home(my, next, chosen, genre);
    }, 2500);
  }

  function play(my, story, review) {
    let {picks, opened} = load(story.id, story), shown = picks.length, card = '', finishing = false;
    const info = Object.fromEntries(story.words.map(w => [w.word.toLowerCase(), w]));
    // 選項每次打亂，但重畫時順序不能變
    const orders = story.scenes.map(() => shuffle([0, 1, 2]));
    const chose = n => story.scenes[n].choices[picks[n]];

    function meaning() {   // 點故事裡的字才看解釋，不點就猜
      const w = info[card];
      $('advCard').hidden = !w;
      if (w) $('advCard').innerHTML = `<b lang="en" data-content>${esc(w.word)}</b> <button type="button" id="advSay" title="唸出這個字">🔊</button>
        <span data-content>${esc(w.zh)}</span><small lang="en" data-content>${esc(w.en)}</small>`;
      if (w) $('advSay').onclick = () => say(w.word, $('advSay'));
    }
    async function finish() {   // 只有第一次的結果算數，伺服器會擋掉重玩的
      if (story.result || finishing) return;
      finishing = true;
      try {
        const done = await studyPost('adventures/finish', {id:story.id, picks, opened});
        story.result = done.result; story.words = done.words;
        if (my === route && shown === story.scenes.length) endWords();
      } catch (e) { if (my === route) $('feedback').textContent = e.message; }
      finishing = false;
    }
    function endWords() {
      $('advEnd').innerHTML = story.words.map(w => {
        const saved = review.vocab.find(v => v.id === w.id), ep = saved && review.episodes[saved.ep], r = w.said || story.result?.[w.word.toLowerCase()];
        const learn = w.want !== 'see', known = r === 'ok';
        return `<div><b lang="en" data-content>${esc(w.word)}</b><span data-content>${esc(w.zh)}</span>${r ? `<span class="adv-${r}">${results[r]}</span>` : ''}
          ${saved && learn && r ? `<button type="button" data-known="${esc(w.word)}" data-to="${known ? 0 : 1}">${known ? '還是不熟' : '其實我會'}</button>` : ''}${saved ? wantButton(w) : ''}
          ${saved?.clip && ep ? `<button type="button" data-clip="${esc(w.id)}">▶ 聽原句</button>` : ''}${ep ? `<a href="/ep/${esc(saved.ep)}?t=${Number(saved.t) || 0}">回到原文</a>` : ''}</div>`;
      }).join('');
      wire(story.words, endWords);
      for (const b of document.querySelectorAll('[data-clip]')) b.onclick = () => {
        const saved = review.vocab.find(v => v.id === b.dataset.clip);
        playClip(saved, review.episodes[saved.ep]);
      };
    }
    const endKind = () => ending(picks.map((_, n) => chose(n).good));
    async function sequel() {   // 同一批角色的下一集，字另外抽，還不熟的會跟著回來
      $('advNext').disabled = true;
      try {
        const d = await getJSON('/api/adventures');
        await studyPost('adventures', {genre:story.genre, words:deal(d.words).map(w => w.id), after:story.id, ending:endKind()});
        if (my === route) location.hash = 'adventure';
      } catch (e) { if (my === route) { $('feedback').textContent = e.message; $('advNext').disabled = false; } }
    }
    function finale() {
      const kind = endKind();
      return `<section class="panel adv-end"><h2>${endings[kind]}</h2><p lang="en" data-content>${marked(story.endings[kind])}</p>
        <div class="actions"><button type="button" class="primary" id="advNext" title="會使用一次 Claude 額度">看續集</button><button type="button" class="ghost" id="advAgain">換個選法再玩一次</button><a class="ghost" href="#adventure">編新的故事</a></div></section>
        <details class="adv-sort"><summary>故事裡用到你的字</summary><div class="records adv-words" id="advEnd"></div></details>`;
    }
    function paint(move) {
      stopAll();
      const now = shown < story.scenes.length ? story.scenes[shown] : null;
      $('view').innerHTML = `<div class="study adventure ${esc(story.genre)}">
        <div class="section"><a href="#adventure">← 單字冒險</a><a href="#games">遊戲室</a></div>
        <h2 class="adv-title" lang="en" data-content>${esc(story.title)}</h2>
        ${picks.slice(0, shown).map((_, n) => `<section class="adv-past" lang="en" data-content><p>${marked(story.scenes[n].text)}</p>
          <p class="adv-choice">› ${plain(chose(n).text)}</p><p>${marked(chose(n).outcome)}</p>
          ${story.scenes[n].why ? `<p class="adv-why" lang="zh-Hant">${esc(story.scenes[n].why)}</p>` : ''}</section>`).join('')}
        ${now ? `<section class="panel adv-now"><small>第 ${shown + 1} 幕，共 ${story.scenes.length} 幕</small><p lang="en" data-content>${marked(now.text)}</p>
          <div class="adv-choices">${orders[shown].map(i => `<button type="button" data-pick="${i}" lang="en" data-content>${plain(now.choices[i].text)}</button>`).join('')}</div></section>` : finale()}
        <p id="feedback" role="status"></p><aside id="advCard" aria-live="polite" hidden></aside></div>`;
      for (const b of document.querySelectorAll('.adv-word')) b.onclick = () => {
        card = card === b.dataset.word ? '' : b.dataset.word;
        if (card && !opened.includes(card)) { opened = [...opened, card]; save(story.id, picks, opened); }
        meaning();
      };
      for (const b of document.querySelectorAll('[data-pick]')) b.onclick = () => {
        picks = [...picks, Number(b.dataset.pick)]; shown = picks.length; card = '';
        save(story.id, picks, opened); paint(true);
      };
      if (!now) { endWords(); finish(); $('advNext').onclick = sequel; }
      if ($('advAgain')) $('advAgain').onclick = () => {
        picks = []; opened = []; shown = 0; card = ''; save(story.id, picks, opened);
        orders.forEach((_, n) => { orders[n] = shuffle([0, 1, 2]); });
        paint(false); window.scrollTo(0, 0);
      };
      // 從剛選的結果開始看，不要直接跳到下一題
      if (move) [...document.querySelectorAll('.adv-choice')].at(-1)?.scrollIntoView({block:'center', behavior:'smooth'});
    }
    paint(false);
  }

  async function open(my, id) {
    clearTimeout(timer);
    $('view').innerHTML = '<div class="empty">讀取中…</div>';
    if (!/^\d+$/.test(id || '')) {
      const d = await getJSON('/api/adventures');
      if (my === route) home(my, d);
      return;
    }
    const [story, review] = await Promise.all([getJSON('/api/adventures/' + id), getJSON('/api/review')]);
    if (my === route) play(my, story, review);
  }
  return {open, ending, deal};
})();
