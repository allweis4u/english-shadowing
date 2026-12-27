// 午夜特快車。案情依人物排列及關鍵證詞產生，可重現同一局，無須網路或 AI。
const Detective = (() => {
  const names = ['Iris Bell','Miles Reed','Ada Shaw'];
  const roles = ['駐唱歌手','隨車記者','鐘錶師'];
  const titles = ['消失的藍鑽','紅蠟密約','最後一格底片'];
  const places = ['珠寶盒','桌上信件','車廂掛鐘','行李架'];
  const xy = [[19,74],[78,77],[50,20],[82,38]];
  const orders = [[0,1,2],[2,0,1],[1,2,0],[0,2,1],[2,1,0],[1,0,2]];
  const line = (q,answer,proof,confession) => ({q,answer,proof,confession});
  const clue = (label,en,zh) => ({label,text:[en,zh]});
  const cases = [
    (a,b,c,late) => ({
      brief:['The Northern Star diamond vanished from a locked box. Only one passenger was in this car at the moment of the theft. Two have lied. Who took it?',
             '「北極星」藍鑽從上鎖的盒中消失。失竊那一刻只有一名乘客在餐車。有兩人說了謊，誰偷了鑽石？'],
      clues:[
        clue('警報紙帶','The lid opened just once. The alarm recorded the theft at 11:20 p.m. It uses the dining car clock.',
              '盒蓋只開過一次。警報記下失竊時間為晚上 11:20，採用餐車掛鐘的時間。'),
        clue('茶水收據',a+' signed this receipt for tea served at a table in the dining car tonight.',
              a+' 在這張收據上簽了名，證明今晚曾坐在餐車內喝茶。'),
        clue('維修便箋','The dining car clock runs five minutes '+(late?'slow':'fast')+'. All witness statements use the correct station time.',
              '餐車掛鐘'+(late?'慢':'快')+'了五分鐘。所有人口供都用準確的車站時間。'),
        clue('寄存票根','Checked in by '+b+' in person at the dining car luggage rack tonight. One black suitcase.',
              '今晚由 '+b+' 本人在餐車的行李架寄放黑色行李箱一只。')
      ],
      testimony:[
        [line(['Did you come in for tea?','你有來這裡喝茶嗎？'],
          ['I haven’t set foot in the dining car all evening. I had tea in my cabin.','我整晚都沒踏進餐車。我在包廂裡喝的茶。'],1,
          ['Fine. I was here from 11:10 to 11:18. I was reading a private letter from my divorce lawyer.',
           '好吧，我 11:10 到 11:18 在這裡，當時正在讀離婚律師給我的私函。']),
         line(['Who was watching the box?','誰在看管盒子？'],['The guard left to help a sick passenger.','警衛去幫一位生病的乘客了。'])],
        [line(['What did you hear?','你聽到了什麼？'],['A glass shattered after half past eleven. I thought it was a window.','十一點半過後有玻璃碎裂聲，我還以為是窗戶。']),
         line(['Did you check any bags?','你有寄放行李嗎？'],['Both my bags have been in my cabin since we left.','從發車起，我兩件行李就一直放在包廂。'],3,
          ['You found the ticket. I was in this car from 11:22 to 11:30. There’s a fake passport in that case.',
           '你找到票根了。我 11:22 到 11:30 在餐車。那個行李箱裡有本假護照。'])],
        [line(['Where were you at the time?','那段時間你在哪裡？'],['In the lounge from eleven until midnight. Ask the pianist.','十一點到午夜我都待在交誼廳。不信就問鋼琴師。']),
         line(['Can we trust the clocks?','車上的鐘可信嗎？'],['I set my watch at the station. The clock in here has been off for days.','我在車站對過錶。這裡的鐘好幾天都不準了。'])]
      ],
      hint:'收據和寄存票根能證明誰來過餐車。掛鐘若走得快，實際時間就比鐘面早。',
      solution:late?['The clock was five minutes slow. At 11:20 on the dial it was really 11:25. Only '+b+' was in the car.',
                     '掛鐘慢了五分鐘，指向 11:20 時其實已是 11:25。當時只有 '+b+' 在餐車。']:
                    ['The clock was five minutes fast. At 11:20 on the dial it was really 11:15. Only '+a+' was in the car.',
                     '掛鐘快了五分鐘，指向 11:20 時其實是 11:15。當時只有 '+a+' 在餐車。'],
      confession:late?['The passport got me a new name. The diamond was going to buy me a new life.',
                      '假護照給了我新的名字。我本來指望那顆藍鑽能換來新的人生。']:
                     ['I owed my lawyer a fortune. I thought eight minutes would be enough to make my debts disappear.',
                      '我欠律師一大筆錢。我以為只要八分鐘就能讓債務一筆勾銷。'],
      reveal:'列車長在夾層裡找到藍鑽。',
      phrase:['set foot in','踏入','I never set foot in that room.']
    }),
    (a,b,c,late) => ({
      brief:['A secret treaty is gone. The thief hid it in a coat. Two passengers lied about their clothes. Work out which coat the camera saw.',
             '一份秘密條約失竊，小偷把它藏進了外套。兩名乘客隱瞞了穿著，你得查出鏡頭拍到的是哪件外套。'],
      clues:[
        clue('微型相機','The camera in the lid caught the thief. The coat had brass buttons and a '+(late?'square':'round')+' collar. The face is out of frame.',
             '盒蓋相機拍到小偷了。外套有黃銅鈕扣和'+(late?'方領':'圓領')+'，臉在畫面外。'),
        clue('裁縫親筆信','I lent '+a+' a coat for the entire evening. I still have their own jacket in my workshop.',
             '我借了一件外套給 '+a+' 穿一整晚。原本的那件還在我的工作間。'),
        clue('鐘旁的照片','The clock camera shows '+b+' exchanging coats with the porter at the start of dinner.',
             '掛鐘旁的相機拍到 '+b+' 在晚餐開始時和行李員交換外套。'),
        clue('衣物清冊','Blue: brass buttons, round collar. Green: brass buttons, square collar. Grey: silver buttons, '+(late?'square':'round')+' collar. Nobody changed after dinner began.',
             '藍色是黃銅扣、圓領。綠色是黃銅扣、方領。灰色是銀扣、'+(late?'方領':'圓領')+'。開飯後沒有人再換衣服。')
      ],
      testimony:[
        [line(['Did you see the treaty?','你看到條約了嗎？'],['I saw the red seal before dinner. It was still intact.','晚餐前我看過紅色封蠟，當時還完好。']),
         line(['Did you borrow a coat?','你有借外套嗎？'],['No. I’ve worn my own jacket all night. I never borrow clothes.','沒有。我整晚都穿自己的外套。我從不借衣服。'],1,
         ['I tore my jacket climbing a fence. The tailor lent me a blue coat. I wore it through dinner.','我翻柵欄時把外套勾破了。裁縫借了我一件藍外套，整頓晚餐我都穿著它。'])],
        [line(['Did you swap clothes with anyone?','你有跟誰交換衣服嗎？'],['I never traded coats with anyone on this train.','我從沒在這列車上跟誰交換過外套。'],2,
         ['I wanted to get into the staff car. I traded coats with the porter and wore the green one all through dinner.','我想混進員工車廂。我跟行李員換了外套，整頓晚餐都穿著那件綠色的。']),
         line(['Did the thief leave a trail?','小偷有留下痕跡嗎？'],['There was a fleck of red wax on the floor.','地上有一小片紅色封蠟。'])],
        [line(['What did you wear?','你穿什麼？'],['My grey coat. I polished every silver button this morning.','我的灰外套，今天早上才擦亮每顆銀鈕扣。']),
         line(['What about the porter?','那行李員呢？'],['He was on the platform during the theft. The guard was with him.','案發時他在月台上，警衛跟他在一起。'])]
      ],
      hint:'裁縫的信和鐘旁的照片記錄了換裝。比對相機和清冊時，鈕扣材質、領口形狀兩個條件都要符合。',
      solution:late?['Only the green coat had both brass buttons and a square collar. '+b+' got it from the porter.',
                     '只有綠外套同時有黃銅扣和方領。'+b+' 從行李員手上換來這一件。']:
                    ['Only the blue coat had both brass buttons and a round collar. '+a+' borrowed it from the tailor.',
                     '只有藍外套同時有黃銅扣和圓領。'+a+' 向裁縫借的正是這一件。'],
      confession:late?['The porter’s uniform got me past the guard. I just needed to keep that treaty from reaching the capital.',
                      '行李員的制服幫我混過了警衛。我只要讓密約送不到首都就行了。']:
                     ['The ambassador promised to pay off my debts. Who would think to search a borrowed coat?',
                      '大使答應替我還清債務。誰會想到要搜一件借來的外套呢？'],
      reveal:'警衛拆開外套內襯，紅色封蠟碎了一地。密約還在。',
      phrase:['trade … with','與某人交換','I traded seats with a friend.']
    }),
    (a,b,c,late) => ({
      brief:['Someone took a roll of film during a blackout. Two passengers are hiding where they sat. The camera captured one last frame.',
             '停電時有人偷走了一卷底片。兩名乘客隱瞞了自己坐的位置。相機留下了最後一格畫面。'],
      clues:[
        clue('盒底的車票','The first-class ticket under the lining belongs to '+a+'. It was punched on this very train.',
              '襯墊下的頭等車票屬於 '+a+'，票孔就是在本班列車上打的。'),
        clue('座位圖','One row faces the engine. Seats run from 14 at the front to 18 at the back. Seat 16 is the only empty seat.',
              '座位排成一列，全部面向車頭。最前面是 14 號，最後面是 18 號。唯一的空位是 16 號。'),
        clue('最後一格畫面','The reflection in the clock glass shows the thief taking the film while seated immediately '+(late?'behind':'in front of')+' the empty seat.',
              '掛鐘玻璃的倒影顯示，小偷拿走底片時正坐在空位的正'+(late?'後':'前')+'方，兩個位子相鄰。'),
        clue('改位登記單','The porter moved both '+b+' and their bags to a new seat just before the blackout. Signed by '+b+'.',
              '停電前，行李員把 '+b+' 和行李一起安置到新座位。單上有 '+b+' 的簽名。')
      ],
      testimony:[
        [line(['Which class were you in?','你坐哪一等車廂？'],['I only had a second-class ticket. I never went into first class.','我只有二等車票，從沒進過頭等車廂。'],0,
          ['I was travelling under another name. I sat in seat 15 in first class during the blackout.','我用化名搭車。停電時我坐在頭等車廂的 15 號。']),
         line(['When did it go dark?','什麼時候停電的？'],['Just as we entered the tunnel. It lasted less than a minute.','才進隧道就黑了，還不到一分鐘。'])],
        [line(['What was on the film?','底片拍到了什麼？'],['A photograph of someone handing a judge a thick envelope.','有人遞了一個厚信封給法官。']),
         line(['Did you move seats?','你換過座位嗎？'],['No. I stayed in seat 18 the whole trip. So did my bags.','沒有。我和行李從頭到尾都在 18 號座。'],3,
          ['I traded seats with the guard. I moved to seat 17 before the lights went out. I wanted to overhear a private conversation.','我和警衛交換了座位。熄燈前我換到了 17 號座，想偷聽別人談話。'])],
        [line(['Where were you sitting?','你坐哪個位子？'],['In seat 14 at the very front. I had a clear view of the door.','最前面的 14 號。我看得清楚門口。']),
         line(['Did the train turn around?','列車有掉頭嗎？'],['No. We faced the engine all the way from Raven Hill.','沒有。從渡鴉山出發後我們始終面向車頭。'])]
      ],
      hint:'車票及改位單能拆穿兩段證詞。先找空位，再看車頭方向。immediately 在這裡表示緊鄰。',
      solution:late?['The empty seat was 16. Immediately behind it was seat 17, where '+b+' sat after moving.',
                     '空位是 16 號，正後方是 17 號。'+b+' 剛好在停電前換到那裡。']:
                    ['The empty seat was 16. Immediately in front of it was seat 15, where '+a+' sat.',
                     '空位是 16 號，正前方是 15 號。'+a+' 在停電時坐在那裡。'],
      confession:late?['From seat 17 I heard the judge name his price. That little roll of film was worth more than this train.',
                      '我在 17 號座聽見法官開的價。那一小卷底片比整列火車還值錢。']:
                     ['The man handing over the envelope was my father. That photo could have ruined him.',
                      '遞出信封的人是我父親。那張照片足以毀了他。'],
      reveal:'警衛從座椅的破縫中取出底片。下一站，法官已經在月台上等了。',
      phrase:['immediately behind','緊貼在正後面','A taxi stopped immediately behind us.']
    })
  ];
  function build(caseIndex,variant) {
    const order=orders[variant%6], late=variant>=6;
    const data=cases[caseIndex](...order.map(i=>names[i]),late);
    const people=names.map((name,i)=>{
      const lines=data.testimony[order.indexOf(i)];
      if((variant+i)%2) lines.reverse();
      return {name,role:roles[i],lines};
    });
    return {...data,title:titles[caseIndex],people,culprit:order[late?1:0]};
  }
  function create(caseIndex,variant) {
    return {caseIndex,variant,found:[],asked:[],exposed:[],mistakes:0,verdict:null,hint:false};
  }
  const index=(i,max)=>Number.isInteger(i)&&i>=0&&i<max;
  const canAccuse=s=>s.exposed.length>0||s.mistakes>=3;
  function act(s,{type,person,line,clue}) {
    if(s.verdict!==null) return;
    if(type==='accuse' && index(person,3) && canAccuse(s)) {
      s.verdict=person;
      return 'closed';
    }
    if(s.mistakes>=3) return;
    if(type==='collect' && index(clue,4) && !s.found.includes(clue)) {
      s.found.push(clue);
      return 'found';
    }
    if(!index(person,3)||!index(line,2)) return;
    const key=person*2+line;
    if(type==='ask' && !s.asked.includes(key)) {
      s.asked.push(key);
      return 'asked';
    }
    if(type==='present' && s.asked.includes(key) && s.found.includes(clue) && !s.exposed.includes(person)) {
      if(build(s.caseIndex,s.variant).people[person].lines[line].proof===clue) {
        s.exposed.push(person);
        return 'exposed';
      }
      s.mistakes++;
      return 'miss';
    }
  }
  const storageKey='reader:midnight:v1';
  const blank=()=>({current:0,zh:false,files:[],best:[0,0,0],solved:0,streak:0});
  function load() {
    try {
      const d=JSON.parse(localStorage.getItem(storageKey));
      if(!d || !index(d.current,3) || !Array.isArray(d.files) || !Array.isArray(d.best) ||
        d.best.length!==3 || !d.best.every(n=>index(n,4)) ||
        !Number.isSafeInteger(d.solved) || !Number.isSafeInteger(d.streak)) return blank();
      d.files.forEach((s,i)=>{
        if(!s) return;
        if(s.caseIndex!==i || !index(s.variant,12) || !index(s.mistakes,4) ||
           !(s.verdict===null||index(s.verdict,3)) || !s.found.every(k=>index(k,4)) ||
           !s.asked.every(k=>index(k,6)) || !s.exposed.every(k=>index(k,3))) d.files[i]=null;
      });
      return d;
    } catch { return blank(); }
  }
  function stars(s) {
    if(s.verdict!==build(s.caseIndex,s.variant).culprit) return 0;
    return 1+Number(s.exposed.length===2)+Number(s.mistakes===0&&!s.hint&&s.found.length===4);
  }
  function pick(i,prev) {
    const pool=Array.from({length:12},(_,v)=>v).filter(v=>!prev||build(i,v).culprit!==build(i,prev.variant).culprit);
    return create(i,pool[Math.floor(Math.random()*pool.length)]);
  }
  function record() {
    const d=load();
    return {solved:d.solved,streak:d.streak,stars:d.best.reduce((a,b)=>a+b,0),played:!!d.files[d.current],
      ongoing:d.files[d.current]?.verdict===null};
  }
  const portrait=i=>`<span class="dt-face" style="background-position:${i*50}% center" aria-hidden="true"></span>`;
  function open() {
    const book=load(), view=$('view');
    let s,file,mode,person,topic,proof,selected,artifact,notice,storageFailed=false;
    function save() {
      try {localStorage.setItem(storageKey,JSON.stringify(book));}
      catch {storageFailed=true;}
    }
    function start(i,replacement) {
      book.current=i;
      s=book.files[i]=replacement||book.files[i]||pick(i);
      file=build(i,s.variant);
      mode=s.verdict!==null?'result':s.mistakes===3?'accuse':'intro';
      notice=''; person=topic=proof=artifact=selected=null;
      save();
      paint('scene');
    }
    const bi=pair=>`<span lang="en">${esc(pair[0])}</span>${book.zh?`<span class="dt-zh">${esc(pair[1])}</span>`:''}`;
    const btn=(action,text,css='',disabled=false)=>`<button type="button" class="${css}" data-dt="${action}" ${disabled?'disabled':''}>${text}</button>`;
    const identity=i=>`${portrait(i)}<span><strong>${names[i]}</strong><small>${roles[i]}</small></span>`;
    const tag=(id)=>String(id+1).padStart(2,'0');
    const clueName=id=>`<b>${tag(id)}</b> ${file.clues[id].label}`;
    const sceneDisabled=()=>s.verdict!==null||s.mistakes>=3;
    function ending() {
      const score=stars(s);
      return `<div class="dt-finale">
        <div class="dt-poster">${portrait(file.culprit)}
          <strong>${names[file.culprit]}</strong>
          <span class="dt-stamp">${score?'已逮捕':'逃逸中'}</span>
        </div>
        <div class="dt-last">
          <b>${score?'列車長的審訊紀錄':'遺落在月台的信'}</b>
          <p>${bi(file.confession)}</p>
          <span aria-label="獲得 ${score} 顆星">${'★'.repeat(score)+'☆'.repeat(3-score)}</span>
        </div>
      </div>`;
    }
    function scene() {
      const pins=xy.map(([x,y],i)=>{
        const found=s.found.includes(i);
        return `<button style="left:${x}%;top:${y}%" class="dt-pin ${found?'found':''} ${mode==='clue'&&artifact===i?'active':''}"
          aria-label="${found?'檢視':'調查'}${places[i]}" title="${places[i]}" data-dt="collect-${i}" ${sceneDisabled()?'disabled':''}>
          <span>${found?'✓':'+'}</span></button>`;
      }).join('');
      return `<div class="dt-stage">
        <div class="dt-scene" role="group" aria-label="餐車現場，四件可調查物品">
          <div class="dt-overlay">餐車現場　<em>◆</em>　物證 ${s.found.length} / 4</div>
          ${s.verdict!==null?ending():s.mistakes>=3?`<div class="dt-arrival">列車已到站</div>`:pins}
        </div>
        <div class="dt-sub"><b>盤問乘客</b><span>已揭穿 ${s.exposed.length} / 2 個謊言</span></div>
        <div class="dt-cast">${file.people.map((p,i)=>btn('talk-'+i,
          `${identity(i)}<small class="dt-status">${s.verdict!==null?(file.culprit===i?'真犯人':'已排除'):s.exposed.includes(i)?'已改口':s.asked.includes(2*i)||s.asked.includes(2*i+1)?'已詢問':s.mistakes===3?'未問話':'詢問 →'}</small>`,
          'dt-actor '+(mode==='talk'&&person===i?'selected ':'')+(s.exposed.includes(i)?'revealed':''),sceneDisabled())).join('')}</div>
      </div>`;
    }
    function intro() {
      return `<div class="dt-kicker">CASE FILE　 /　${tag(s.caseIndex)}</div>
        <h2>${file.title}</h2><p class="dt-quote">${bi(file.brief)}</p>
        <div class="dt-rule"></div>
        <ol class="dt-steps">
          <li class="${s.found.length?'done':''}">點餐車的 <b>＋</b> 搜集物證</li>
          <li class="${s.asked.length?'done':''}">選乘客，用英文問話</li>
          <li class="${s.exposed.length?'done':''}">出示矛盾物證，逼對方改口</li>
        </ol>
        <p class="dt-note">兩人說謊，只有一人犯案。出示錯誤證物三次，列車就會到站，必須指認。</p>
        ${s.hint?`<p class="dt-tip">${file.hint}</p>`:btn('hint','需要推理提示？','dt-link')}`;
    }
    function exhibit() {
      const c=file.clues[artifact];
      return `<div class="dt-kicker">EVIDENCE　 /　物證 ${tag(artifact)}</div>
        <h2>${c.label}</h2><p class="dt-quote">${bi(c.text)}</p>
        <div class="dt-stamp">已入卷</div>
        <div class="dt-rule"></div><p class="dt-note">找出和證物矛盾的說法。點一名乘客，選一句英文問他。</p>
        <div class="dt-inline">${names.map((n,i)=>btn('talk-'+i,n.split(' ')[0],'dt-choice')).join('')}</div>
        ${s.found.length<4?btn('scene','繼續搜查 ↑','dt-link'):btn('notes','翻閱全部物證 →','dt-link')}`;
    }
    function interview() {
      const p=file.people[person], revealed=s.exposed.includes(person);
      const current=p.lines[topic];
      const asked=i=>s.asked.includes(person*2+i);
      const corrected=current?.confession && revealed;
      return `<div class="dt-profile">${identity(person)}${revealed?'<span class="dt-stamp">已改口</span>':''}</div>
        <div class="dt-kicker">選一句問話</div>
        <div class="dt-options">${p.lines.map((l,i)=>btn('ask-'+i,
          `${bi(l.q)}${asked(i)?' <small>✓</small>':''}`,'dt-choice '+(i===topic?'selected':''))).join('')}</div>
        ${!current?'<p class="dt-note">問話不限次數。發現矛盾時，選擇要出示的物證。</p>':`
          <blockquote>${bi(current.answer)}</blockquote>
          ${corrected?`<div class="dt-kicker">新證詞 · 已核實</div><p class="dt-new">${bi(current.confession)}</p>`:
            revealed?btn('ask-'+p.lines.findIndex(l=>l.confession),'查看改口後的證詞 →','dt-link'):
            s.found.length?btn('compare','出示物證反駁這句 →','dt-dark'):btn('scene','回餐車尋找物證 ↑','dt-dark')}`}
        ${revealed?btn('notes','對照線索與新證詞 →','dt-link'):''}`;
    }
    function compare() {
      const l=file.people[person].lines[topic];
      return `<div class="dt-kicker">對質　 /　${names[person]}</div>
        <blockquote>${bi(l.answer)}</blockquote>
        <p class="dt-note">哪件物證能推翻這句話？先點選查看，再確認出示。</p>
        <div class="dt-evidence">${s.found.map(i=>btn('proof-'+i,clueName(i),'dt-choice '+(i===proof?'selected':''))).join('')}</div>
        ${proof!==null?`<div class="dt-excerpt">${bi(file.clues[proof].text)}</div>`:''}
        ${btn('present','確認出示物證','dt-dark',proof===null)}
        ${btn('back','← 繼續問話','dt-link')}`;
    }
    function notes(all=false) {
      const testimony=file.people.map((p,i)=>{
        const l=p.lines.find(x=>x.confession);
        if(l&&(all||s.exposed.includes(i))) return `<div class="dt-entry"><b>${p.name}　·　${file.clues[l.proof].label}</b>
          <del>${bi(l.answer)}</del><div>${bi(l.confession)}</div></div>`;
        const asked=p.lines.filter((_,j)=>s.asked.includes(i*2+j));
        return asked.length&&!all?`<div class="dt-entry"><b>${p.name}</b>${asked.map(x=>`<div>${bi(x.answer)}</div>`).join('')}</div>`:'';
      }).join('');
      const ids=all?[0,1,2,3]:s.found;
      return `<div class="dt-kicker">證詞比對</div>
        ${testimony||'<p class="dt-note">還沒有證詞，先選一名乘客問話。</p>'}
        <div class="dt-kicker">物證紀錄</div>${ids.map(i=>`<div class="dt-entry"><strong>${clueName(i)}</strong>
        <div>${bi(file.clues[i].text)}</div></div>`).join('')||'<p class="dt-note">到餐車裡點 ＋ 搜證。</p>'}`;
    }
    function accusation() {
      return `<div class="dt-kicker">FINAL CALL　 /　僅一次機會</div>
        <h2>${s.mistakes>=3?'列車已到站':'誰是犯人？'}</h2>
        <p class="dt-note">${s.mistakes>=3?'時間到了，只能根據手邊的證據做決定。':s.exposed.length<2?'還有一個謊言沒拆穿。可以繼續查，也可以現在指認。':'兩個人都說過謊。比對他們改口後的證詞，再決定要帶走誰。'}</p>
        <div class="dt-options">${names.map((_,i)=>btn('pick-'+i,identity(i),'dt-choice dt-profile '+(i===selected?'selected':''))).join('')}</div>
        ${btn('confirm',selected===null?'選擇要指認的乘客':'確認指認 '+names[selected],'dt-red',selected===null)}
        ${btn('notes','查看偵查筆記','dt-link')}`;
    }
    function result() {
      const score=stars(s), correct=score>0;
      return `<div class="dt-kicker">CASE CLOSED　 /　${'★'.repeat(score)+'☆'.repeat(3-score)}</div>
        <h2>${correct?'破案了！':'真犯人逃走了'}</h2>
        <div class="dt-profile">${identity(file.culprit)}<b class="dt-stamp">真犯人</b></div>
        ${correct?'':`<p class="dt-note">你指認了 ${names[s.verdict]}。</p>`}
        <p class="dt-quote">${bi(file.solution)}</p>
        <p class="dt-note">${correct?file.reveal:'列車離站時，真正的犯人已經消失在人群中。'}</p>
        <details class="dt-report"><summary>揭開兩個謊言與全部物證</summary>${notes(true)}</details>
        <div class="dt-entry"><b>${file.phrase[0]}　·　${file.phrase[1]}</b><div lang="en">${file.phrase[2]}</div></div>
        ${btn('next','下一案 · '+titles[(s.caseIndex+1)%3]+' →','dt-dark')}
        <div class="dt-inline">${btn('retry','重查同一局','dt-link')}${btn('reroll','換一組證詞','dt-link')}</div>`;
    }
    function files() {
      return `<div class="dt-kicker">ARCHIVE　 /　夜車卷宗</div><h2>選擇案件</h2>
        <div class="dt-options">${titles.map((t,i)=>{
          const f=book.files[i],label=!f?'未開案':f.verdict===null?'調查中':stars(f)?'已破案':'未破案';
          return btn('file-'+i,`<b>0${i+1}　${t}</b><small>${label}　${'★'.repeat(book.best[i])}</small>`,'dt-choice dt-file '+(s.caseIndex===i?'selected':''));
        }).join('')}</div>
        <p class="dt-note">各案分開存檔。完成後可換一組證詞，犯人與關鍵線索會跟著變。</p>
        <div class="dt-rule"></div><div class="dt-kicker">三星條件</div>
        <p class="dt-note">正確指認得一星。拆穿兩個謊言再得一星。集齊四件物證、零失誤且不用推理提示再得一星。開啟中文不扣星。</p>
        ${btn('resume','回到本案','dt-link')}`;
    }
    function panel() {
      if(mode==='files') return files();
      if(mode==='result') return result();
      if(mode==='notes') return notes()+btn('resume','返回案情','dt-link');
      if(mode==='clue') return exhibit();
      if(mode==='talk') return interview();
      if(mode==='compare') return compare();
      if(mode==='accuse') return accusation();
      return intro();
    }
    function paint(focus='') {
      const closed=s.verdict!==null;
      view.innerHTML=`<div class="dt" aria-label="午夜特快車">
        <div class="dt-bar">
          <a href="#games">← 遊戲室</a>
          <div class="dt-brand"><span>◆</span> 午夜特快車 <span>◆</span></div>
          ${btn('files','案件 0'+(s.caseIndex+1)+' ▾',mode==='files'?'on':'')}
          <button data-dt="zh" aria-pressed="${book.zh}" class="${book.zh?'on':''}">${book.zh?'中英對照 ✓':'中文對照'}</button>
        </div>
        <div class="dt-layout">
          ${scene()}
          <div class="dt-desk">
            <div class="dt-tools">
              ${btn('resume',closed?'結案報告':'案情',mode==='intro'||mode==='result'?'on':'')}
              ${!closed?btn('notes','偵查筆記',mode==='notes'?'on':''):''}
              <span title="出示錯誤證物三次列車就會到站">${closed?'已結案':`容錯　<b>${'◆'.repeat(3-s.mistakes)}${'◇'.repeat(s.mistakes)}</b>`}</span>
            </div>
            <section class="dt-paper" tabindex="-1" aria-label="案件進度">
              ${notice?`<div role="status" class="dt-notice ${notice==='miss'?'bad':''}">${notice==='miss'?
                (s.mistakes===3?'第三次失誤，列車已到站。':'這件物證無法推翻剛才那句話。還能失誤 '+(3-s.mistakes)+' 次。'):'拆穿謊言！列車長已核實新證詞。'}</div>`:''}
              ${panel()}
            </section>
            ${!closed&&mode!=='accuse'&&mode!=='files'?`<div class="dt-decision">${btn('accuse',canAccuse(s)?'指認嫌犯 →':'揭穿一個謊言後可指認','dt-main',!canAccuse(s))}</div>`:''}
            ${storageFailed?'<small>瀏覽器無法儲存進度，離開頁面後將遺失本局。</small>':''}
          </div>
        </div>
        <div class="dt-mobile">${btn('scene','↑ 回到餐車與乘客')}</div>
      </div>`;
      const game=view.querySelector('.dt');
      game.onclick=e=>{
        const button=e.target.closest('button[data-dt]');
        if(button&&!button.disabled) handle(button.dataset.dt);
      };
      if(!focus) return;
      const target=focus==='scene'?game.querySelector('.dt-stage'):game.querySelector('.dt-desk');
      const top=document.querySelector('.hbar').getBoundingClientRect().height;
      const rect=target.getBoundingClientRect();
      if(focus==='scene'||focus==='confirm') {
        window.scrollTo(0,0);
      } else if(rect.top<top || rect.top>window.innerHeight*.52) {
        window.scrollBy({top:rect.top-top-12,behavior:'instant'});
      }
      const current=game.querySelector('[data-dt="'+focus+'"]');
      const next=focus==='scene'&&!sceneDisabled()?game.querySelector('.dt-pin:not(.found),.dt-actor'):game.querySelector('.dt-paper');
      (current&&current.closest('.dt-desk')?current:next)?.focus({preventScroll:true});
    }
    function handle(action) {
      const [command,n]=action.split('-'), i=Number(n);
      notice='';
      switch(command) {
        case 'scene': return paint('scene');
        case 'zh': book.zh=!book.zh; break;
        case 'files': mode='files'; break;
        case 'file': return start(i);
        case 'resume': mode=s.verdict!==null?'result':s.mistakes>=3?'accuse':'intro'; break;
        case 'notes': mode='notes'; break;
        case 'hint': s.hint=true; break;
        case 'collect':
          artifact=i;
          act(s,{type:'collect',clue:i});
          mode='clue';
          break;
        case 'talk':
          person=i;
          topic=file.people[i].lines.findIndex((l,j)=>s.exposed.includes(i)?l.confession:s.asked.includes(i*2+j));
          mode='talk';
          break;
        case 'ask':
          topic=i;
          act(s,{type:'ask',person,line:topic});
          break;
        case 'compare': proof=null; mode='compare'; break;
        case 'proof': proof=i; break;
        case 'back': mode='talk'; break;
        case 'present':
          notice=act(s,{type:'present',person,line:topic,clue:proof});
          if(s.mistakes===3) {mode='accuse'; selected=null;}
          else if(notice==='exposed') mode='talk';
          else proof=null;
          break;
        case 'accuse': mode='accuse'; selected=null; break;
        case 'pick': selected=i; break;
        case 'confirm':
          if(act(s,{type:'accuse',person:selected})!=='closed') return;
          mode='result';
          if(stars(s)) {book.solved++; book.streak++;}
          else book.streak=0;
          book.best[s.caseIndex]=Math.max(book.best[s.caseIndex],stars(s));
          break;
        case 'retry': return start(s.caseIndex,create(s.caseIndex,s.variant));
        case 'reroll': return start(s.caseIndex,pick(s.caseIndex,s));
        case 'next': {
          const i=(s.caseIndex+1)%3, prev=book.files[i];
          return start(i,prev&&prev.verdict!==null?pick(i,prev):null);
        }
      }
      save();
      paint(action);
    }
    start(book.current);
  }
  return {open,record,build,create,act,stars};
})();
