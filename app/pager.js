/* 分頁：整份清單一次畫出來會愈來愈慢，所以一次只畫一頁。樣式也在這裡注入，顏色用頁面自己的變數。

   資料在手上時：
     const page = Pager(document.getElementById('list'), 30, draw);
     // draw() 裡：page.slice(篩選後的陣列) 回傳這一頁要畫的
     // 換篩選或排序時：page.reset()，再 draw()
*/
function Pager(list, size, onchange) {
  let at = 1;
  const nav = document.createElement('nav');
  nav.className = 'pager';
  nav.hidden = true;
  nav.setAttribute('aria-label', '分頁');
  list.after(nav);
  paint();

  function go(to) {
    at = to;
    onchange();
    // 換頁後把清單頂端捲回視野。不捲的話會停在上一頁的位置，看起來像沒反應。
    const top = list.getBoundingClientRect().top + window.scrollY - 70;
    window.scrollTo({ top: Math.max(0, top), behavior: 'smooth' });
  }

  function button(label, to, state) {
    const b = document.createElement('button');
    b.textContent = label;
    if (to === null) {                       // 省略號：佔個位子，不能按
      b.className = 'gap';
      b.disabled = true;
      b.tabIndex = -1;
      return b;
    }
    if (state === 'now') {
      b.className = 'now';
      b.disabled = true;
      b.setAttribute('aria-current', 'page');
    } else if (state === 'off') {
      b.disabled = true;
    } else {
      b.onclick = () => go(to);
    }
    return b;
  }

  function numbers(pages) {
    // 第一頁和最後一頁一定看得到，目前這頁前後各兩頁也是，中間斷掉的地方放省略號。
    const want = new Set([1, pages]);
    for (let n = at - 2; n <= at + 2; n++) if (n > 0 && n <= pages) want.add(n);
    const shown = [...want].sort((a, b) => a - b);
    return shown.flatMap((n, i) => [
      ...(i && n - shown[i - 1] > 1 ? [button('…', null)] : []),
      button(String(n), n, n === at ? 'now' : ''),
    ]);
  }

  function paint() {
    if (document.getElementById('pager-style')) return;
    const style = document.createElement('style');
    style.id = 'pager-style';
    style.textContent = `
.pager{display:flex;flex-wrap:wrap;gap:6px;justify-content:center;margin:20px 0 4px}
.pager button{font:inherit;color:var(--dim);background:var(--card);border:1px solid var(--line);border-radius:8px;
  padding:5px 11px;min-width:38px;cursor:pointer;font-variant-numeric:tabular-nums}
.pager button:hover:not(:disabled){color:var(--accent-ink,var(--ok,inherit));border-color:var(--accent,var(--ok,var(--line)))}
.pager button.now{color:var(--accent-ink,var(--ok,inherit));border-color:var(--accent,var(--ok,var(--line)));
  background:var(--accent-soft,var(--tint,var(--card)));font-weight:650;opacity:1}
.pager button.gap{border-color:transparent;background:none;min-width:0;padding:5px 2px;opacity:1}`;
    document.head.append(style);
  }

  const self = {
    size,
    get at() { return at; },
    reset() { at = 1; },
    from() { return (at - 1) * size; },
    show(index) {                 // 翻到第 index 筆（從 0 起算）所在的那頁，不捲動畫面
      const to = Math.floor(index / size) + 1;
      if (index >= 0 && to !== at) { at = to; onchange(); }
    },

    of(total) {
      const pages = Math.max(1, Math.ceil(total / size));
      if (at > pages) {           // 篩選後剩下的頁數變少了，退回最後一頁重畫
        at = pages;
        onchange();
        return (at - 1) * size;
      }
      nav.hidden = pages < 2;
      nav.replaceChildren(
        button('上一頁', at - 1, at === 1 ? 'off' : ''),
        ...numbers(pages),
        button('下一頁', at + 1, at === pages ? 'off' : ''));
      return (at - 1) * size;
    },

    slice(rows) {
      const from = self.of(rows.length);
      return rows.slice(from, from + size);
    },
  };
  return self;
}
