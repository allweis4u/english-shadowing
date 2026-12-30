// 同一頻道出現在不同的程度、排行榜或最近收聽時，共用上次成功檢查的時間。
const ChannelData = (() => {
  const ttl = 15 * 60000, directoryTTL = 6 * 3600000;
  const key = 'podcast:today:v1', fallback = new Map(), pending = new Map(), retry = new Set();
  const validId = id => Number.isSafeInteger(id) && id > 0 && id < 1e12;
  function taiwan(value) {
    const ms = new Date(value).getTime();
    const date = new Date(ms + 8*3600000);
    return Number.isFinite(date.getTime()) ? date.toISOString() : '';
  }
  const day = (value=Date.now()) => taiwan(value).slice(0,10);
  const time = value => taiwan(value).slice(11,16);
  const isToday = value => day(value)===day() && new Date(value).getTime()<=Date.now();

  function read(k) {
    if(fallback.has(k)) return fallback.get(k);
    try { return JSON.parse(localStorage.getItem(k)); }
    catch { return null; }
  }
  function write(k,value) {
    try { localStorage.setItem(k, JSON.stringify(value)); fallback.delete(k); }
    catch { fallback.set(k,value); }
  }
  function directoryCache(src) {
    const entry = read('podcast:shows:v1:'+src);
    if (Array.isArray(entry?.shows) && entry.shows.length && entry.shows.every(s=>validId(s?.id) && Array.isArray(s.levels))) return entry;
  }
  async function directory(src, force=false) {
    const old = directoryCache(src);
    if (!force && old && old.checkedAt<=Date.now() && Date.now()-old.checkedAt<directoryTTL) return old.shows;
    if (!pending.has(src)) {
      const request = getJSON('/api/shows?src='+encodeURIComponent(src)+(force?'&refresh=1':''))
        .then(data=>{
          const shows = data.filter(s=>validId(s.id)).map(({id,name,art,author,rank,levels=[]})=>({id,name,art,author,rank,levels}));
          if (!shows.length && src === 'list:mine') return shows;   // 還沒加入節目，不是讀取失敗
          if (!shows.length) throw new Error('暫時無法取得頻道清單，請稍後重試。');
          write('podcast:shows:v1:'+src,{shows,checkedAt:Date.now()});
          return shows;
        }).finally(()=>pending.delete(src));
      pending.set(src,request);
    }
    return pending.get(src);
  }

  function valid(row) {
    return validId(row?.id) && Number.isFinite(row.checkedAt) && day(row.checkedAt)===day()
      && Number.isInteger(row.count) && row.count>=0
      && (!row.count || (typeof row.latest?.title==='string' && isToday(row.latest.pub)));
  }
  function saved() {
    const result = {};
    for (const row of Object.values(read(key)||{})) if(valid(row)) result[row.id]=row;
    return result;
  }
  function save(rows) {
    const cache = saved();
    for(const row of rows) {
      if (!valid(row) || cache[row.id]?.checkedAt>row.checkedAt) continue;
      const {id,checkedAt,count,latest} = row;
      if (row.stale && cache[id]) continue;
      if (!row.stale) retry.delete(id);
      cache[id] = {id,checkedAt,count,latest:count?{title:latest.title,pub:latest.pub}:null};
      if (row.stale) cache[id].stale=true;
    }
    write(key,cache);
  }
  function rememberShow(show,episodes,checkedAt=Date.now()) {
    const today = episodes.filter(e=>isToday(e.pub)).sort((a,b)=>Date.parse(b.pub)-Date.parse(a.pub));
    save([{id:show.id,checkedAt,count:today.length,latest:today[0]}]);
  }
  const fresh = row => row && !row.stale && !retry.has(row.id) && row.checkedAt<=Date.now()+5000 && Date.now()-row.checkedAt<ttl;

  // 零集也是有效結果。只合併正在查詢的 ID，不會因為同批其他頻道已查過就略過新頻道。
  async function check(ids,force=false) {
    const cache = saved(), requests = new Set(), missing = [];
    for(const id of new Set(ids)) {
      if(!validId(id) || (!force && fresh(cache[id]))) continue;
      if(pending.has(id)) requests.add(pending.get(id));
      else missing.push(id);
    }
    if(missing.length) {
      const request = getJSON('/api/today?ids='+missing.join(',')+(force?'&refresh=1':''))
        .then(rows=>{
          save(rows);
          return missing.filter(id=>!rows.some(row=>row.id===id && !row.stale && valid(row)));
        }).catch(()=>missing).then(failed=>{
          failed.forEach(id=>retry.add(id));
          return failed;
        }).finally(()=>missing.forEach(id=>pending.delete(id)));
      missing.forEach(id=>pending.set(id,request));
      requests.add(request);
    }
    return (await Promise.all([...requests])).flat().some(id=>ids.includes(id));
  }

  function select(recent,shows,cache,limit) {
    const result=[], seen=new Set();
    function add(show,isRecent) {
      const row=cache[show.id];
      if(!row?.count || seen.has(show.id)) return;
      result.push({...show,...row,isRecent});
      seen.add(show.id);
    }
    recent.forEach(s=>add(s,true));
    const newest=s=>Date.parse(cache[s.id]?.latest?.pub)||0;
    [...shows].sort((a,b)=>newest(b)-newest(a)).forEach(s=>add(s,false));
    return result.slice(0,limit);
  }

  let stop = ()=>{};
  function watch({src,recent=[],limit=4,onShows=()=>{},onToday}) {
    stop();
    let active=true, busy=false, timer, due=0;
    let shows=directoryCache(src)?.shows || [];
    const recentIds=recent.map(s=>s.id);
    const visible=()=>{ if(!document.hidden && Date.now()>=due) update(); };
    document.addEventListener('visibilitychange',visible);
    stop=()=>{
      active=false;
      clearTimeout(timer);
      document.removeEventListener('visibilitychange',visible);
    };
    async function update(force=false) {
      if(!active || busy) return;
      clearTimeout(timer);
      busy=true;
      const initial=saved();
      if(shows.length) onShows(shows);
      onToday(select(recent,shows,initial,limit),{busy:true});
      let directoryFailed=false;
      const catalog=directory(src,force).then(data=>{
        shows=data;
        if(active) onShows(shows);
      }).catch(()=>{
        directoryFailed=true;
        if(active && !shows.length) onShows(null);
      });
      let failed=await check(recentIds,force);
      if(!active) return;
      const first=select(recent,[],saved(),limit);
      if(first.length) onToday(select(recent,shows,saved(),limit),{busy:true});
      await catalog;
      if(!active) return;
      const extra=first.length<limit ? shows.map(s=>s.id).filter(id=>!recentIds.includes(id)) : [];
      if(extra.length) failed=await check(extra,force) || failed;
      if(!active) return;
      failed=failed || (directoryFailed && first.length<limit);
      const data=saved(), now=Date.now();
      const times=[...recentIds,...extra].map(id=>data[id]?.checkedAt).filter(Number.isFinite);
      const checkedAt=times.length?Math.min(...times):null;
      const midnight=Date.parse(day()+'T00:00:00+08:00')+86400000;
      const expires=(checkedAt??now)+ttl;
      due=Math.min(midnight, failed || expires<=now ? now+60000 : expires);
      busy=false;
      onToday(select(recent,shows,data,limit),{busy,failed,checkedAt});
      timer=setTimeout(visible,Math.max(1,due-Date.now()));
    }
    update();
    return ()=>update(true);
  }
  return {day,time,isToday,ttl,rememberShow,directory,check,select,saved,watch,stop:()=>stop()};
})();
