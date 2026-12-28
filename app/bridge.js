// AI 轉接程式在 Windows 上，網頁在 Docker 裡，不能直接開它。按鈕走 english-bridge: 連結，
// 由 tools/bridge_button.ps1 登記一次，內容固定，只會啟動那一支程式。
(() => {
  const bar = document.createElement('div');
  bar.id = 'bridgeBar';
  bar.hidden = true;
  bar.setAttribute('role', 'status');
  const text = document.createElement('span'), start = document.createElement('a');
  start.href = 'english-bridge:start';
  start.textContent = '啟動';
  bar.append(text, start);
  document.body.append(bar);
  const windows = /Windows/.test(navigator.userAgent);
  let timer, tries = 0;

  function show(message, button) {
    text.textContent = message;
    start.hidden = !button;
    bar.hidden = false;
  }
  async function check() {
    clearTimeout(timer);
    let state;
    try {
      const res = await fetch('/api/bridge');
      state = res.ok ? (await res.json()).state : 'unused';
    } catch { state = 'unknown'; }   // 網站本身連不上，不能說是轉接程式的問題
    if (state === 'down') {
      if (tries > 0 && --tries) show('正在啟動 AI 功能…', false);
      else if (bar.dataset.asked) show('還沒啟動成功。第一次使用請先執行 english\\tools\\bridge_button.ps1，只要一次。', true);
      else show(windows ? 'AI 功能沒有啟動，翻譯、文法和字幕暫時不能用。' : 'AI 功能沒有啟動，請到電腦上開啟這個網頁啟動。', windows);
    } else if (state !== 'unknown') {
      bar.hidden = true;
      tries = 0;
      delete bar.dataset.asked;
    }
    if (!document.hidden) timer = setTimeout(check, tries ? 1000 : 30000);
  }
  start.onclick = () => {
    tries = 15;
    bar.dataset.asked = '1';
    show('正在啟動 AI 功能…', false);
    clearTimeout(timer);
    timer = setTimeout(check, 1000);
  };
  document.addEventListener('visibilitychange', () => { document.hidden ? clearTimeout(timer) : check(); });
  check();
})();
