// node --test tests/test_capture_queue.js
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const read = name => readFileSync(require.resolve('../app/' + name), 'utf8');
const library = read('library.js');
const queueSource = library.slice(library.indexOf('const CaptureQueue ='));
const startup = [...read('home.html').matchAll(/<script>([\s\S]*?)<\/script>/g)]
  .find(match => match[1].includes('transcriptionstart'))[1];
const job = {id:'aaaaaaaaaaaa', title:'Morning News', show:'NPR', state:'queued'};
const second = {...job, id:'bbbbbbbbbbbb', title:'Evening News'};

function fixture() {
  const badge = {hidden:true}, panel = {hidden:true, dataset:{}};
  const nodes = {captureBadge:badge, captureJobs:panel};
  const $ = id => nodes[id];
  const state = {jobs:[], posts:[], reads:[], asked:[], completed:0, ok:true, sure:true};
  const document = {getElementById:$, addEventListener(name, listener) { this[name] = listener; }};
  const {CaptureQueue, Episodes} = vm.runInNewContext(
    [read('episodes.js'), queueSource, startup, '({CaptureQueue, Episodes})'].join('\n'), {
      $, document, window:new EventTarget(), Event, Audio:class {}, esc:String,
      location:{hash:'#library'}, render() {}, setTimeout() {}, clearTimeout() {},
      confirm(text) { state.asked.push(text); return state.sure; },
      getJSON(url) { state.reads.push(url); return state.jobs; },
      async fetch(url, options) {
        state.posts.push({url, method:options.method, body:options.body ? JSON.parse(options.body) : null});
        return {ok:state.ok, json:async()=>({[job.id]:{...job, difficulty:{state:'idle'}}})};
      }
    });
  CaptureQueue.onComplete = () => state.completed++;
  const refresh = jobs => { state.jobs = jobs; return CaptureQueue.refresh(); };
  // 進度區用 closest 分辨按到哪一顆，所以假事件也要照選擇器回答。
  // 一律回同一顆的話，重試和取消在測試裡就分不開，先寫到的那個會把另一個吃掉。
  const press = (selector, dataset) => {
    const button = {dataset};
    return {button, click: () => panel.onclick({target:{closest: s => s === selector ? button : null}})};
  };
  return {badge, panel, nodes, state, refresh, press, document, Episodes};
}

test('從頻道開始轉錄後，擷取清單立即顯示排隊數及進度連結', async () => {
  const {badge, nodes, state, document, Episodes} = fixture();
  delete nodes.captureJobs; // 在頻道頁也要更新導覽列
  state.jobs = [job, second];
  const episode = {id:job.id, done:false, difficulty:{state:'idle'}};
  Episodes.remember(episode);
  const button = {dataset:{prepare:job.id}, hasAttribute:()=>false};
  document.click({target:{closest:()=>button}});
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(state.reads, ['/api/transcriptions']);
  assert.equal(badge.hidden, false);
  assert.equal(String(badge.textContent), '2');
  assert.match(badge.title, /排隊中/);
  assert.match(Episodes.action(episode), /href="#library"[^>]*>.*排隊中/);
});

test('擷取進度區分排隊、下載及轉錄，完成前最多顯示 99%', async () => {
  const {badge, panel, refresh} = fixture();
  await refresh([job]);
  assert.equal(panel.hidden, false);
  assert.match(panel.innerHTML, /Morning News[\s\S]*NPR[\s\S]*排隊中/);
  assert.doesNotMatch(panel.innerHTML, /<progress/);
  await refresh([{...job, state:'downloading'}]);
  assert.match(panel.innerHTML, /下載音檔[\s\S]*<progress/);
  assert.doesNotMatch(panel.innerHTML, /<progress[^>]*value=/);
  for (const [progress, pct] of [[0.427, 42], [1, 99]]) {
    await refresh([{...job, state:'transcribing', progress}, second]);
    assert.equal(badge.textContent, pct + '%');
    assert.match(badge.title, /2 集/);
    assert.ok(panel.innerHTML.includes('音檔轉文字中 ' + pct + '%'));
    assert.match(panel.innerHTML, new RegExp('<progress[^>]*value="' + pct + '"'));
  }
});

test('晚到的舊回應不能抹掉進度或誤報完成，工作完成只通知一次', async () => {
  const {badge, panel, refresh, state} = fixture();
  await refresh([job]);
  let resolve;
  const stale = refresh(new Promise(done => { resolve = done; }));
  await refresh([{...job, state:'transcribing', progress:0.75}]);
  resolve([]);
  await stale;
  assert.equal(badge.textContent, '75%');
  assert.match(panel.innerHTML, /音檔轉文字中 75%/);
  assert.equal(state.completed, 0);
  await refresh([]);
  await refresh([]);
  assert.equal(state.completed, 1);
  assert.equal(panel.hidden, true);
  assert.equal(badge.hidden, true);
});

test('失敗時可重試同一集，重試不啟動難度分析', async () => {
  const {badge, panel, refresh, state, press} = fixture();
  await refresh([{...job, state:'error'}]);
  assert.equal(badge.textContent, '!');
  assert.match(panel.innerHTML, /音檔轉文字失敗/);
  const id = panel.innerHTML.match(/data-retry-job="([^"]+)"/)[1];
  assert.equal(id, job.id);
  const {button, click: retry} = press('[data-retry-job]', {retryJob:id});
  state.ok = false;
  const pending = retry();
  assert.equal(button.disabled, true);
  await pending;
  assert.equal(button.disabled, false);
  assert.match(panel.innerHTML, /重試失敗/);
  state.ok = true;
  state.jobs = [job];
  await retry();
  const post = {url:'/api/episodes', method:'POST', body:{ids:[job.id], analyze:false}};
  assert.deepEqual(state.posts, [post, post]);
  assert.match(panel.innerHTML, /排隊中/);
  assert.doesNotMatch(panel.innerHTML, /失敗|重試/);
  assert.equal(state.completed, 0);
});

test('排隊中和轉錄中都可以取消，取消後整列從清單消失', async () => {
  for (const state0 of ['queued', 'downloading', 'transcribing']) {
    const {panel, refresh, state, press} = fixture();
    await refresh([{...job, state:state0}]);
    const id = panel.innerHTML.match(/data-cancel-job="([^"]+)"/)[1];
    assert.equal(id, job.id);
    assert.match(panel.innerHTML, /取消/);
    const {button, click} = press('[data-cancel-job]', {cancelJob:id});
    state.jobs = [];                       // 伺服器收尾後就不再回報這一集
    const pending = click();
    assert.equal(button.disabled, true);   // 連點兩次不會送出兩個取消
    await pending;
    assert.deepEqual(state.posts, [{url:'/api/transcription/' + job.id, method:'DELETE', body:null}]);
    assert.equal(panel.hidden, true);
    assert.equal(state.completed, 1);
  }
});

test('按到取消會先問，反悔就什麼都不動', async () => {
  const {panel, refresh, state, press} = fixture();
  await refresh([{...job, state:'transcribing', progress:.5}]);
  state.sure = false;
  const {button, click} = press('[data-cancel-job]', {cancelJob:job.id});
  await click();
  assert.match(state.asked[0], /確定要取消「Morning News」嗎/);
  assert.deepEqual(state.posts, []);
  assert.ok(!button.disabled);
  assert.match(panel.innerHTML, /Morning News/);
});

test('取消失敗時按鈕放回去，清單留在原地', async () => {
  const {panel, refresh, state, press} = fixture();
  await refresh([job]);
  state.ok = false;
  const {button, click} = press('[data-cancel-job]', {cancelJob:job.id});
  await click();
  assert.equal(button.disabled, false);
  assert.match(panel.innerHTML, /取消失敗/);
  assert.match(panel.innerHTML, /Morning News/);
});

test('失敗的那一列按的是「移除」，而且不會送出重試', async () => {
  const {panel, refresh, state, press} = fixture();
  await refresh([{...job, state:'error'}]);
  assert.match(panel.innerHTML, /移除/);
  const {click} = press('[data-cancel-job]', {cancelJob:job.id});
  state.jobs = [];
  await click();
  assert.deepEqual(state.posts.map(p => p.method), ['DELETE']);
  assert.deepEqual(state.asked, []);   // 已經停了，移除不用再問
  assert.equal(panel.hidden, true);
});

test('音檔下載好就能播放，下載中還沒有按鈕', async () => {
  const {panel, refresh, Episodes} = fixture();
  await refresh([{...job, state:'downloading', progress:.4}]);
  assert.doesNotMatch(panel.innerHTML, /data-listen/);
  await refresh([{...job, localAudio:'/audio/aaaaaaaaaaaa.mp3?v=1'}]);
  assert.match(panel.innerHTML, /data-listen="aaaaaaaaaaaa"[^>]*>播放<[\s\S]*data-cancel-job[\s\S]*等待音檔轉文字/);   // 順序跟擷取清單一樣
  assert.match(Episodes.action({...job, state:'transcribing', localAudio:'x'}), /data-listen=/);
});

test('英文摘要：轉錄途中看節目簡介，轉錄好才請 AI 寫，收起再打開不重問', async () => {
  const calls = [], replies = [], listeners = [];
  const document = {activeElement:null, querySelectorAll:()=>[], querySelector:()=>null,
    addEventListener:(_, listener) => listeners.push(listener)};
  const Brief = vm.runInNewContext(read('episodes.js').split('const Episodes')[0] + ';Brief', {document, localStorage:{}, setTimeout:done => done(),
    async fetch(url, {method}) { calls.push(method); return {ok:true, json:async()=>replies.shift()}; }});
  const click = async (name, id) => {
    listeners[0]({target:{closest:s => s === `button[data-${name}]` ? {dataset:{brief:id, briefRetry:id}} : null}});
    for (let i = 0; i < 12; i++) await new Promise(resolve => setImmediate(resolve));
  };
  const id = job.id;
  assert.match(Brief.html(id), /英文摘要 ▾/);
  replies.push({state:'waiting', intro:'About <b>rain</b>'});
  await click('brief', id);
  assert.match(Brief.html(id, false), /▴[\s\S]*About &lt;b&gt;rain&lt;\/b&gt;[\s\S]*音檔轉成文字後/);
  assert.deepEqual(calls, ['GET']);
  assert.match(Brief.html(id), /英文摘要 ▾<\/button><\/div>/);   // 轉錄好了，舊的簡介收掉
  replies.push({state:'idle'}, {state:'running'}, {state:'error', msg:'忙線中'});
  await click('brief', id);
  assert.deepEqual(calls, ['GET', 'GET', 'POST', 'GET']);
  assert.match(Brief.html(id), /忙線中[\s\S]*重試/);
  replies.push({state:'done', paragraphs:['Rain falls.', 'Then it stops.'], sections:[{start:65.2, title:'Wet', text:'Three'}, {start:null, title:'Dry', text:'Four'}]});
  await click('brief-retry', id);
  assert.match(Brief.html(id), /Rain falls\.<\/p><p lang="en">Then it stops\.[\s\S]*<b>Wet<\/b> Three<\/div><a [^>]*t=65\.2&play=1"[^>]*>▶ 1:05<\/a><\/li><li><div lang="en"><b>Dry<\/b> Four<\/div><\/li>/);
  await click('brief', id);
  assert.doesNotMatch(Brief.html(id), /Rain/);
  await click('brief', id);
  assert.match(Brief.html(id), /Rain/);
  assert.equal(calls.length, 5);
});
