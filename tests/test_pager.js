// node --test tests/test_pager.js
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const source = readFileSync(require.resolve('../app/pager.js'), 'utf8');

function fixture(size, rows) {
  const element = () => ({setAttribute(k, v) { this[k] = v; }, replaceChildren(...c) { this.children = c; }, getBoundingClientRect: () => ({top: 0})});
  const state = {rows, draws: 0}, list = {...element(), after(nav) { state.nav = nav; }};
  const Pager = vm.runInNewContext(source + '\nPager', {window: {scrollY: 0, scrollTo() {}},
    document: {createElement: element, getElementById: () => ({})}});
  const draw = () => { state.draws++; state.shown = page.slice(state.rows); };
  const page = Pager(list, size, draw);
  state.press = text => state.nav.children.find(b => b.textContent === text).onclick();
  return {state, page, draw};
}
const count = n => Array.from({length: n}, (_, i) => i);

test('超過一頁才出現頁碼，可以往前往後翻', () => {
  const {state, draw} = fixture(20, count(20));
  draw();
  assert.equal(state.nav.hidden, true);
  state.rows = count(45); draw();
  assert.equal(state.nav.hidden, false);
  assert.deepEqual([...state.shown], count(20));
  state.press('下一頁'); state.press('3');
  assert.deepEqual([...state.shown], [40, 41, 42, 43, 44]);
  state.press('上一頁');
  assert.equal(state.shown[0], 20);
});

test('最後一頁刪到沒有項目時退回前一頁，換條件回到第一頁', () => {
  const {state, page, draw} = fixture(20, count(21));
  draw(); state.press('下一頁');
  state.rows = count(20); draw();
  assert.equal(page.at, 1);
  assert.equal(state.shown.length, 20);
  state.rows = count(60); draw(); state.press('3');
  page.reset(); draw();
  assert.equal(state.shown[0], 0);
});

test('連播到別頁的項目會翻過去，已在同一頁或找不到就不重畫', () => {
  const {state, page, draw} = fixture(30, count(90));
  draw(); page.show(65);
  assert.equal(state.shown[0], 60);
  const draws = state.draws;
  page.show(70); page.show(-1);
  assert.equal(state.draws, draws);
});
