const Study = (() => {
  const icons = {
    listen:'M3 14v-3a9 9 0 0118 0v3M3 14a2 2 0 012-2h2v8H5a2 2 0 01-2-2zM21 14a2 2 0 00-2-2h-2v8h2a2 2 0 002-2z',
    cards:'M3 7h14v14H3zM7 4h13v13M7 12h6M7 16h4',
    mission:'M3 4h14v10H9l-5 4v-4H3zM17 9h4v10h-2v3l-4-3h-5v-5M7 8h6m-6 3h3',
    play:'M7 4l13 8-13 8z', arrow:'M4 12h16m-7-7 7 7-7 7',
    cloze:'M3 4h18v13H10l-5 4v-4H3zM7 10h1m3 0h5m2 0h.1',
    story:'M12 6c-2-2-5-2-9-2v14c4 0 7 0 9 2 2-2 5-2 9-2V4c-4 0-7 0-9 2zM12 6v14',
    letters:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 17l2 2 5-5',
    order:'M3 6h3c5 0 7 12 12 12h3m-3-3 3 3-3 3M3 18h3q2 0 4-3m4-6q2-3 4-3h3m-3-3 3 3-3 3',
    flame:'M12 22c9 0 11-11 5-16 0 4-3 5-3 5 1-5-3-9-5-9 2 6-5 7-5 13 0 4 4 7 8 7z',
    clock:'M21 12a9 9 0 11-18 0 9 9 0 0118 0M12 7v5l4 2'
  };
  const icon = name => `<svg aria-hidden="true" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[name]}"/></svg>`;
  const games = {
    mission:['AI 對話任務','用英文對話闖關'],
    cloze:['猜空挑戰','三次機會猜出缺字'],
    letters:['五字母謎題','六次內猜出單字'],
    order:['句子拼圖','把字詞拼回原句']
  };
  const title = mode => mode==='listen' ? '聽力填空' : games[mode][0];
  const shuffle = list => {
    const a = [...list];
    for(let i=a.length-1;i>0;i--) {
      const j = Math.floor(Math.random()*(i+1));
      [a[i],a[j]]=[a[j],a[i]];
    }
    return a;
  };
  function best(mode, score=0) {
    const k='best-'+mode;
    const top=Math.max(+pref(k,0),score);
    if(score) localStorage[k]=top;
    return top;
  }
  function gameList() {
    const progress=Detective.record();
    return `<a class="dt-feature" href="#detective">
      <div><span class="dt-genre">英文推理　 /　全 3 案</span><b>午夜特快車</b>
        <p>三名乘客，兩個謊言。登上夜車，找出唯一的犯人。</p></div>
      <span class="dt-faces" aria-hidden="true">${[0,50,100].map(pos=>`<span class="dt-face" style="background-position:${pos}% center"></span>`).join('')}</span>
      <span class="dt-play">${progress.ongoing?'繼續調查':progress.played?'查看案件':'登車辦案'} ${icon('arrow')}</span></a>
      <a class="game adventure" href="#adventure"><span class="glyph">${icon('story')}</span>
        <div><strong>單字冒險</strong><small>用你收藏的單字編成互動故事，由你決定劇情</small></div>${icon('arrow')}</a>
      <div class="game-list">${Object.entries(games).map(([k,[name,desc]])=>`
      <a class="game ${k}" href="#${k}"><span class="glyph">${icon(k)}</span>
        <div><strong>${name}</strong><small>${desc}</small></div>${icon('arrow')}</a>`).join('')}</div>`;
  }
  function section(name,link='',label='') {
    return `<div class="section"><h2>${name}</h2>${link?`<a href="${link}">${label} ${icon('arrow')}</a>`:''}</div>`;
  }
  const gameBack = '<a href="#games">← 遊戲室</a>';
  const homeBack = '<a href="#today">← 今日學習</a>';
  function stage(nav,name,html) {
    $('view').innerHTML=`<div class="study"><div class="crumb">${nav}<b>${name}</b></div><section class="arena">${html}</section></div>`;
  }
  function choice(list,cur) {
    return `<label class="source">練習素材<select id="source">${opts(list.map(s=>[s.id,s.title]),cur)}</select></label>`;
  }
  function report(e) {
    const status=$('feedback');
    if(status) status.textContent=e.message;
  }

  async function daily(my,d) {
    const all=await getJSON('/api/review');
    if(my!==route) return;
    const deck=d.cards.map(c=>({...c, item:all[c.kind].find(x=>x.id===c.id)})).filter(c=>c.item);
    let index=0;
    function next() {
      stopAll();
      const card=deck[index];
      if(!card) {
        const empty=!d.saved;
        stage(homeBack,'每日複習',`<div class="finish"><h2>${empty?'先來收藏第一個單字':index?`完成 ${index} 張複習卡`:'今天已經複習完了'}</h2>
          <p>${empty?'在跟讀頁點一下單字，或按右邊的圓圈標記段落，就會出現在這裡。':
          d.due>index?`還有 ${d.due-index} 張到期，想繼續嗎？`:`下次複習日　${d.next||'依熟悉程度安排'}`}</p>
          ${empty?`<a class="primary" href="/ep/${d.sample}">打開入門短篇</a>`:d.due>index?'<button id="more" class="primary">繼續複習</button>':'<a class="primary" href="#today">回今日學習</a>'}
          <a class="ghost" href="#review">全部收藏</a></div>`);
        if($('more')) $('more').onclick=render;
        return;
      }
      const v=card.item, def=v.def||{}, sentence=v.sentence||v.text||'', ep=all.episodes[v.ep];
      const recall=card.kind==='marks'&&v.clip&&!v.zh;
      stage(homeBack,'每日複習',`<div class="round"><b>${card.kind==='marks'?'標記段落':'單字與片語'}</b><span>${index+1} / ${deck.length}</span></div>
        <progress value="${index}" max="${deck.length}"></progress>
        <div class="flash"><h2>${esc(recall?'聽原音，試著說出這一段':v.word||sentence)}</h2>
        ${v.word?`<p>${hl(sentence,v.word)}</p>`:''}
        ${v.clip?'<button id="replay">▶ 播放原句</button>':''}
        <a class="ghost" href="/ep/${esc(v.ep)}?t=${Number(v.t)||0}">回到原文</a></div>
        <button id="reveal" class="primary">顯示解答</button><div id="answer" hidden>
        <div class="answer-box">${def.zh||v.zh||recall?`<strong data-content>${esc(def.zh||v.zh||sentence)}</strong>`:'<strong>尚無中文解釋，可查看原句解析</strong>'} ${esc(v.kk||'')}
        <div>${esc(def.en||'')}</div>${(def.ex||[]).map(x=>`<p>${esc(x.en)}<br><span data-content>${esc(x.zh)}</span></p>`).join('')}
        ${sentence?'<button id="syntax">AI 文法解析</button>':''}</div>
        <div class="grades">${['again','hard','good'].map((grade,i)=>`<button data-grade="${grade}">${['忘記了','不太熟','記得'][i]}<small>${card.intervals[i]} 天後</small></button>`).join('')}</div></div>
        <p id="feedback" role="status"></p>`);
      if($('replay')) $('replay').onclick=()=>playClip(v,ep);
      $('reveal').onclick=()=>{ $('reveal').hidden=true; $('answer').hidden=false; };
      if($('syntax')) $('syntax').onclick=()=>showGrammar(sentence);
      const buttons=document.querySelectorAll('[data-grade]');
      buttons.forEach(b=>b.onclick=async()=>{
        buttons.forEach(x=>x.disabled=true);
        try {
          const res=await studyPost('grade',{day:d.day,kind:card.kind,id:card.id,grade:b.dataset.grade});
          if(my!==route) return;
          if(!d.next||res.due<d.next) d.next=res.due;
          index++; next();
        } catch(e) { if(my===route){report(e);buttons.forEach(x=>x.disabled=false);} }
      });
    }
    next();
  }

  const token = /[a-z]+(?:['’][a-z]+)?/gi;
  function gaps(text) {
    const words=[...text.matchAll(token)];
    return words.filter(m=>m[0].length>=3 && !/^(the|and|but|this|that|you|for|are|was|can|has|had|will|with)$/i.test(m[0]));
  }
  const normalize = s=>s.trim().toLowerCase().replaceAll('’',"'");
  function puzzle(text) {
    const words=text.split(/\s+/);
    const size=Math.ceil(words.length/8), pieces=[];
    for(let i=0;i<words.length;i+=size) pieces.push(words.slice(i,i+size).join(' '));
    const mixed=shuffle(pieces);
    if(mixed.join(' ')===text) mixed.push(mixed.shift());
    return mixed;
  }
  async function sentenceGame(my,d,mode,arg) {
    const listen=mode==='listen', order=mode==='order';
    const source=d.sources.find(x=>x.id===arg)||d.sources[0];
    const data=await getJSON('/api/exercises/'+source.id);
    if(my!==route) return;
    const eligible=data.items.filter(q=>q.text.split(/\s+/).length>=3 && q.text.length<=280 && (order||gaps(q.text).length));
    let pool=shuffle(eligible);
    if(listen) pool.sort((a,b)=>Number(data.done.includes(a.key))-Number(data.done.includes(b.key)));
    if(order) pool.sort((a,b)=>Number(b.miss)-Number(a.miss));
    const count=listen ? Math.min(5,Math.max(0,5-(d.modes.listen?.total||0))||5) : 5;
    if(order && retryDeck?.id===source.id) {
      pool=pool.filter(q=>retryDeck.keys.includes(q.key)); retryDeck=null;
    }
    const deck=pool.slice(0,count);
    let n=0, score=0, correct=0, streak=0, errors=[];
    function shell(html) {
      stopAll();
      stage(listen?homeBack:gameBack,title(mode),choice(d.sources,source.id)+html);
      $('source').onchange=e=>{location.hash=mode+'/'+e.target.value;};
    }
    function next() {
      const q=deck[n];
      if(!q) {
        if(!deck.length) {
          shell(`<div class="finish"><h2>沒有適合的句子</h2><a class="primary" href="#${mode}/${d.sample}">試試入門短篇</a></div>`);
          return;
        }
        const high=best(mode,score);
        shell(`<div class="finish"><h2>答對 ${correct} / ${deck.length} 題</h2>
          <p>本局 ${score} 分　·　此裝置最高 ${high} 分</p>
          <button id="again" class="primary">再玩一局</button>
          ${errors.length&&!order?'<button id="retry">錯題變拼圖</button>':''}
          <a class="ghost" href="#today">回今日學習</a></div>
          ${errors.length?'<h3>再聽一次</h3>':''}
          ${errors.map((x,i)=>`<button class="miss" data-miss="${i}">▶　${esc(x.text)}</button>`).join('')}`);
        $('again').onclick=render;
        if($('retry')) $('retry').onclick=()=>{ retryDeck={id:source.id,keys:errors.map(x=>x.key)};location.hash='order/'+source.id; };
        document.querySelectorAll('[data-miss]').forEach(b=>b.onclick=()=>playClip(errors[+b.dataset.miss],data));
        return;
      }
      let tries=0, hints=0, locked=false;
      const choices=gaps(q.text);
      const match=choices[Math.floor(Math.random()*choices.length)];
      const answer=order?q.text:match[0];
      const pieces=order?puzzle(q.text):[], picked=[];
      shell(`<div class="round"><b>第 ${n+1} / ${deck.length} 題</b><span>${score} 分　·　連對 ${streak} 題</span></div>
        <progress value="${n}" max="${deck.length}"></progress>
        <div class="cue">
          <button id="hear">${icon('listen')} ${listen?'播放原音':'聽原音'}</button>
          <button id="slow">慢速 0.75×</button>
          <small>${order?'依序選字，再點一次可移回':listen?'聽完填入缺少的單字，不分大小寫':'三次機會，每用一個提示扣 10 分'}</small>
        </div>
        <form id="attempt">
          ${order?'<div id="picked" class="pieces"></div><div id="bank" class="pieces"></div>':
          `<div class="sentence">${esc(q.text.slice(0,match.index))}<input id="guess" aria-label="缺少的單字" spellcheck="false" autocomplete="off" autocapitalize="off" maxlength="64" placeholder="${listen?'…':'_'.repeat(answer.length)}" style="width:${Math.max(6,answer.length+2)}ch">${esc(q.text.slice(match.index+answer.length))}</div>`}
          <div id="lettersHint"></div><div id="feedback" role="status"></div>
          <div class="actions" id="checks"><button class="primary" id="check">確認答案</button>
            ${!listen&&!order?'<button type="button" id="hint">提示字母</button>':''}
            <button type="button" id="skip">看答案</button></div>
        </form>
        <div id="result" aria-live="polite"></div>`);
      function replay(rate) {
        stopAll(); player.playbackRate=rate;
        playClip(q,data);
      }
      $('hear').onclick=()=>replay(1);
      $('slow').onclick=()=>replay(.75);
      if(order) {
        const paint=()=>{
          const piece=i=>`<button type="button" data-piece="${i}">${esc(pieces[i])}</button>`;
          $('picked').innerHTML=picked.map(piece).join('')||'<small>在這裡拼出原句</small>';
          $('bank').innerHTML=pieces.map((_,i)=>picked.includes(i)?'':piece(i)).join('');
          $('check').disabled=picked.length!==pieces.length;
          document.querySelectorAll('[data-piece]').forEach(b=>b.onclick=()=>{
            if(locked) return;
            const i=+b.dataset.piece, j=picked.indexOf(i);
            if(j<0) picked.push(i); else picked.splice(j,1);
            paint();
          });
        };
        paint();
      } else {
        if($('hint')) $('hint').onclick=()=>{
          hints++;
          $('guess').placeholder=answer.slice(0,hints)+'_'.repeat(answer.length-hints);
          $('lettersHint').textContent='提示　'+$('guess').placeholder;
          $('hint').disabled=hints>=Math.min(5,answer.length-1);
          $('guess').focus();
        };
        if(matchMedia('(min-width: 720px)').matches) $('guess').focus({preventScroll:true});
      }
      $('skip').onclick=()=>finish(false);
      $('attempt').onsubmit=e=>{
        e.preventDefault();
        if(locked) return;
        const value=order?picked.map(i=>pieces[i]).join(' '):$('guess').value;
        if(!value.trim()) return;
        if(normalize(value)===normalize(answer)) return finish(true);
        tries++;
        if(tries>=(listen?1:3)) return finish(false);
        $('feedback').textContent=`再試一次，還有 ${3-tries} 次機會。`;
        if(!order) $('guess').select();
      };
      async function finish(ok) {
        if(locked) return;
        locked=true;
        const points=ok?Math.max(10,100-tries*20-hints*10):0;
        $('checks').hidden=true; $('lettersHint').hidden=true;
        $('feedback').textContent='儲存中…';
        if(!order) $('guess').disabled=true;
        try { await studyPost('activity',{mode, question:q.key, correct:ok, points}); }
        catch(e) {
          if(my!==route) return;
          report(e); locked=false; $('checks').hidden=false; $('lettersHint').hidden=false; if(!order) $('guess').disabled=false;
          return;
        }
        if(my!==route) return;
        if(ok){correct++; streak++;}else{streak=0;errors.push(q);}
        score+=points;
        $('feedback').textContent='';
        $('result').innerHTML=`<div class="answer-box"><strong>${ok?`答對了！ +${points} 分`:`正解　${esc(answer)}`}</strong>
          ${!ok&&order?'':`<p>${esc(q.text)}</p>`}</div>
          <div class="actions"><button class="primary" id="next">${n+1===deck.length?'看成績':'下一題'} →</button>
          <button id="syntax">AI 文法解析</button>
          <a class="ghost" href="/ep/${source.id}?t=${q.clip[0]}">跟讀原句</a></div>`;
        $('syntax').onclick=()=>showGrammar(q.text);
        $('next').onclick=()=>{n++;next();};
        $('next').focus();
      }
    }
    next();
  }
  let retryDeck=null;

  const bank='train bread night river water light sound earth music piano chair sleep dream place voice books close smile house stone apple green world phone paper plant watch table story today teach learn bring happy early fresh quiet speak right point beach cloud fruit space heart share sweet brown black white drink round small carry laugh glass magic break clean south north dance tower never sugar start clear later money skill first field'.split(' ');
  // 先消耗完全命中，再分配位置不符的字母，避免重複字母多給線索。
  function clues(target,guess) {
    const rest=target.split(''), colors=Array(5).fill('no');
    for(let i=0;i<5;i++) if(target[i]===guess[i]) {colors[i]='yes';rest[i]='';}
    for(let i=0;i<5;i++) if(colors[i]==='no'){
      const j=rest.indexOf(guess[i]);
      if(j>=0) {colors[i]='near';rest[j]='';}
    }
    return colors;
  }
  function letters(my,d) {
    const favorites=d.words.filter(w=>/^[a-z]{5}$/.test(w));
    const key='reader-letters';
    let state;
    try {state=JSON.parse(localStorage[key]);}catch{}
    function start() {
      const list=favorites.filter(w=>w!==state?.answer);
      const answer=shuffle(list.length?list:bank.filter(w=>w!==state?.answer))[0];
      state={answer,guesses:[],day:d.day}; save();
    }
    function save(){localStorage[key]=JSON.stringify(state);}
    if(state?.day!==d.day || !/^[a-z]{5}$/.test(state.answer)||!Array.isArray(state.guesses)) start();
    function draw() {
      const {guesses,answer}=state;
      const won=guesses.includes(answer), end=won||guesses.length>=6;
      const labels={yes:'位置正確',near:'位置不對',no:'未命中'};
      const keys={}, points=won?110-guesses.length*10:0;
      const rows=Array.from({length:6},(_,n)=>{
        const word=guesses[n]||'     ',colors=clues(answer,word);
        return `<div>${word.split('').map((c,i)=>{
          const color=guesses[n]?colors[i]:'';
          if(c!==' ' && (!keys[c]||color==='yes'||keys[c]==='no'))keys[c]=color;
          return `<span class="${color}" aria-label="${c} ${labels[color]||''}">${c}</span>`;
        }).join('')}</div>`;
      }).join('');
      stage(gameBack,title('letters'),`<div class="round"><b>${favorites.includes(answer)?'來自你的收藏':'日常字庫'}</b><span>最高 ${best('letters',points)} 分</span></div>
        <div class="key-guide"><i class="yes"></i>位置對 <i class="near"></i>位置錯 <i class="no"></i>未命中</div>
        <div class="tiles">${rows}</div>
        <form id="attempt" class="actions"><input id="letterInput" aria-label="五個英文字母" placeholder="輸入五個字母" maxlength="5" autocomplete="off" spellcheck="false">
        <button class="primary">送出</button></form><div id="feedback" role="status"></div>
        <div class="keyboard">${['qwertyuiop','asdfghjkl','zxcvbnm'].map((row,i)=>`<div>${[...row].map(c=>`<button class="${keys[c]||''}" data-letter="${c}">${c}</button>`).join('')}${i===2?'<button data-letter="back" aria-label="刪除字母">⌫</button>':''}</div>`).join('')}</div>
        <div class="actions" id="endgame"></div>`);
      if(end){
        $('attempt').hidden=true;
        $('feedback').textContent=`${won?'猜中了！':'答案是'} ${answer.toUpperCase()}　${points} 分`;
        $('endgame').innerHTML='<button id="newgame" class="primary">換一個單字</button><button id="pronounce">聽發音</button>';
        $('newgame').onclick=()=>{start();draw();};
        $('pronounce').onclick=()=>say(answer,$('pronounce'));
        return;
      }
      const input=$('letterInput');
      input.oninput=()=>{input.value=input.value.replace(/[^a-z]/gi,'');};
      document.querySelectorAll('[data-letter]').forEach(b=>b.onclick=()=>{
        if(input.disabled) return;
        const c=b.dataset.letter;
        input.value=c==='back'?input.value.slice(0,-1):(input.value+c).slice(0,5);
      });
      if(matchMedia('(min-width:720px)').matches) input.focus({preventScroll:true});
      $('attempt').onsubmit=async e=>{
        e.preventDefault();
        const word=input.value.toLowerCase();
        if(input.disabled) return;
        if(!/^[a-z]{5}$/.test(word)) return report(Error('請輸入五個英文字母。'));
        if(guesses.includes(word)) return report(Error('這個字猜過了，換一個吧！'));
        input.disabled=true;
        try {
          if(word!==answer&&!bank.includes(word)&&!(await getJSON('/api/word/'+word)).valid) throw Error('字典查不到這個字，請再試一次。');
          if(my!==route)return;
          if(word===answer||guesses.length===5) await studyPost('activity',{mode:'letters',question:answer,correct:word===answer,points:100-guesses.length*10});
          guesses.push(word); save();
          if(my===route) draw();
        }catch(e){if(my===route){report(e);input.disabled=false;input.focus();}}
      };
    }
    draw();
  }

  function calendar(d) {
    const [year,month,today]=d.day.split('-').map(Number);
    const start=new Date(year,month-1,1).getDay(), last=new Date(year,month,0).getDate();
    const date=(options,when)=>when.toLocaleDateString(I18n.locale,options);
    let days=Array.from({length:7},(_,i)=>`<small>${date({weekday:'narrow'},new Date(2023,0,i+1))}</small>`).join('')+'<span></span>'.repeat(start);
    for(let i=1;i<=last;i++) {
      const key=d.day.slice(0,8)+String(i).padStart(2,'0'), info=d.history[key];
      days+=`<button class="${i===today?'now ':''}${info?'active':''}" data-date="${key}" ${i>today?'disabled':''}>${i}</button>`;
    }
    return `<div class="calendar panel"><div class="round"><h2>學習日曆</h2><span>${date({year:'numeric',month:'long'},new Date(year,month-1,1))}</span></div><div class="days">${days}</div><small id="daydata"></small></div>`;
  }
  function dashboard(my,d) {
    const active=d.history[d.day]||{}, minutes=Math.floor((active.seconds||0)/60);
    const ongoing=d.sources.filter(x=>x.pos>0 && x.pos<x.duration*.97);
    const current=ongoing[0]||d.sources[0];
    const intro=current.id===d.sample;
    const challenge=(type,name,num,total,href)=>`<a class="task ${type}" href="#${href}">
      <span class="symbol">${icon(type)}</span><div><strong>${name}</strong><progress value="${Math.min(num,total)}" max="${total}"></progress></div>
      <span>${Math.min(total,num)} / ${total}</span>${icon('arrow')}</a>`;
    const levels=Object.entries(Episodes.bands);
    $('view').innerHTML=`<div class="study dashboard">
      <div class="intro"><h2>今日學習</h2><span>${new Date(d.day+'T12:00:00').toLocaleDateString(I18n.locale,{month:'long',day:'numeric',weekday:'long'})}</span>
      <div class="metrics"><span>${icon('flame')} 連續 <b>${d.streak}</b> 天</span><span>${icon('clock')} 收聽 <b>${minutes}</b> 分鐘</span><span>${icon('cards')} 待複習 <b>${d.due}</b> 張</span></div></div>
      <div class="dashboard-row">
        <section class="hero ${intro?'sample':''}">
          <div class="hero-art"></div>
          <div class="hero-content">
            <div class="kicker">${icon('listen')} ${ongoing.length?'繼續跟讀':intro?'入門短篇':'開始跟讀'}　·　${fmtT(current.duration)}</div>
            <h2 title="${esc(current.title)}">${esc(current.title)}</h2>
            <p>${intro?'回家的末班車　·　日常英語':esc(current.show)}</p>
            ${ongoing.length?`<div class="resume"><progress value="${current.pos}" max="${current.duration}"></progress><small>${fmtT(current.pos)} / ${fmtT(current.duration)}</small></div>`:''}
            <a class="primary" href="/ep/${current.id}">${icon('play')} ${ongoing.length?'繼續跟讀':'開始跟讀'}</a>
          </div>
        </section>
        <section class="panel challenges">
          <div class="round"><h2>每日挑戰</h2><small>得分 ${active.score||0}</small></div>
          ${challenge('listen','聽力填空',d.modes.listen?.total||0,5,'listen/'+current.id)}
          ${challenge('cards','每日複習',active.reviews||0,Math.min(10,d.due+(active.reviews||0))||10,'daily')}
          <small>${d.saved?`已收藏 ${d.saved} 項，今天還有 ${d.due} 張待複習。`:'點選逐字稿中的單字，就能加入複習。'}</small>
        </section>
      </div>
      ${ongoing.length>1?`<div class="recent">${ongoing.slice(1,4).map(s=>`<a href="/ep/${s.id}">▶　${esc(s.title)}　·　${fmtT(s.pos)}</a>`).join('')}</div>`:''}
      <div class="section updates-heading"><h2>今日更新</h2>
        <small id="todayStatus" role="status"></small><button id="refreshToday">立即更新</button></div>
      <div id="todayList" class="updates"></div>
      ${section('遊戲室','#games','全部遊戲')+gameList()}
      <div class="dashboard-row lower">
        <section class="panel recs"><div class="round"><h2>推薦頻道</h2><select class="level" id="level" aria-label="我的英文程度">${opts(levels,pref('level','learn'))}</select></div>
          <div id="recList" class="grid"><small>載入中…</small></div>
          <a href="#channels">瀏覽所有頻道 ${icon('arrow')}</a>
        </section>${calendar(d)}
      </div></div>`;
    if(!intro&&current.art) {
      const img=new Image(); img.alt=''; img.src=current.art;
      img.onerror=()=>img.remove();
      document.querySelector('.hero-art').append(img);
    }
    const showDay=key=>{
      const v=d.history[key]||{};
      $('daydata').textContent=`${+key.slice(-2)} 日　收聽 ${fmtT(v.seconds||0)} · 複習 ${v.reviews||0} 張 · 練習 ${v.played||0} 題`;
    };
    showDay(d.day);
    document.querySelectorAll('[data-date]').forEach(b=>b.onclick=()=>{
      document.querySelectorAll('[data-date]').forEach(x=>x.classList.toggle('chosen',x===b));
      showDay(b.dataset.date);
    });
    const load=()=>{
      const value=$('level').value;
      localStorage.level=value;
      $('recList').innerHTML='<small>載入中…</small>';
      $('refreshToday').onclick=ChannelData.watch({
        src:'list:'+value, recent:d.recentChannels||[],
        onShows(shows) {
          $('recList').innerHTML=shows?.slice(0,4).map(s=>`<a class="channel-card" href="#channel/${s.id}/${value}" title="${esc(s.name)}">
            <img src="${esc(s.art)}" alt=""><div class="n">${esc(s.name)}</div><div class="a">${esc(s.author)}</div></a>`).join('')||'<small>暫時無法取得推薦，請稍後再試。</small>';
        },
        onToday(shows,state) {
          todayStatus(state);
          $('todayList').innerHTML=shows.map(s=>`
            <a class="update-card" href="#channel/${s.id}/today" title="${esc(s.name)} · ${esc(s.latest.title)}">
              <img src="${esc(s.art)}" alt="" onerror="this.style.visibility='hidden'">
              <div><strong>${esc(s.name)}</strong>
                <small><span>${s.isRecent?'最近收聽':'推薦'}</span> · ${ChannelData.time(s.latest.pub)}${s.count>1?' · '+s.count+' 集':''}</small></div>
              <div class="update-title">${esc(s.latest.title)}</div>
            </a>`).join('')||`<small class="no-updates">${todayEmpty(state)}</small>`;
        }
      });
    };
    $('level').onchange=load; load();
  }

  async function open(my,tab,arg) {
    if(tab==='detective') return Detective.open();
    if(tab==='adventure') return Adventure.open(my,arg);
    $('view').innerHTML='<div class="empty">讀取練習中…</div>';
    const d=await getJSON('/api/study');
    if(my!==route) return;
    if(tab==='daily') return daily(my,d);
    if(tab==='mission') return MissionGame.open(my,arg,d.missions || []);
    if(tab==='letters') return letters(my,d);
    if(tab==='games'){
      const detective=Detective.record();
      $('view').innerHTML=`<div class="study">${section('遊戲室','#today','回今日學習')}${gameList()}
        ${section('我的遊戲紀錄')}<div class="records">
          <a href="#detective"><b>午夜特快車</b><span>累計破案 ${detective.solved} 次</span><span>連勝 ${detective.streak} 次</span><span>★ ${detective.stars} / 9</span></a>
          ${Object.keys(games).map(k=>`<a href="#${k}"><b>${title(k)}</b>${k==='mission'
          ? `<span>今日通關 ${d.modes.mission?.correct||0} 關</span><span>累計通關 ${d.missions?.length||0} 關</span>`
          : `<span>今日答對 ${d.modes[k]?.correct||0} 題</span><span>本機最高 ${best(k)} 分</span>`}</a>`).join('')}</div>
        ${section('用自己的教材練習')}
        <div class="records" id="materials"></div></div>`;
      const page=Pager($('materials'),10,()=>paint());
      const paint=()=>{ $('materials').innerHTML=page.slice(d.sources).map(s=>`<div><b>${esc(s.title)}</b><a href="#listen/${s.id}">聽力填空</a><a href="#cloze/${s.id}">猜空</a><a href="#order/${s.id}">拼圖</a></div>`).join(''); };
      paint();
      return;
    }
    if(tab==='today') return dashboard(my,d);
    return sentenceGame(my,d,tab,arg);
  }
  return {open};
})();
