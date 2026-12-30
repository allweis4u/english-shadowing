// node --test tests/test_channel_today.js
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const source = readFileSync(require.resolve('../app/episodes.js'), 'utf8');
const pager = readFileSync(require.resolve('../app/pager.js'),'utf8');
const ttl = 15*60*1000;
const midnight = Date.parse('2026-12-22T00:00:00+08:00');
const show = {id:'42',name:'English'};
const old = {id:'old',pub:new Date(midnight-1000).toISOString(),title:'Yesterday',done:true};
const current = {id:'current',pub:new Date(midnight).toISOString(),title:'Morning',done:false};
const next = {id:'next',pub:new Date(midnight+120000).toISOString(),title:'Later',done:false};

function fixture(episodes, checkedAt=midnight) {
  const state={now:midnight+60000, response:{show,episodes,checkedAt}, requests:[], saved:[]};
  const buttons={};
  const nodes={};
  const node=()=>({value:'',after(nav){ this.pager=nav; },replaceChildren(...items){ this.children=items; },getBoundingClientRect:()=>({top:0}),classList:{toggle(){}},setAttribute(k,v){this[k]=v;}});
  for(const filter of ['all','today','ready','todo']) buttons[filter]={...node(),dataset:{filter}};
  const document={
    createElement:node,
    getElementById(id){ return nodes[id]??=node(); },
    addEventListener(name,fn){ this[name]=fn; },
    removeEventListener(name,fn){ if(this[name]===fn) delete this[name]; }
  };
  nodes.availability={querySelectorAll:()=>Object.values(buttons)};
  const taipei=value=>new Date(new Date(value).getTime()+8*3600000).toISOString();
  const day=(value=state.now)=>taipei(value).slice(0,10);
  const context={
    route:1, localStorage:{}, document, window:new EventTarget(), Audio:class {},
    Date:class extends Date {static now(){return state.now;}},
    ChannelData:{
      ttl,day,time:value=>taipei(value).slice(11,16),
      isToday:value=>Date.parse(value)<=state.now && day(value)===day(),
      rememberShow(...args){state.saved.push(args);}
    },
    SORT_EP:[],opts:()=>'',sortEps:rows=>rows,
    getJSON(url){state.requests.push(url);return state.response;},
    setTimeout(fn,ms){return state.timer={fn,ms};},
    clearTimeout(id){if(id===state.timer) delete state.timer;}
  };
  context.I18n={locale:'zh-TW'};
  const api=vm.runInNewContext(pager+source+'\nEpisodes',context);
  const open=from=>api.channel(1,'42',from);
  const select=filter=>nodes.availability.onclick({target:buttons[filter]});
  return {state,nodes,buttons,open,select,document,api,context};
}

test('頻道預設全部，切換今天沿用快取包含零筆，排程集數到點才顯示',async()=>{
  const {state,nodes,buttons,open,select}=fixture([old,next]);
  await open();
  assert.match(nodes.view.innerHTML,/data-filter="all".*data-filter="today".*data-filter="ready"/);
  assert.equal(buttons.all['aria-pressed'],'true');
  assert.equal(buttons.today.textContent,'今天 0');
  assert.match(nodes.list.innerHTML,/Yesterday/);
  assert.doesNotMatch(nodes.list.innerHTML,/Later/);
  select('today');
  assert.match(nodes.list.innerHTML,/今天還沒有新集數.*查看全部/);
  nodes.clearFilters.onclick();
  assert.match(nodes.list.innerHTML,/Yesterday/);
  select('today');
  assert.equal(state.timer.ms,60000);
  state.now+=state.timer.ms;
  state.timer.fn();
  assert.match(nodes.list.innerHTML,/Later[\s\S]*今天 00:02/);
  assert.equal(state.requests.length,1);
  assert.deepEqual(state.saved,[[show,[old,next],midnight]]);
});

test('首頁來的連結預選今天，更新後保留搜尋與批次勾選，失敗保留上次結果',async()=>{
  const {state,nodes,buttons,open}=fixture([old,current]);
  await open('today');
  assert.match(nodes.view.innerHTML,/href="#today">← 回首頁/);
  assert.equal(buttons.today['aria-pressed'],'true');
  assert.match(nodes.list.innerHTML,/data-preview="current"[\s\S]*今天 00:00[\s\S]*音檔轉文字/);
  assert.doesNotMatch(nodes.list.innerHTML,/Yesterday/);
  nodes.bulkMode.onclick();
  nodes.checkAll.checked=true;
  nodes.checkAll.onchange();
  nodes.topic.value='morning';
  nodes.topic.oninput();
  state.now+=120000;
  state.response={show,episodes:[next,current],checkedAt:null};
  await nodes.refreshChannel.onclick();
  assert.equal(state.requests[1],'/api/show/42?refresh=1');
  assert.equal(state.saved[1][2],state.now);
  assert.match(nodes.channelChecked.textContent,/00:03/);
  assert.match(nodes.list.innerHTML,/data-select="current"[^>]*checked/);
  assert.doesNotMatch(nodes.list.innerHTML,/Later/);
  nodes.topic.value='';
  nodes.topic.oninput();
  assert.equal(buttons.today.textContent,'今天 2');
  for(const failure of [{show,episodes:[],stale:true},null]) {
    state.response=failure??Promise.reject(new Error('offline'));
    await nodes.refreshChannel.onclick();
    assert.match(nodes.channelChecked.textContent,/失敗/);
    assert.match(nodes.list.innerHTML,/Later[\s\S]*Morning/);
    assert.equal(state.saved.length,2);
    assert.equal(state.timer.ms,60000);
  }
});

test('檢查失敗一分鐘後重試，成功恢復正常間隔。離開後不再次排程',async()=>{
  const {state,nodes,open,api,document}=fixture([current]);
  state.response.stale=true;
  await open('today');
  assert.match(nodes.channelChecked.textContent,/失敗/);
  assert.equal(state.saved.length,0);
  assert.equal(state.timer.ms,60000);
  state.now+=60000;
  state.response={show,episodes:[current,next],checkedAt:state.now};
  await state.timer.fn();
  assert.equal(state.timer.ms,ttl);
  assert.equal(state.saved.length,1);
  assert.match(nodes.list.innerHTML,/Later/);
  const previous=state.timer.fn;
  api.reset();
  assert.equal(state.timer,undefined);
  assert.equal(document.visibilitychange,undefined);
  state.now+=ttl;
  previous();
  assert.equal(state.timer,undefined);
  assert.equal(state.requests.length,2);
});

test('切到今天才檢查已到期的資料。若伺服器仍回傳相同時間，延後重試',async()=>{
  const {state,open,select}=fixture([current]);
  await open();
  state.now+=ttl;
  assert.equal(state.requests.length,1);
  select('today');
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(state.requests.length,2);
  assert.equal(state.timer.ms,60000);
});

test('由伺服器檢查時間計算過期，背景分頁暫停，離開後忽略舊回應',async()=>{
  const {state,open,select,document,api,context}=fixture([current]);
  await open();
  select('today');
  assert.equal(state.timer.ms,ttl-60000);
  document.hidden=true;
  document.visibilitychange();
  assert.equal(state.timer,undefined);
  state.now=midnight+ttl;
  state.response={show,episodes:[current,next],checkedAt:state.now};
  document.hidden=false;
  await document.visibilitychange();
  assert.deepEqual(state.requests,['/api/show/42','/api/show/42']);
  assert.equal(state.timer.ms,ttl);
  await document.visibilitychange();
  assert.equal(state.requests.length,2);
  state.now+=ttl;
  const pending=state.timer.fn();
  context.route++;
  api.reset();
  await pending;
  assert.equal(state.saved.length,2);
  assert.equal(state.timer,undefined);
  assert.equal(document.visibilitychange,undefined);
});

test('台灣跨日提前失效，停在今天時自動檢查',async()=>{
  const {state,nodes,open}=fixture([old],midnight-1000);
  state.now=midnight-500;
  await open('today');
  assert.match(nodes.list.innerHTML,/Yesterday/);
  assert.equal(state.timer.ms,500);
  state.now=midnight;
  state.response={show,episodes:[old,current],checkedAt:state.now};
  await state.timer.fn();
  assert.doesNotMatch(nodes.list.innerHTML,/Yesterday/);
  assert.match(nodes.list.innerHTML,/Morning/);
  assert.equal(state.requests.length,2);
  assert.equal(state.saved.length,2);
});

test('頻道集數每頁 20 集，換篩選回到第一頁，全選包含其他頁',async()=>{
  const many=Array.from({length:45},(_,i)=>({...old,id:String(i).padStart(12,'0'),title:'Episode '+i+'.',done:false}));
  const {nodes,open,select,context}=fixture(many);
  context.window.scrollTo=()=>{};
  await open();
  const press=text=>nodes.list.pager.children.find(b=>b.textContent===text).onclick();
  assert.match(nodes.list.innerHTML,/Episode 19\./);
  assert.doesNotMatch(nodes.list.innerHTML,/Episode 20\./);
  press('3');
  assert.match(nodes.list.innerHTML,/Episode 44\./);
  select('todo');
  assert.match(nodes.list.innerHTML,/Episode 0\./);
  nodes.bulkMode.onclick();
  nodes.checkAll.checked=true;
  nodes.checkAll.onchange();
  assert.match(nodes.selectedCount.textContent,/已選 45 集/);
});
