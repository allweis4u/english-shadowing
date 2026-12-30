// node --test tests/test_grammar.js
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const read = name => readFileSync(require.resolve('../app/' + name), 'utf8');

function fixture(reply) {
  const sent = [];
  const make = tag => ({tag, dataset:{}, children:[], isConnected:true, textContent:'', setAttribute() {},
    append(...items) { for (const item of items) { item.parent = this; this.children.push(item); } },
    remove() { this.parent.children = this.parent.children.filter(x => x !== this); },
    replaceChildren() { this.children = []; }});
  const {grammarSentences, explainGrammar} = vm.runInNewContext(read('grammar.js') + ';({grammarSentences, explainGrammar})', {
    Intl, document:{createElement:make},
    async fetch(url, options) { const {sentence} = JSON.parse(options.body); sent.push(sentence); return reply(sentence); }});
  return {sent, body:make('div'), grammarSentences, explainGrammar};
}
const good = s => ({ok:true, json:async()=>({translation:'譯：'+s, structure:'a', pattern:'b', tip:'c', example:'d', example_zh:'e'})});
const long = ['This is the first sentence.', 'Here comes the second one.'];

test('整段直接逐句解析，不用先選句子', async () => {
  const {sent, body, explainGrammar} = fixture(good);
  await explainGrammar(body, long.join(' '));
  assert.deepEqual(sent, long);
  assert.deepEqual(body.children.filter(x => x.tag === 'blockquote').map(x => x.textContent), long);
  assert.equal(body.children.filter(x => x.tag === 'button').length, 0);
});

test('很短的句子併進前後句，整段只有短句也照樣解析', () => {
  const {grammarSentences} = fixture(good);
  assert.deepEqual([...grammarSentences('All right. Let us get started now. Thanks.')], ['All right. Let us get started now. Thanks.']);
  assert.deepEqual([...grammarSentences('Yes. Right.')], ['Yes. Right.']);
});

test('改看別段後，前一段的結果不會混進來，也不再送後面的句子', async () => {
  let release;
  const {sent, body, explainGrammar} = fixture(s => s === long[0] ? new Promise(done => { release = () => done(good(s)); }) : good(s));
  const first = explainGrammar(body, long.join(' '));
  await explainGrammar(body, 'Another paragraph is here now.');
  release();
  await first;
  assert.deepEqual(sent, [long[0], 'Another paragraph is here now.']);
  assert.deepEqual(body.children.filter(x => x.tag === 'blockquote').map(x => x.textContent), ['Another paragraph is here now.']);
});

test('失敗時留下已完成的句子，重試從失敗那句接著做', async () => {
  let fail = true;
  const {sent, body, explainGrammar} = fixture(s => s === long[1] && fail ? {ok:false, json:async()=>({error:'忙線中'})} : good(s));
  await explainGrammar(body, long.join(' '));
  assert.ok(body.children.some(x => x.textContent === '忙線中'));
  fail = false;
  body.children.find(x => x.tag === 'button').onclick();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(sent, [long[0], long[1], long[1]]);
  assert.deepEqual(body.children.filter(x => x.tag === 'blockquote').map(x => x.textContent), long);
  assert.ok(!body.children.some(x => x.textContent === '忙線中'));
});

test('跟讀頁按下 AI 文法不會暫停音檔', () => {
  const page = read('reader_template.html');
  const handler = page.slice(page.indexOf("btn.textContent = 'AI 文法'"), page.indexOf('p.append(btn)'));
  assert.match(handler, /explainGrammar/);
  assert.doesNotMatch(handler, /pause/);
});
