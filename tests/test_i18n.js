// node --test tests/test_i18n.js
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {strings, FILES, HAN} = require('./i18n_strings.js');
const read = name => readFileSync(path.join(__dirname, '..', name), 'utf8').replace(/\r\n/g, '\n');
const EN = vm.runInNewContext(read('app/i18n.en.js') + ';I18N_EN');

function load(languages, saved) {
  const document = {documentElement:{nodeType:1, closest:() => null, getAttribute:() => null, childNodes:[]}, addEventListener() {}, querySelectorAll:() => []};
  return vm.runInNewContext(read('app/i18n.en.js') + read('app/i18n.js') + ';I18n', {document, localStorage:{lang:saved}, navigator:{language:languages},
    window:{alert() {}, confirm() {}}, MutationObserver:class { observe() {} }});
}

// 英文介面留著中文的地方：證詞的中文對照只在按了「中文對照」才出現。
function required(file) {
  if (file !== 'detective.js') return strings(file);
  const code = read('app/detective.js'), start = code.indexOf('const cases = ['), end = code.indexOf('\n  ];', start);
  const story = code.slice(start, end);
  const ui = [...story.matchAll(/(?:clue\(|hint:|reveal:|phrase:\['[^']*',)'([^']*)'/g)].map(m => m[1]);
  assert.ok(ui.length >= 21);
  const outside = code.slice(0, start) + code.slice(end);
  // 一個字的是證詞裡的片段（快／慢、前／後），不是介面
  return [...ui, ...strings(file).filter(s => s.length > 1 && outside.includes(s.split(/\{\}| [·/◆] /)[0].trim()) )];
}

test('每一句介面文字都有英文，英文裡沒有殘留中文', () => {
  const i18n = load('en-US');
  const missing = FILES.flatMap(file => required(file).filter(s => HAN.test(i18n.t(s))).map(s => `${file}: ${s}`));
  assert.deepEqual(missing, []);
  for (const [zh, en] of Object.entries(EN)) assert.ok(!HAN.test(en), zh);
});

test('譯文用詞和術語表一致', () => {
  const rows = [...read('docs/glossary.md').matchAll(/^\| ([\u4e00-\u9fff]+) \| ([^|]+) \|/gm)].filter(m => m[1] !== '中文');
  assert.ok(rows.length > 15);
  const wrong = [];
  for (const [, zh, forms] of rows) for (const [key, en] of Object.entries(EN)) {
    if (key.includes(zh) && en && !forms.split('/').some(form => en.toLowerCase().includes(form.trim().toLowerCase()))) wrong.push(`${zh}: ${key} → ${en}`);
  }
  assert.deepEqual(wrong, []);
});

test('數字、單複數和巢狀的句子', () => {
  const {t} = load('en-GB');
  assert.equal(t('可播放 · 共 1 集'), 'Ready to play · 1 episode');
  assert.equal(t('  可播放 · 共 26 集\n'), '  Ready to play · 26 episodes\n');
  assert.equal(t('讀取失敗：找不到這個節目'), 'Could not load: Show not found');
  assert.equal(t('Test show · 12/27'), 'Test show · 12/27');
  assert.equal(t('30 分'), '30 min');
  for (const text of ['大部分', '第三人稱單數', '他們一共看了三章']) assert.equal(t(text), text);   // 學習內容裡的中文不能被拆開翻
});

test('語言先看使用者選的，再看瀏覽器', () => {
  assert.equal(load('zh-TW').lang, 'zh');
  assert.equal(load('ja').lang, 'en');
  assert.equal(load('zh-TW', 'en').lang, 'en');
  assert.equal(load('en-US', 'zh').t('播放'), '播放');
});
