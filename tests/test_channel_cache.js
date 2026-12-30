const test=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const {readFileSync}=require('node:fs');
const source=readFileSync(require.resolve('../app/channel_cache.js'),'utf8');
const start=Date.parse('2026-12-23T10:00:00+08:00');
const show=id=>({id,name:'Channel '+id,levels:['learn'],feed:'private-url'});
const summary=(id,checkedAt,count=0)=>({id,count,checkedAt,
  latest:count?{title:'Episode '+id,pub:new Date(checkedAt-1000).toISOString()}:null});
const tick=()=>new Promise(resolve=>setImmediate(resolve));

function fixture() {
  const data=new Map(), calls=[];
  const env={now:start, calls, data, shows:[2,3,4].map(show), published:[], renders:[]};
  const document=new EventTarget();
  const storage={getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v)};
  env.document=document;
  env.storage=storage;
  env.reload=()=>vm.runInNewContext(source+'\nChannelData',{
    Date:class extends Date {static now(){return env.now;}},
    document, localStorage:storage,
    setTimeout:(fn,ms)=>env.timer={fn,ms},
    clearTimeout:id=>{if(id===env.timer) env.timer=null;},
    async getJSON(url) {
      calls.push(url);
      if(url.startsWith('/api/shows')) return env.shows;
      const ids=new URL(url,'http://test').searchParams.get('ids').split(',').map(Number);
      return env.answer ? env.answer(ids) : ids.map(id=>summary(id,env.now,env.published.includes(id)?1:0));
    }
  });
  env.api=env.reload();
  env.watch=ids=>env.api.watch({src:'list:learn',recent:ids.map(show),
    onToday:(shows,state)=>env.renders.push({...state,ids:Array.from(shows,s=>s.id)})});
  env.advance=async()=>{
    const {fn,ms}=env.timer;
    env.now+=ms;
    fn();
    await tick();
  };
  return env;
}

test('A、B 已查過且零集，重整後只補查 C。每個頻道各自到期',async()=>{
  const env=fixture();
  await env.api.check([1,2,2]);
  env.now+=300000;
  const api=env.reload();
  await api.check([1,2,3]);
  env.now=start+api.ttl-1;
  await api.check([1,2,3]);
  assert.deepEqual(env.calls,['/api/today?ids=1,2','/api/today?ids=3']);
  env.now++;
  env.published=[2];
  await api.check([1,2,3]);
  assert.equal(env.calls.at(-1),'/api/today?ids=1,2');
  assert.equal(api.saved()[2].count,1);
  assert.equal(api.saved()[3].checkedAt,start+300000);
});

test('單一頻道和首頁共用實際檢查時間，只保存今天最新集的摘要',async()=>{
  const {api,calls,data}=fixture();
  const episode=ms=>({title:'Title '+ms,pub:new Date(start+ms).toISOString(),audio:'private-url'});
  api.rememberShow(show(2),[episode(-86400000),episode(-3000),episode(1),episode(-2000)],start-5000);
  await api.directory('list:learn');
  await api.directory('list:learn');
  await api.check([2]);
  assert.deepEqual(calls,['/api/shows?src=list%3Alearn']);
  assert.equal(api.saved()[2].checkedAt,start-5000);
  assert.equal(api.saved()[2].count,2);
  assert.equal(api.saved()[2].latest.title,'Title -2000');
  assert.doesNotMatch([...data.values()].join(''),/private-url/);
});

test('台灣午夜使未滿 15 分鐘的結果失效，分頁隱藏時等回來才查',async()=>{
  const env=fixture();
  env.now=Date.parse('2026-12-23T15:59:00Z');
  env.watch([]);
  await tick();
  assert.equal(env.timer.ms,60000);
  env.document.hidden=true;
  await env.advance();
  assert.equal(env.calls.length,2);
  assert.equal(env.api.day(),'2026-12-24');
  assert.equal(env.api.time(env.now),'00:00');
  assert.equal(Object.keys(env.api.saved()).length,0);
  env.document.hidden=false;
  env.document.dispatchEvent(new Event('visibilitychange'));
  await tick();
  assert.equal(env.calls.at(-1),'/api/today?ids=2,3,4');
  assert.equal(env.calls.length,3);
  env.api.stop();
  assert.equal(env.timer,null);
});

test('最近收聽依序顯示、去重，有空位再補推薦。滿四個就不額外抓推薦 RSS',async()=>{
  const env=fixture();
  env.published=[1,2,3,4,5,6];
  env.watch([6,2,1,5]);
  await tick();
  assert.deepEqual(env.renders.at(-1).ids,[6,2,1,5]);
  assert.deepEqual(env.calls,['/api/shows?src=list%3Alearn','/api/today?ids=6,2,1,5']);
  const force=env.watch([6,2]);
  await tick();
  assert.deepEqual(env.renders.at(-1).ids,[6,2,3,4]);
  assert.equal(env.calls.at(-1),'/api/today?ids=3,4');
  env.published=[6,3];
  await force();
  assert.deepEqual(env.renders.at(-1).ids,[6,3]);
  assert.deepEqual(env.calls.slice(-2),['/api/today?ids=6,2&refresh=1','/api/today?ids=3,4&refresh=1']);
});

test('失敗保留舊的成功結果，不把沒抓到的頻道記成零集，重試只查失敗的',async()=>{
  const env=fixture();
  env.api.rememberShow(show(2),[{pub:new Date(start).toISOString(),title:'Cached'}]);
  env.now+=env.api.ttl;
  env.answer=()=>[{id:2,stale:true},{id:3,stale:true},summary(4,env.now)];
  env.watch([]);
  await tick();
  assert.equal(env.renders.at(-1).failed,true);
  assert.deepEqual(env.renders.at(-1).ids,[2]);
  assert.equal(env.api.saved()[2].checkedAt,start);
  assert.equal(env.api.saved()[3],undefined);
  assert.equal(env.timer.ms,60000);
  env.answer=null;
  await env.advance();
  assert.equal(env.calls.at(-1),'/api/today?ids=2,3');
  assert.deepEqual(env.renders.at(-1).ids,[]);
  assert.equal(env.renders.at(-1).failed,false);
});

test('同時要求的相同頻道只查一次，離開後不會更新舊畫面',async()=>{
  const env=fixture();
  let complete;
  env.answer=ids=>new Promise(resolve=>{complete=()=>resolve(ids.map(id=>summary(id,env.now,1)));});
  env.watch([1,2]);
  const same=env.api.check([2]);
  env.api.stop();
  complete();
  await same;
  await tick();
  assert.equal(env.calls.filter(u=>u.includes('today')).length,1);
  assert.equal(env.renders.length,1);
  assert.ok(!env.timer);
});

test('手動更新失敗仍顯示快取，一分鐘後再次確認',async()=>{
  const env=fixture();
  env.published=[2];
  const force=env.watch([]);
  await tick();
  env.answer=()=>{throw new Error('Offline');};
  await force();
  assert.equal(env.renders.at(-1).failed,true);
  assert.deepEqual(env.renders.at(-1).ids,[2]);
  env.answer=null;
  env.published=[3];
  await env.advance();
  assert.equal(env.calls.at(-1),'/api/today?ids=2,3,4');
  assert.deepEqual(env.renders.at(-1).ids,[3]);
});

test('儲存空間已滿也能在當前分頁沿用最新結果',async()=>{
  const env=fixture();
  await env.api.check([1]);
  env.storage.setItem=()=>{throw new Error('Quota exceeded');};
  env.published=[1];
  await env.api.check([1],true);
  assert.equal(env.api.saved()[1].count,1);
  await env.api.check([1]);
  assert.equal(env.calls.length,2);
});

test('還沒加入自己的節目不算讀取失敗，其他清單是空的才算',async()=>{
  const env=fixture();
  env.shows=[];
  assert.equal((await env.api.directory('list:mine')).length,0);
  await assert.rejects(env.api.directory('list:learn'),/暫時無法取得頻道清單/);
});
