// node --test tests/test_library.js
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const source = readFileSync(require.resolve('../app/library.js'), 'utf8');
const settle = () => new Promise(resolve => setImmediate(resolve));
const first = {id:'aaaaaaaaaaaa', title:'First', duration:50, pos:14};
const second = {id:'bbbbbbbbbbbb', title:'Second', duration:50, pos:6};

function fixture() {
  const elements = new Map(), tracks = [], commands = [], progress = [];
  const captions = {
    setTrack:segments=>tracks.push(segments)
  };
  const $ = id => {
    if (!elements.has(id)) elements.set(id, {
      value:'1', classList:{toggle() {}}, style:{setProperty() {}}, querySelector() { return null; },
      setAttribute() {}, getAttribute() { return 'false'; }
    });
    return elements.get(id);
  };
  const audio = Object.assign($('libraryAudio'), {
    paused:true, currentTime:0, readyState:4, duration:50,
    pause() { this.paused = true; },
    async play() { this.paused = false; this.onplay(); }
  });
  const api = vm.runInNewContext(source + '\n({player:LibraryPlayer,neighbor:libraryNeighbor})', {
    $, AbortController, localStorage:{}, window:new EventTarget(),
    document:Object.assign(new EventTarget(), {querySelectorAll:()=>[]}),
    DesktopCaptions:{attach:()=>captions},
    trackListening() {}, stopAll() {}, Episodes:{stopPreview() {}}, fmtT:String,
    async fetch(url,options) {
      if (url.startsWith('/api/progress/')) return progress.push(JSON.parse(options.body).pos);
      const id = url.split('/').at(-1);
      commands.push({id, signal:options.signal});
      return {ok:true, json:async()=>({audio:'/audio/'+id+'.mp3',segments:[id]})};
    }
  });
  return {...api, $, audio, tracks, commands, captions, progress};
}

test('預載不改進度，暫停時從浮窗跳到開頭仍會記住 0 秒', async () => {
  const {audio, player, captions, progress} = fixture();
  player.route('library');
  player.setList([{...first}], '');
  await settle();
  audio.onseeked();
  assert.deepEqual(progress, []);
  audio.currentTime = 0;
  captions.onSeek();
  audio.onseeked();
  assert.deepEqual(progress, [0]);
  assert.ok(audio.paused);
});

test('播完模式區分是否前進、繞回和重播，依篩選後的順序', () => {
  const {neighbor} = fixture();
  const queue = [second, first];
  assert.equal(neighbor(queue,second,'stop',1,true),null);
  assert.equal(neighbor(queue,second,'next',1,true),first);
  assert.equal(neighbor(queue,first,'next',1,true),null);
  assert.equal(neighbor(queue,first,'loop',1,true),second);
  assert.equal(neighbor(queue,first,'one',1,true),first);
  assert.equal(neighbor([second],first,'next',1,true),second);
  assert.equal(neighbor([],first,'loop',1,true),null);
  assert.equal(neighbor(queue,second,'loop',-1),first);
});

test('只預載第一集，播放後可跨頁、延續倍速與桌面字幕', async () => {
  const {player, $, audio, tracks} = fixture();
  player.route('library');
  player.setList([{...first},{...second}],'');
  await settle();
  assert.ok(audio.paused);
  assert.equal(audio.currentTime,14);
  $('libSpeed').value='1.5';
  $('libSpeed').onchange();
  $('libToggle').onclick();
  player.route('games');
  assert.equal(audio.paused,false);
  assert.equal($('libraryPlayer').hidden,false);
  $('afterPlay').value='loop';
  audio.ended=true; audio.currentTime=50;
  audio.onended();
  await settle();
  assert.equal(audio.paused,false);
  assert.equal(audio.currentTime,0);
  assert.equal(audio.playbackRate,1.5);
  assert.deepEqual(tracks,[[first.id],[second.id]]);
});

test('連續換集時，晚到的資料不覆寫目前音檔或字幕', async () => {
  const {player, $, audio, tracks, commands} = fixture();
  player.route('library');
  player.setList([{...first},{...second}],'');
  $('libNext').onclick();
  await settle();
  assert.ok(commands[0].signal.aborted);
  assert.equal(audio.src,'/audio/'+second.id+'.mp3');
  assert.deepEqual(tracks,[[second.id]]);
});
