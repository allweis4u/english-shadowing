// node --test tests/test_captions.js
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const {webcrypto} = require('node:crypto');
const sample = require('../app/sample/a11000000001.json');
const script = readFileSync(require.resolve('../app/captions.js'), 'utf8');
const settle = () => new Promise(resolve => setImmediate(resolve));

function player(segments = sample.segments) {
  const calls = [], replies = [], controls = [];
  const audio = Object.assign(new EventTarget(), {
    currentTime: 0, paused: true,
    pause() { this.paused = true; this.dispatchEvent(new Event('pause')); },
    async play() { this.paused = false; this.dispatchEvent(new Event('play')); }
  });
  const button = {
    classList: {add() {}, remove() {}},
    setAttribute(name, value) { this[name] = value; }
  };
  const status = {}, window = new EventTarget();
  let timer, now = 0;
  const captions = vm.runInNewContext(script + '\nDesktopCaptions', {I18n:{t:s => s},
    window, crypto: webcrypto, AbortSignal, performance:{now:()=>now},
    setInterval(callback, ms) { timer = {callback, ms}; return timer; },
    clearInterval() { timer = null; },
    async fetch(url, options) {
      const body = JSON.parse(options.body);
      if (body.op === 'wait') {
        const data = await new Promise(resolve => controls.push({session:body.session, resolve}));
        return {ok:true, json:async () => data};
      }
      calls.push({url, ...options, ...body});
      const data = body.op === 'close' ? {active:false} : await (replies.shift() ?? {active:true});
      if (data instanceof Error) throw data;
      return {ok: !data.error, status:data.status || (data.error ? 503 : 200), json: async () => data};
    }
  });
  const words = segments?.flatMap(s => s.words);
  const frame = segments ? captions.attach(audio, button, status, segments, t => words.findLastIndex(w => w.s <= t))
                         : captions.attach(audio, button, status);
  return {
    audio, controls, button, status, calls, replies, frame, window, get timer() { return timer; },
    advance(ms) { now += ms; },
    async emit(event, properties) {
      Object.assign(audio, properties);
      audio.dispatchEvent(new Event(event));
      await settle();
    }
  };
}

test('左下角控制播放及暫停，已關閉的舊浮窗不能啟動音訊', async () => {
  const p = player();
  p.button.onclick();
  await settle();
  assert.equal(p.controls[0].session,p.calls[0].session);
  p.controls.shift().resolve({active:true,action:'play'});
  await settle();
  assert.equal(p.audio.paused,false);
  assert.equal(p.calls.at(-1).playing,true);
  p.controls.shift().resolve({active:true,action:'pause'});
  await settle();
  assert.equal(p.audio.paused,true);
  assert.equal(p.calls.at(-1).playing,false);
  assert.equal(p.controls.length,1);
  p.button.onclick();
  p.controls.shift().resolve({active:true,action:'play'});
  await settle();
  assert.equal(p.audio.paused,true);
});

test('預設不傳字幕，開啟後按音訊時間同步，句子與播放狀態沒變時不重送', async () => {
  const p = player();
  await p.emit('play', {paused:false});
  assert.equal(p.calls.length, 0);
  p.button.onclick();
  await settle();
  const open = p.calls[0];
  assert.equal(open.url, '/api/captions');
  assert.equal(open.method, 'POST');
  assert.equal(open.headers['Content-Type'], 'application/json');
  assert.equal(open.op, 'open');
  assert.match(open.session, /^[a-f0-9]{32}$/);
  assert.equal(open.text, sample.segments[0].text);
  assert.equal(open.playing, true);
  await p.emit('ratechange', {playbackRate:1});
  await p.emit('timeupdate', {currentTime:1});
  p.frame();
  assert.equal(p.calls.length, 1);
  await p.emit('timeupdate', {currentTime:sample.segments[1].words[0].s});
  assert.equal(p.calls[1].op, 'update');
  assert.equal(p.calls[1].text, sample.segments[1].text);
  await p.emit('pause', {paused:true});
  assert.equal(p.calls[2].text, p.calls[1].text);
  assert.equal(p.calls[2].playing, false);
  await p.emit('seeked', {currentTime:0});
  assert.equal(p.calls[3].text, open.text);
  assert.equal(p.calls[3].session, open.session);
  p.window.dispatchEvent(new Event('pagehide'));
  assert.deepEqual(JSON.parse(p.calls[4].body), {op:'close', session:open.session});
  assert.equal(p.calls[4].keepalive, true);
  assert.equal(p.timer, null);
});

test('時間條依倍速和緩衝狀態前進，跳到同一句內也更新時間', async () => {
  const p = player();
  await p.emit('play', {paused:false, readyState:4, duration:70, currentTime:0});
  p.button.onclick();
  await settle();
  assert.equal(p.calls[0].position,0);
  assert.equal(p.calls[0].duration,70);
  await p.emit('ratechange', {playbackRate:1.5});
  assert.equal(p.calls.at(-1).rate,1.5);
  await p.emit('waiting', {readyState:2});
  assert.equal(p.calls.at(-1).rate,0);
  await p.emit('playing', {readyState:4});
  assert.equal(p.calls.at(-1).rate,1.5);
  await p.emit('seeked', {currentTime:0.25});
  assert.equal(p.calls.at(-1).text,p.calls[0].text);
  assert.equal(p.calls.at(-1).position,0.25);
  await p.emit('durationchange', {duration:65});
  assert.equal(p.calls.at(-1).duration,65);
});

test('倒退、快轉與拖曳會限制在音檔範圍內，保留暫停狀態並通知跟讀頁', async () => {
  const p = player();
  let jumps = 0;
  p.frame.onSeek = () => jumps++;
  p.audio.duration = 40;
  p.button.onclick();
  await settle();
  for (const [action, position, expected] of [
    ['forward',null,30],['forward',null,40],['rewind',null,10],['rewind',null,0],
    ['seek',17.2,17.2],['seek','invalid',17.2],['seek',100,40],['seek',-9,0]
  ]) {
    p.controls.shift().resolve({active:true,action,position});
    await settle();
    assert.equal(p.audio.currentTime,expected);
    assert.equal(p.audio.paused,true);
    assert.equal(p.calls.at(-1).position,expected);
  }
  assert.equal(jumps,7);
});

test('跨片段、引號、縮寫、長停頓和無標點長句', async () => {
  let t = 2;
  const segment = (...items) => ({words:items.map(w => ({w, s:t++, e:t}))});
  const first = segment(' Dr.', ' Lee', ' said,');
  const second = segment(' “Hello!”', ' Wait');
  t += 2;
  const last = segment(...Array.from({length:60}, (_, i) => ' word' + i));
  const p = player([first, second, last]);
  p.button.onclick();
  await settle();
  assert.equal(p.calls[0].text, 'Dr. Lee said, “Hello!”');
  await p.emit('seeking', {currentTime:6});
  assert.equal(p.calls.at(-1).text, 'Wait');
  await p.emit('seeking', {currentTime:9});
  assert.match(p.calls.at(-1).text, /^word0 /);
  assert.ok(p.calls.at(-1).text.length <= 140);
  await p.emit('seeking', {currentTime:t});
  assert.match(p.calls.at(-1).text, /word59$/);
});

test('跳過空白字詞，沒有可用文字時不啟動浮窗', async () => {
  const blank = {w:' ', s:1, e:2};
  const p = player([{words:[{w:' Hi!', s:0, e:1}, blank]}]);
  await p.emit('seeked', {currentTime:1});
  p.button.onclick();
  await settle();
  assert.equal(p.calls[0].text, 'Hi!');
  const empty = player([{words:[blank]}]);
  empty.button.onclick();
  assert.equal(empty.calls.length, 0);
  assert.match(empty.status.textContent, /逐字稿/);
});

test('暫停仍有心跳，浮窗被關閉後不會自動重開', async () => {
  const p = player();
  p.button.onclick();
  await settle();
  p.replies.push({active:false});
  assert.ok(p.timer.ms >= 2000 && p.timer.ms <= 3000);
  await p.timer.callback();
  assert.equal(p.calls[1].op, 'update');
  assert.equal(p.calls[1].playing, false);
  assert.equal(p.button['aria-pressed'], 'false');
  assert.equal(p.timer, null);
  await p.emit('play', {paused:false});
  assert.equal(p.calls.length, 2);
});

test('快速開關時過期的開啟結果不覆蓋新工作階段，等待中只保留最新的位置', async () => {
  const p = player();
  let resolve;
  p.replies.push(new Promise(done => { resolve = done; }));
  p.button.onclick();
  const old = p.calls[0].session;
  p.button.onclick();
  p.button.onclick();
  await p.emit('timeupdate', {currentTime:sample.segments[1].words[0].s});
  await p.emit('seeked', {currentTime:sample.segments[2].words[0].s});
  resolve({active:true});
  await settle();
  const latest = p.calls.at(-1);
  assert.equal(latest.op, 'open');
  assert.notEqual(latest.session, old);
  assert.equal(latest.text, sample.segments[2].text);
  assert.ok(p.calls.slice(1, -1).every(c => c.session === old && c.op === 'close'));
  assert.equal(p.button['aria-pressed'], 'true');
});

test('顯示伺服器錯誤並復位開關', async () => {
  const p = player();
  p.replies.push({error:'請先啟動桌面字幕服務。'});
  p.button.onclick();
  await settle();
  assert.equal(p.status.textContent, '請先啟動桌面字幕服務。');
  assert.equal(p.button['aria-pressed'], 'false');
  assert.equal(p.timer, null);
});

test('連播到 22:51 遇到一次 503，開關保持開啟，下一次只同步當下的句子', async () => {
  const p = player([{words:Array.from({length:1501},(_,s)=>({s,e:s+1,w:'Line'+s+'.'}))}]);
  p.audio.duration = 4758;
  p.audio.paused = false;
  p.button.onclick();
  await settle();
  for (let second=1; second<=1500; second++) {
    p.advance(1000);
    if (second === 1371) p.replies.push({status:503,error:'請啟動 codex_bridge.bat 後再試。'});
    await p.emit('timeupdate',{currentTime:second});
    assert.equal(p.button['aria-pressed'],'true');
    assert.equal(p.audio.paused,false);
    if (second===1372) assert.equal(p.calls.at(-1).text,'Line1372.');
  }
  assert.equal(p.calls.at(-1).position,1500);
  assert.equal(p.calls.length,1501);
  assert.ok(p.calls.slice(1).every(c=>c.op==='update' && c.session===p.calls[0].session));
  assert.equal(p.status.textContent,'');
});

test('連續逾時和回應不完整時限制重試頻率，暫停後在原句也能靠定期同步復原', async () => {
  const p = player();
  p.button.onclick();
  await settle();
  p.replies.push(new Error('timeout'),{}, {error:'busy',status:503});
  for (const delay of [500,1000,2000]) {
    const before = p.calls.length;
    await p.timer.callback();
    p.advance(delay-1);
    await p.emit('timeupdate',{currentTime:0.2});
    await p.timer.callback();
    assert.equal(p.calls.length,before+1);
    assert.equal(p.button['aria-pressed'],'true');
    p.advance(1);
  }
  assert.match(p.status.textContent,/自動重連/);
  await p.timer.callback();
  assert.equal(p.status.textContent,'');
  assert.equal(p.calls.at(-1).position,0.2);
  assert.equal(p.calls.at(-1).playing,false);
  assert.equal(p.calls.length,5);
});

test('重連期間手動關閉或被另一個分頁接手，都不能重新搶回浮窗', async () => {
  for (const close of ['web','window','other']) {
    const p = player();
    p.button.onclick();
    await settle();
    const tick = p.timer.callback;
    p.replies.push(new TypeError('Failed to fetch'));
    await tick();
    assert.equal(p.calls.at(-1).op,'update');
    p.advance(2500);
    if (close==='web') p.button.onclick();
    if (close==='window') p.controls.shift().resolve({active:false,action:null});
    if (close==='other') {
      p.replies.push({active:false});
      await tick();
    }
    await settle();
    const count=p.calls.length;
    await tick();
    await p.emit('timeupdate',{currentTime:3});
    assert.equal(p.calls.length,count);
    assert.equal(p.button['aria-pressed'],'false');
    assert.equal(p.timer,null);
    assert.equal(p.calls.filter(c=>c.op==='open').length,1);
  }
});

test('背景分頁沒有計時器和音訊事件時，按鍵長輪詢仍會補送目前播放位置', async () => {
  const p = player();
  p.button.onclick();
  await settle();
  for (let i=1;i<=15;i++) {
    p.advance(10000);
    p.controls.shift().resolve({active:true,action:null});
    await settle();
    assert.equal(p.calls.length,i+1);
    assert.equal(p.controls.length,1);
    assert.equal(p.calls.at(-1).op,'update');
  }
});

test('清單換集和跳轉沿用同一浮窗，關閉後不會隨換集重開', async () => {
  const p = player(null);
  assert.equal(p.button.hidden, false);
  assert.equal(p.button.disabled, true);
  p.button.onclick();
  assert.equal(p.calls.length, 0);

  const boundary = sample.segments[1].words[0].s;
  const track = [{words:[{w:'Begin.', s:1, e:2}, {w:'End.', s:boundary, e:boundary+1}]}];
  p.frame.setTrack(track);
  assert.equal(p.button.disabled, false);
  assert.equal(p.calls.length, 0);
  p.button.onclick();
  await settle();
  assert.equal(p.calls[0].text, 'Begin.');
  await p.emit('seeked', {currentTime:boundary});
  assert.equal(p.calls[1].text, 'End.');
  await p.frame.setTrack(sample.segments);
  assert.equal(p.calls[2].text, sample.segments[1].text);
  assert.equal(p.calls[2].playing, false);
  await p.emit('play', {paused:false});
  await p.frame.setTrack(track);
  assert.equal(p.calls.at(-1).text, 'End.');
  assert.equal(p.calls.at(-1).playing, true);
  assert.ok(p.calls.slice(1).every(c => c.op==='update' && c.session===p.calls[0].session));
  p.frame.stop();
  p.frame.setTrack(sample.segments);
  await p.emit('play', {paused:false});
  assert.equal(p.calls.at(-1).op, 'close');
  assert.equal(p.button['aria-pressed'], 'false');
});

test('延遲回應期間只同步最後一次換集，清空清單會關閉字幕', async () => {
  const p = player(null);
  let resolve;
  p.replies.push(new Promise(done => { resolve = done; }));
  p.frame.setTrack(sample.segments);
  p.button.onclick();
  p.frame.setTrack(sample.segments.slice(1));
  p.frame.setTrack(sample.segments.slice(2));
  resolve({active:true});
  await settle();
  assert.deepEqual(p.calls.map(c => c.text), [sample.segments[0].text, sample.segments[2].text]);
  assert.equal(p.calls[0].session, p.calls[1].session);
  assert.equal(p.calls[1].op, 'update');
  p.frame.setTrack([]);
  assert.equal(p.button.disabled, true);
  assert.equal(p.timer, null);
  assert.equal(p.calls.at(-1).op, 'close');
  p.frame.setTrack(sample.segments);
  assert.equal(p.button.disabled, false);
  assert.equal(p.calls.length, 3);
});
