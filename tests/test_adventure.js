// node --test tests/test_adventure.js
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const source = readFileSync(require.resolve('../app/adventure.js'), 'utf8');

const scene = n => ({text:`Scene ${n} has a [[hangar|hangars]].`, key:'hangars', why:`說明${n}`, choices:[0, 1, 2].map(i => ({text:`Pick ${n}${i}`, outcome:`Result ${n}${i}.`, good:i === 1}))});
const story = {id:7, genre:'comedy', title:'T', words:[{id:'v1', word:'hangars', zh:'機庫', en:'big sheds'}], scenes:[0, 1, 2, 3].map(scene),
  endings:{great:'GREAT', odd:'ODD', disaster:'DISASTER'}};
const review = {vocab:[{id:'v1', ep:'e1', t:3, clip:[1, 2]}], episodes:{e1:{audio:'a'}}};

function fixture(saved = {}) {
  const view = {innerHTML:''}, others = {}, state = {played:[], posts:[], storage:saved};
  // 從畫面文字找出按鈕，讓測試照畫面操作
  const buttons = {
    '[data-pick]': () => [...view.innerHTML.matchAll(/data-pick="(\d)"/g)].map(m => ({dataset:{pick:m[1]}})),
    '.adv-word': () => [...view.innerHTML.matchAll(/data-word="([^"]+)"/g)].map(m => ({dataset:{word:m[1]}})),
    '[data-clip]': () => [...(others.advEnd?.innerHTML || '').matchAll(/data-clip="([^"]+)"/g)].map(m => ({dataset:{clip:m[1]}})),
    '[data-want]': () => [], '[data-known]': () => [],
    '.adv-choice': () => [{scrollIntoView() {}}]};
  const last = {};
  const $ = id => id === 'view' ? view : /^adv(Again|Next)$/.test(id) && !view.innerHTML.includes(`id="${id}"`) ? null : others[id] ??= {};
  const game = vm.runInNewContext(source + '\nAdventure', {$, esc:s => String(s ?? ''), route:1, localStorage:state.storage, clearTimeout() {}, setTimeout() {}, stopAll() {},
    window:{scrollTo() {}}, studyPost:async (path, body) => { state.posts.push([path, body]); return {...story, result:{hangars:'shaky'}}; }, say() {}, pref:(k, d) => d, playClip:(...a) => state.played.push(a), getJSON:async url => url === '/api/review' ? review : {...story},
    document:{querySelectorAll:s => last[s] = buttons[s]()}});
  const pick = good => last['[data-pick]'].find(b => (b.dataset.pick === '1') === good).onclick();
  return {game, view, pick, last, others, state};
}

test('選完才看得到結果，走完四幕依選擇給結局，並能聽當初的原句', async () => {
  for (const [choices, ending] of [[[true, true, true, false], 'GREAT'], [[true, false, false, false], 'ODD'], [[false, false, false, false], 'DISASTER']]) {
    const {game, view, pick, last, state} = fixture();
    await game.open(1, '7');
    assert.doesNotMatch(view.innerHTML, /Result|Scene 1/);
    assert.doesNotMatch(view.innerHTML, /說明/);
    choices.forEach(pick);
    assert.match(view.innerHTML, /說明3/);
    assert.equal(state.posts.length, 1);
    assert.equal(state.posts[0][1].picks.length, 4);
    assert.match(view.innerHTML, new RegExp(ending));
    assert.doesNotMatch(view.innerHTML, /分/);   // 不打分數
    last['[data-clip]'][0].onclick();
    assert.equal(state.played[0][0].id, 'v1');
  }
});

test('點故事裡的字才出現解釋，再點一次收起來', async () => {
  const {game, view, last, others} = fixture();
  await game.open(1, '7');
  assert.doesNotMatch(view.innerHTML, /機庫/);
  last['.adv-word'][0].onclick();
  assert.equal(others.advCard.hidden, false);
  assert.match(others.advCard.innerHTML, /機庫/);
  last['.adv-word'][0].onclick();
  assert.equal(others.advCard.hidden, true);
});

test('離開後接著看，進度壞掉就從頭開始', async () => {
  const first = fixture();
  await first.game.open(1, '7');
  first.pick(true); first.pick(false);
  const again = fixture(first.state.storage);
  await again.game.open(1, '7');
  assert.match(again.view.innerHTML, /第 3 幕/);
  const broken = fixture({'adventure-7':'{"picks":[9]}'});
  await broken.game.open(1, '7');
  assert.match(broken.view.innerHTML, /第 1 幕/);
});

test('抽字：到期的想學字最多一半，看過就好最多一個，剛玩過的最後才補', () => {
  const {game} = fixture();
  const make = (n, name, more) => Array.from({length:n}, (_, i) => ({word:name + i, want:'learn', state:'new', due:false, ...more}));
  const words = [...make(9, 'due', {state:'shaky', due:true}), ...make(9, 'new'), ...make(9, 'see', {want:'see'}), ...make(9, 'recent', {state:'shaky'})];
  for (let i = 0; i < 30; i++) {
    const got = game.deal(words).map(w => w.word.replace(/\d/, '')).sort().join();
    assert.equal(got, 'due,due,due,new,new,see');
  }
  assert.equal(game.deal(make(4, 'recent', {state:'shaky'})).length, 4);
});

test('點開解釋的字會一起送出', async () => {
  const {game, pick, last, state} = fixture();
  await game.open(1, '7');
  last['.adv-word'][0].onclick();
  [true, true, true, true].forEach(pick);
  assert.deepEqual([...state.posts[0][1].opened], ['hangars']);
});
