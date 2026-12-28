// 跟讀、複習和遊戲共用。只有按下解析才送出句子。
async function studyPost(path, data) {
  const res = await fetch('/api/' + path, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data), keepalive:true});
  const result = await res.json();
  if (!res.ok) throw Error(result.error || '無法儲存，請稍後重試。');
  return result;
}

function trackListening(media) {
  // 開啟跟讀頁時延續目前播放，直到另一個播放器真的開始播音。
  if (typeof BroadcastChannel !== 'undefined') {
    const channel = new BroadcastChannel('reader-playback');
    channel.onmessage = () => { if (!media.paused) media.pause(); };
    media.addEventListener('play', () => channel.postMessage('play'));
  }
  // 用實際經過的時間，跳轉進度不列入，倍速也不會放大時數。
  let since = null, accumulated = 0;
  function flush(stop) {
    const now = performance.now();
    if (since !== null) accumulated += (now - since) / 1000;
    since = stop ? null : now;
    if (accumulated < .25) return;
    const seconds = Math.min(120, accumulated);
    accumulated = 0;
    studyPost('activity', {seconds}).catch(() => { accumulated += seconds; });
  }
  media.addEventListener('playing', () => { since ??= performance.now(); });
  for (const event of ['pause','ended','waiting','seeking','error']) media.addEventListener(event, () => flush(true));
  setInterval(() => { if (since !== null) flush(media.paused); }, 10000);
  window.addEventListener('pagehide', () => flush(true));
}

function showGrammar(text) {
  const modal = document.createElement('dialog');
  modal.className = 'grammar';
  modal.setAttribute('aria-label','AI 文法解析');
  modal.innerHTML = '<div class="heading"><strong>AI 文法解析 · Claude</strong><button aria-label="關閉">×</button></div><div class="grammar-body"></div>';
  document.body.append(modal);
  modal.querySelector('button').onclick = () => modal.close();
  modal.onclose = () => modal.remove();
  modal.onclick = e => { if (e.target === modal) modal.close(); };
  modal.showModal();
  const body = modal.querySelector('.grammar-body');
  function add(tag, value, content = false) {
    const el = document.createElement(tag);
    if (content) el.dataset.content = '';   // AI 寫的中文解說不跟著介面換語言
    el.textContent = value;
    body.append(el);
    return el;
  }
  const sentences = typeof Intl.Segmenter === 'function'
    ? Array.from(new Intl.Segmenter('en',{granularity:'sentence'}).segment(text), x=>x.segment.trim()).filter(Boolean)
    : [text];
  function choose() {
    body.replaceChildren();
    add('h3','選一句交給 Claude 解析');
    for (const sentence of sentences) add('button',sentence).onclick = () => analyze(sentence);
  }
  async function analyze(sentence) {
    body.replaceChildren();
    if (sentences.length>1) add('button','← 改選其他句子').onclick=choose;
    add('blockquote',sentence);
    const pending = add('p','正在分析句型與用法…');
    pending.setAttribute('role','status');
    try {
      const d = await studyPost('grammar',{sentence});
      if (!pending.isConnected) return;
      pending.remove();
      add('p',d.translation,true);
      for (const [title,k] of [['句子結構','structure'],['實用句型','pattern'],['用法提醒','tip'],['換個情境練習','example']]) {
        add('h3',title); add('p',d[k],true);
      }
      add('p',d.example_zh,true);
    } catch (e) {
      if (!pending.isConnected) return;
      pending.textContent = e.message;
      add('button','重新解析').onclick = () => analyze(sentence);
    }
  }
  if (sentences.length === 1) analyze(sentences[0]); else choose();
}
