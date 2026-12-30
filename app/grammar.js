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

// 切成句子。「All right.」這種短句單獨解析沒有東西可講，併進下一句。
function grammarSentences(text) {
  const parts = typeof Intl.Segmenter === 'function'
    ? Array.from(new Intl.Segmenter('en',{granularity:'sentence'}).segment(text), x=>x.segment.trim()).filter(Boolean)
    : [text];
  const out = [];
  let held = '';
  for (const part of parts) {
    const sentence = (held + ' ' + part).trim();
    if (sentence.split(/\s+/).length < 4) { held = sentence; continue; }
    out.push(sentence);
    held = '';
  }
  if (held) out.length ? out[out.length-1] += ' ' + held : out.push(held);
  return out;
}

// 逐句解析，好一句就先顯示一句。中途改看別段或關掉視窗，就不再送出後面的句子。
async function explainGrammar(body, text) {
  const run = body.grammarRun = {}, sentences = grammarSentences(text);
  const stopped = () => body.grammarRun !== run || !body.isConnected;
  function add(tag, value, content = false) {
    const el = document.createElement(tag);
    if (content) el.dataset.content = '';   // AI 寫的中文解說不跟著介面換語言
    el.textContent = value;
    body.append(el);
    return el;
  }
  body.replaceChildren();
  async function from(index) {
    for (let i = index; i < sentences.length; i++) {
      const quote = add('blockquote',sentences[i]);
      const pending = add('p',sentences.length>1 ? `正在分析第 ${i+1} 句，共 ${sentences.length} 句…` : '正在分析句型與用法…');
      pending.setAttribute('role','status');
      try {
        const d = await studyPost('grammar',{sentence:sentences[i]});
        if (stopped()) return;
        pending.remove();
        add('p',d.translation,true);
        for (const [title,k] of [['句子結構','structure'],['實用句型','pattern'],['用法提醒','tip'],['換個情境練習','example']]) {
          add('h3',title); add('p',d[k],true);
        }
        add('p',d.example_zh,true);
      } catch (e) {
        if (stopped()) return;
        pending.textContent = e.message;
        const retry = add('button','重新解析');
        retry.onclick = () => { quote.remove(); pending.remove(); retry.remove(); from(i); };
        return;
      }
    }
  }
  return from(0);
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
  explainGrammar(modal.querySelector('.grammar-body'), text);
}
