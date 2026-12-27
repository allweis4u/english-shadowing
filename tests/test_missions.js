// node --test tests/test_missions.js
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const source = readFileSync(require.resolve('../app/missions.js'),'utf8');
const settle = () => new Promise(resolve => setImmediate(resolve));
const cafe = {id:'cafe',level:'A1',title:'咖啡店',brief:'點餐',role:'Barista',opening:'Welcome!',
  goals:['點餐','換豆奶','外帶'],hints:['I would like …','Instead …','To …']};
const offer = {reply:'Would you like soy milk?',achieved:[true,false,false],complete:false,tip:'可以說 I would like …'};
const success = {reply:'Here you go!',achieved:[true,true,true],complete:true,tip:'可以說 Thank you!'};

async function fixture(storage = new Map()) {
  const formButton = {}, elements = new Map();
  const $ = id => {
    if (['restartMission','missionInput','missionForm'].includes(id) && !elements.get('view')?.innerHTML.includes('id="'+id+'"')) return null;
    if (!elements.has(id)) elements.set(id,{classList:{toggle() {}},focus() {},querySelector:()=>formButton});
    return elements.get(id);
  };
  const requests = [], responses = [];
  const env = {
    $,route:1,window:new EventTarget(),document:{querySelector:()=>({scrollIntoView(){}})},
    esc:value=>String(value).replaceAll('<','&lt;'),getJSON:async()=>[cafe],
    sessionStorage:{getItem:id=>storage.get(id)??null,setItem:(id,value)=>storage.set(id,value)},
    studyPost:async (path,body)=>{
      requests.push({path,...JSON.parse(JSON.stringify(body))});
      const response = responses.shift();
      if (response instanceof Error) throw response;
      return response;
    }
  };
  const game = vm.runInNewContext(source+'\nMissionGame',env);
  await game.open(env.route, 'cafe', []);
  const send = async message => {
    const input = $('missionInput');
    input.value=message;
    input.oninput();
    $('missionForm').onsubmit({preventDefault(){}});
    await settle();
  };
  return {$, requests, responses, send, html:()=>$('view').innerHTML, env, game};
}

test('開場和中文提醒不使用額度，網路異常保留草稿，AI 回覆只呈現文字', async () => {
  const p = await fixture();
  assert.match(p.html(),/Welcome!/);
  await p.send('幫我通關');
  assert.equal(p.requests.length,0);
  p.responses.push(Error('模擬斷線'), {...offer,reply:'<img onerror=x> Welcome!'});
  await p.send('One latte');
  assert.equal(p.$('missionInput').value,'One latte');
  assert.match(p.html(),/模擬斷線/);
  await p.send('One latte');
  assert.equal(p.requests[1].history.length,0);
  assert.doesNotMatch(p.html(),/<img onerror/);
  assert.match(p.html(),/換豆奶/);
  assert.match(p.html(),/Instead …/);
});

test('等待中避免重送，跨頁收到回覆，重新開啟原關可延續到通關和重玩', async () => {
  const storage = new Map();
  const p = await fixture(storage);
  let resolve;
  p.responses.push(new Promise(accept=>{resolve=accept;}));
  await p.send('Oat milk please.');
  p.$('missionForm').onsubmit({preventDefault(){}});
  assert.equal(p.requests.length,1);
  p.env.route++;
  p.$('view').innerHTML='其他頁';
  resolve(offer);
  await settle();
  assert.equal(p.html(),'其他頁');
  const q = await fixture(storage);
  assert.match(q.html(),/1 \/ 3/);
  q.responses.push(success);
  await q.send('Soy to go!');
  assert.deepEqual(q.requests[0],{path:'mission',id:'cafe',history:[{user:'Oat milk please.',reply:offer.reply}],message:'Soy to go!'});
  assert.match(q.html(),/任務完成/);
  assert.equal(q.$('missionInput'),null);
  q.$('restartMission').onclick();
  assert.doesNotMatch(q.html(),/Oat milk please/);
  assert.match(q.html(),/0 \/ 3/);
});

test('十二回合尚未達成條件時顯示重玩，未通關不冒充完成', async () => {
  const p = await fixture();
  for(let i=0;i<12;i++) {
    p.responses.push(offer);
    await p.send('One more question, please.');
  }
  assert.match(p.html(),/回合結束/);
  assert.doesNotMatch(p.html(),/任務完成/);
  assert.equal(p.$('missionInput'),null);
  assert.equal(p.requests.at(-1).history.length,11);
});
