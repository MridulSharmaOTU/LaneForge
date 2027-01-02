
const $ = x => document.getElementById(x);
const esc = x => String(x ?? '').replace(/[<>&'"]/g,c=>({'<':'&lt;', '>':'&gt;', '&':'&amp;',"'":'&#39;', '"':'&quot;'}[c]));
const glyphs = {
  down:'M5 9l7 7 7-7', right:'M9 5l7 7-7 7', left:'M15 5l-7 7 7 7',
  prev:'M18 5l-9 7 9 7zM5 5v14', next:'M6 5l9 7-9 7zM19 5v14',
  first:'M19 5l-7 7 7 7M11 5l-7 7 7 7', close:'M6 6l12 12M18 6 6 18',
  play:'M7 4l13 8-13 8Z', pause:'M6 4h4v16H6zM14 4h4v16h-4z',
  flag:'M5 22V4q3-3 7-1t8 0v11q-3 2-8 0t-7 1',
  eye:'M2 12Q12 -3 22 12Q12 27 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z',
  layers:'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4 3q-1 .4-1 2M12 17h.1',
  hand:'M9 7h8v14H9zM6 19l-4-12 7-3M20 18l2-13-9-2',
  deck:'M4 6h13v15H4zM8 3h12v14',trash:'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7',
  bolt:'M14 2 4 14h7l-1 8 10-13h-7Z', gem:'M12 1 4 12l8 11 8-11ZM12 6v12M4 12h16',
  gear:'M5 7h14v12H5zM8 4v3M16 4v3M8 19v2M16 19v2M2 10h3M2 16h3M19 10h3M19 16h3',
  ready:'M3 12l6 6 12-13', used:'M5 6h7a6 6 0 0 1 6 6v6M13 14l5 5 5-5',
  fight:'M3 3l4 1 12 13-2 2L4 7ZM14 20l6-6M19 19l3 3M9 14l-4 5M3 14l7 7M4 19l-2 3M15 10l6-7-1 5-4 4',
  shield:'M12 2l9 4v5q0 7-9 11-9-4-9-11V6Z',
  chain:'M10 7l3-3a5 5 0 0 1 7 7l-3 3M7 10l-3 3a5 5 0 0 0 7 7l3-3M8 16l8-8',
  log:'M4 5h1M9 5h12M4 12h1M9 12h12M4 19h1M9 19h12',
  check:'M9 3h6v4H9zM9 5H5v16h14V5h-4M8 14l3 3 5-6',
  move:'M3 12h17m-6-6 6 6-6 6', pass:'M4 7h9a6 6 0 0 1 0 12H8M8 3 4 7l4 4',
  score:'M6 3h12q0 13-6 13T6 3ZM6 6H2q0 6 6 6m10-6h4q0 6-6 6M12 16v5m-5 0h10',
  filter:'M3 6H21M6 12h12M10 18h4', time:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M12 6v6l4 3',
  jump:'M4 18V8h15M14 3l5 5-5 5', download:'M12 3v12l-5-5m5 5 5-5M4 16v5h16v-5',
  star:'M12 1l3 8 8 3-8 3-3 8-3-8-8-3 8-3Z',
  tree:'M5 3v18M5 7h7l6-4m-6 4 6 4M5 17h13',
  reverse:'M3 7h18l-5-5M21 17H3l5 5',
};
function icon(name,size=18,fill=false){
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="${fill?'currentColor':'none'}"><path d="${glyphs[name]}"/></svg>`;
}
let gameNo=0, step=start, tab='log', filter='all', rate=1, timer=null, toastTimer;
let showingBefore=false, shown;
let game, frames, cur, prev, state, names, last, turns, searched, notes = {}, memoryOnly=false;
const speeds=[.5,1,1.5,2,4];
const short = n=>n.split(',')[0];
const formatName = s=>s==null?'—':names[s];
const dot = s=>`<i class="dot p${s}"></i>`;
const label = s => `<span class="p${s} seat">${esc(formatName(s))}</span>`;
// Use the recorded starting seat even for a custom replay where P1 starts.
const opener = (g,offset=0) => (g.frames[0].state.turn_player + offset) % 2;
const legend = (g,offset=0) => short(g.frames[0].state.players[opener(g,offset)].legend);
const pair = g => legend(g)+' vs '+legend(g,1);
const starters = [...new Set(series.map(group=>legend(games[group.first])))];
const gameIndex = new Map(games.map((g,i)=>[g.id,i]));
const serial = i => String(i+1).padStart(2,'0');
const site = (g,offset=0) => g.frames[0].state.fields[opener(g,offset)].name;
const hereKey=()=>game.id+'-'+step;
const toStep = (n,t,cls='') => `<button class="${cls}" data-go="${n}">${t}</button>`;
function btn(command, title, glyph, cls='', disabled=false){
  return `<button data-cmd="${command}" class="${cls}" title="${title}" aria-label="${title}" ${disabled?'disabled':''}>${icon(glyph,cls==='play'?21:18,cls==='play')}</button>`;
}
const storage='laneforge.review.flags.1';
function readNotes(){
  try{
    const data=JSON.parse(localStorage.getItem(storage)||'{}');
    if(data && typeof data==='object' && !Array.isArray(data))notes=data;
  }catch{memoryOnly=true}
}
function listNotes(){
  // Do not scan thousands of unrelated frames on each scrub.
  return Object.entries(notes).flatMap(([key,note])=>{
    const split=key.lastIndexOf('-'), i=gameIndex.get(key.slice(0,split)), g=games[i], n=Number(key.slice(split+1)), f=g?.frames[n];
    return f && typeof note==='string'?[{g,i,n,f,note}]:[];
  }).sort((a,b)=>a.i-b.i || a.n-b.n);
}
function persist(){
  try{ localStorage.setItem(storage, JSON.stringify(notes));memoryOnly=false }
  catch{ memoryOnly=true }
}
function notice(t){
  $('notice').textContent=t; $('notice').classList.add('on');
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('notice').classList.remove('on'),3500);
}
function selectGame(i,n){
  gameNo=i;game=games[i];frames=game.frames;last=frames.length-1;
  searched=frames.flatMap((f,j)=>f.search?[j]:[]);
  turns=frames.flatMap((f,j)=>!j||frames[j-1].turn!==f.turn?[j]:[]);
  names=frames[0].state.players.map(p=>short(p.legend));
  filter='all';tab='log';$('position').max=last;
  const group=seriesFor[i], first=games[group.first];
  if(bestOfThree)document.querySelector('.brand-sub').textContent='Best of 3';
  $('game').innerHTML=`<span class="cap">${serial(group.number)} / ${series.length}</span><strong>${esc(pair(game))}</strong>${icon('down',15)}`;
  $('game').title=bestOfThree?'Choose a match':'Choose a replay';
  $('game').setAttribute('aria-label',$('game').title+' · '+pair(game));
  const reverse=series.find(s=>s!==group && [0,1].every(k=>{
    const other=games[s.first];
    return other.decks[opener(other,k)]===first.decks[opener(first,1-k)];
  }))?.first??-1;
  $('reverse').hidden=reverse<0;
  if(reverse>=0){
    $('reverse').dataset.game=reverse;
    $('reverse').innerHTML=icon('reverse',17);
    $('reverse').title='Open '+pair(games[reverse])+(bestOfThree?' · Game 1':'');
    $('reverse').setAttribute('aria-label',$('reverse').title);
  }
  go(n);
}
function go(n,auto=false){
  if(!auto)stop();
  step=Math.max(0,Math.min(last,n));cur=frames[step];prev=frames[step-1]||cur;showingBefore=false;
  if(step===last)stop();
  render();
}
function render(){
  shown=showingBefore?prev:cur;
  state=shown.state;
  const marked = typeof notes[hereKey()]==='string';
  $('flag').innerHTML=icon('flag',16,marked)+`<span>${marked?'Edit flag':'Flag decision'}</span>`;
  $('flag').title=marked?'Edit this flag (F)':'Flag this decision (F)';
  const warnings=Object.keys(game.warnings).length;
  $('checks').innerHTML=icon('check',16)+`<span>${warnings?warnings+' to check':'Checks'}</span>`;
  $('checks').classList.toggle('warn',!!warnings);
  $('flags').innerHTML=`<span>Flags</span><b>${listNotes().length}</b>`;
  $('help').innerHTML=icon('help',19);
  const fight=state.showdown;
  const phase={mulligan:'Mulligan',group:'Group move',order:'Trigger order',target_runes:'Rune targets',
    select_showdown:'Choose showdown',chain:'Chain',resolve:'Resolution',assign:'Assign damage',
    target:'Choose targets',replacement:'Replacement',aim:'Choose targets',
    showdown:'Showdown',finished:'Finished'}[state.phase];
  const s=state.turn_player;
  const ended=!showingBefore&&step===last;
  renderSeries(ended);
  const status=ended?(game.truncated?'Step limit':game.winner==null?'Draw':`${label(game.winner)} wins`):!shown.turn?'Mulligan':
    `${dot(s)} <strong>${esc(names[s])}</strong> <span class="crumb">${esc(state.turn_phase)}</span>${phase?icon('right',13)+phase:''}`;
  $('context').innerHTML=`<button data-cmd="turns" class="turnpick">${shown.turn?'Turn '+shown.turn:'Setup'} ${icon('down',14)}</button>
    <div class="phase">${showingBefore?'<span class="prior">Before</span>':''}${status}</div>
    <div class="priority">${!ended && fight?.focus!=null?`<span>Focus ${label(fight.focus)}</span>`:''}
    ${!ended?`<span>${state.priority!=null?'Priority':'Choosing'} ${label(shown.player)}</span>`:''}
    ${state.chain.length?`<button data-cmd="chain" title="Inspect the chain">${icon('chain',16)} Chain · ${state.chain.length}</button>`:''}</div>`;
  $('board').innerHTML=base(1)+`<div id="fields">${field(0)}${field(1)}</div>`+base(0);
  for(const [i,f] of state.fields.entries())$('art'+i).style.backgroundImage=terrain(f.name);
  transport();renderPane();
}
function runeGem(domain,ready){
  return `<i class="rune ${domain} ${ready?'':'spent'}" title="${domain} · ${ready?'Ready':'Exhausted'}">${icon('gem',19,ready)}</i>`;
}
function base(s){
  const p=state.players[s], parts=p.legend.split(', '),ready=p.runes.filter(r=>r[1]).length;
  const pile=(k,g,count,text)=>`<button data-zone="${s}" data-section="${k}" title="${text}">${icon(g,16)}<b>${count}</b><span>${text}</span></button>`;
  const us=state.units.filter(u=>u.owner===s&&u.location===-1);
  const total=us.length+p.gear.length+(p.champion?1:0);
  return `<section class="base p${s}" aria-label="${esc(parts[0])} base">
    <div class="identity">
      <button data-zone="${s}" data-section="legend" class="portrait" title="${esc(p.legend)} · ${p.legend_ready?'Ready':'Exhausted'}">
        <span class="emblem">${crest(parts[0])}<i class="${p.legend_ready?'up':''}">${icon(p.legend_ready?'ready':'used',11)}</i></span><span class="ident"><strong>${esc(parts[0])}</strong><small>${esc(parts[1])}</small></span>
      </button>
      <div class="score" title="Points toward the victory score"><b>${p.points}</b> / ${state.goal}
        <div class="pips">${Array.from({length:state.goal},(_,j)=>`<i class="${j<p.points?'on':''}"></i>`).join('')}</div>
      </div>
    </div>
    <div class="home">
      <div class="zone-label cap">${p.champion&&total===1?'Champion':'Base'} ${p.confront?'<span>Confront</span>':''}</div>
      <div class="units homeunits ${total>=4?'many':''} ${total>=6?'dense':''}" style="--columns:${Math.ceil(total/2)}">${p.champion?piece({name:p.champion,owner:s},'Champion'):''}
        ${us.map(u=>piece(u)).join('')}${p.gear.map(g=>piece({...g,owner:s},'Gear')).join('')}
        ${total===0?'<span class="emptyhome">No units or gear</span>':''}
      </div>
    </div>
    <div class="pools">
      <button class="runes" data-zone="${s}" data-section="runes" title="Inspect runes and resource pool">
        <span class="rstat"><span class="cap">Runes</span> <b>${ready} / ${p.runes.length}</b> ready
          ${p.energy||Object.values(p.power).some(Boolean)?`<span class="haspool">${icon('bolt',13)}${p.energy} ${icon('gem',13)}${Object.values(p.power).reduce((a,b)=>a+b,0)}</span>`:''}</span>
        <span class="gems">${p.runes.map(r=>runeGem(...r)).join('')||'<small>None channeled</small>'}</span>
      </button>
      <div class="piles">${pile('hand','hand',p.hand_size,'Hand')}${pile('deck','deck',p.deck_size,'Deck')}${pile('trash','trash',p.trash.length,'Trash')}</div>
    </div>
  </section>`;
}
function piece(u,kind='Unit'){
  const unit=kind==='Unit',name=short(u.name);
  const pending=state.showdown?.assigned?.[u.id]||0;
  const affected = unit&&(state.moving.includes(u.id)||shown.action?.target===u.id||shown.action?.extra?.includes(u.id)||
    shown.events.some(e=>e.uid===u.id&&e.kind==='enter'||e.kind==='move'&&e.units.includes(u.id)||e.kind==='effect_move'&&e.unit===u.id));
  const stats=unit?` · ${u.might} Might · ${u.damage} damage`:'';
  const status=kind==='Champion'?'Champion zone':u.ready?'Ready':'Exhausted';
  const badges=[u.stunned?'Stun':'',u.damage?`${u.damage} dmg`:'',u.buff?'Buff':'',u.temporary?'Temporary':'',pending?`${pending} assigned`:''].filter(Boolean);
  const badge=badges.join(' · ');
  return `<button class="piece p${u.owner} ${unit?'unit':'other'} ${affected?'affected':''} ${u.ready?'ready':''}"
    data-piece="${kind}" data-card="${esc(u.name)}" data-seat="${u.owner}" data-id="${u.id??''}" title="${esc(u.name)}${u.id?' #'+u.id:''} · ${status}${stats} · Inspect">
    ${unit?`<span class="might">${u.might}</span>`:`<span class="kind">${kind}</span>`}
    ${kind!=='Champion'?`<span class="stance">${icon(u.ready?'ready':'used',14)}</span>`:''}
    <span class="sigil">${crest(u.name)}</span><span class="cardname">${esc(name)}</span>
    ${badge?`<span class="badge">${badge}</span>`:''}
  </button>`;
}
function field(i){
  const f=state.fields[i], fight=state.showdown?.field===i?state.showdown:null;
  const battle=fight?.combat, contention=i in state.contested;
  const lane=s=>{
    const units=state.units.filter(u=>u.owner===s&&u.location===i);
    return `<div data-occupants="${units.length}" class="units lane p${s} ${units.length>=4?'many':''} ${units.length>=6?'dense':''}" style="--columns:${Math.ceil(units.length/2)}">
      ${units.map(u=>piece(u)).join('')||'<span class="emptylane" aria-label="No units"></span>'}</div>`;
  };
  const total=s=>{
    const us=state.units.filter(u=>u.owner===s&&u.location===i);
    return battle&&us.length?`<span title="Combat Might excluding stunned units" class="total p${s}">${icon('fight',15)} ${us.reduce((a,u)=>a+(u.stunned?0:u.might),0)}</span>`:'';
  };
  return `<section class="field ${contention?'contested':''}" aria-label="${esc(f.name)}">
    <div class="art" id="art${i}"></div>
    ${lane(1)}
    <button class="location" data-field="${i}">
      <b>${esc(fieldLabel(state,i))}</b>
      <span>${contention?`<span class="clash">${icon('fight',15)} ${battle?'Combat':fight?'Showdown':'Contested'}</span> <i></i>`:''}
        ${f.controller==null?'Uncontrolled':dot(f.controller)+' '+esc(names[f.controller])+' controls'}
        ${f.hidden.length?' · '+f.hidden.length+' hidden':''}</span>
    </button>
    ${lane(0)}${total(0)}${total(1)}
  </section>`;
}


function adjacentTurn(direction) {
  return direction>0?turns.find(t=>t>step)??last:[...turns].reverse().find(t=>t<step)??0;
}
function transport(){
  $('position').value=step;
  $('position').setAttribute('aria-valuetext',`Decision ${step} of ${last}`);
  $('track').style.setProperty('--pct',(step/last*100)+'%');
  $('marks').innerHTML=turns.slice(1).map(n=>`<i style="left:${100*n/last}%"></i>`).join('')+
    listNotes().filter(x=>x.g===game).map(x=>`<b style="left:${100*x.n/last}%"></b>`).join('');
  $('step').innerHTML=`<button data-cmd="turns" title="Jump to a decision or turn">Decision <b>${step}</b> / ${last} ${icon('down',13)}</button>`;
  $('controls').innerHTML=`<button data-cmd="home" title="Return to setup (Home)" ${step?'':'disabled'}>${icon('first',16)} <span>Setup</span></button>`+btn('prevturn','Previous turn (Shift + Left)','prev','',!step)+
    btn('prev','Previous decision (Left)','left','',!step)+btn('play',timer?'Pause (Space)':step===last?'Replay from setup':'Play (Space)',timer?'pause':'play','play')+
    btn('next','Next decision (Right)','right','',step===last)+btn('nextturn','Next turn (Shift + Right)','next','',step===last);
  $('rate').innerHTML=`<button data-cmd="moments" title="Jump to review moments">${icon('star',15)} <span>Moments</span></button>
    <button data-cmd="speed" title="Change playback speed">${rate}×</button>`;
}
function stop(){
  if(timer){clearInterval(timer);timer=null;transport()}
}
function toggle(){
  if(timer){stop();return}
  if(showingBefore)go(step);
  if(step===last)go(0);
  timer=setInterval(()=>go(step+1,true),1700/rate);transport();
}
function transition(f,kind){return f.events.some(e=>e.kind===kind)}
function passesFilter(f){
  if(filter==='all')return true;
  if(filter==='searched')return Boolean(f.search);
  if(filter==='skips')return f.action?.kind!=='pass'||f.events.some(e=>!['pass','priority','focus'].includes(e.kind));
  if(filter==='combat')return f.events.some(e=>['showdown','promote','assign','combat_damage','combat_result','showdown_result'].includes(e.kind));
  if(filter==='score')return f.events.some(e=>['score','bonus_point','burn_out'].includes(e.kind));
  if(filter==='plays')return ['play','free_play','activate','hide','save','aim'].includes(f.action?.kind);
  return transition(f,filter);
}
function actionGlyph(f){
  if(transition(f,'score')||transition(f,'bonus_point'))return 'score';
  if(transition(f,'showdown')||transition(f,'combat_result'))return 'fight';
  return ({play:'hand',activate:'bolt',move:'move',join:'move',commit:'move',assign:'fight',
    end:'time',pass:'pass',mulligan:'hand',order:'layers',hide:'eye'})[f.action?.kind]||'gem';
}
function frameTitle(f,n){
  const p=frames[n-1]||f;
  return describeAction(f.action,f,p);
}
function logEntry(f,n){
  const isNow=n===step;
  const flagged=typeof notes[game.id+'-'+n]==='string';
  const summary=f.events.find(e=>e.kind==='score'||e.kind==='bonus_point'||e.kind==='combat_result')||
    f.events.find(e=>e.kind==='showdown'||e.kind==='resolve');
  const title=frameTitle(f,n);
  const extra=summary?describeEvent(summary,f,frames[n-1]||f):'';
  const costs=isNow?f.events.find(e=>e.kind==='payment'):null;
  const msg=costs?describeEvent(costs,f,frames[n-1]||f):extra;
  return `<button class="entry ${f.actor==null?'':'p'+f.actor} ${isNow?'current':''}" data-go="${n}" ${isNow?'aria-current="step" title="Inspect this decision"':''}>
    <span class="number">${flagged?icon('flag',13,true):game.warnings[n]?'⚠':String(n).padStart(2,'0')}</span>
    <span class="eventico">${icon(actionGlyph(f),16)}</span>
    <span class="action"><span class="who">${f.actor==null?'Setup':esc(names[f.actor])}</span>
    <span class="what">${esc(title)}</span>
    ${f.search?`<span class="searchBadge">${icon('tree',13)} ${countPaths(f.search)}</span>`:''}
    ${msg&&msg!==title?`<small>${esc(msg)}</small>`:''}
    ${isNow?`<span class="inspectlink">Inspect decision ${icon('right',12)}</span>`:''}</span>
  </button>`;
}
function renderPane(){
  $('tabs').innerHTML=[['log','log','Action log'],['inspector','check','Inspect']].map(([value,symbol,title])=>
    `<button class="${tab===value?'active':''}" data-tab="${value}" aria-pressed="${tab===value}">${icon(symbol,16)}${title}</button>`).join('');
  if(tab==='log'){
    let rows='', turn=-1;
    frames.forEach((f,n)=>{
      if(n!==step&&!passesFilter(f))return;
      const t=frames[n-1]?.turn??0;
      if(t!==turn){
        turn=t;
        rows+=`<div class="logturn cap">${t?'Turn '+t+' · '+esc(names[frames[n-1].state.turn_player]):'Setup'}</div>`;
      }
      rows+=logEntry(f,n);
    });
    const choices={all:'All decisions',skips:'Hide simple passes',combat:'Showdowns & damage',score:'Scoring',plays:'Cards & abilities',trigger:'Triggers'};
    if(searched.length)choices.searched='Searched moves';
    $('pane').innerHTML=`<div class="logtools">
      <label>${icon('filter',15)}<select id="filter" aria-label="Filter action log">${Object.entries(choices).map(([v,t])=>`<option value="${v}" ${filter===v?'selected':''}>${t}</option>`).join('')}</select></label>
      <button class="seed" data-cmd="games">Seed ${esc(game.seed)}</button></div>
      <div class="scroll" id="rows">${rows}</div>`;
    centerLog();
  }else{
    $('pane').innerHTML=`<div id="inspect" class="scroll">${inspect()}</div>`;
  }
}
function centerLog(){
  const box=$('rows'),active=box?.querySelector('.current');
  if(active)box.scrollTop=active.offsetTop-(box.clientHeight-active.offsetHeight)*.45;
}
window.addEventListener('resize',centerLog);
function chainInfo(){
  const fight=state.showdown;
  const text=[];
  if(state.extra_turns?.length)text.push(`<h4>Extra turns queued</h4><p>${state.extra_turns.map(label).join(' → ')}</p>`);
  if(state.prevent_damage)text.push('<p>Unyielding Spirit · Spell and ability damage prevented this turn</p>');
  if(fight){
    text.push(`<p><b>${esc(fieldLabel(state,fight.field))}</b><br>${label(fight.attacker)} ${fight.combat?'attacks':'challenges'} · ${fight.stage==='open'?fight.passes+' consecutive Focus passes':fight.stage==='assign'?fight.remaining+' damage left to assign':'Resolving combat'}</p>`);
  }
  if(state.chain.length){
    text.push(`<h4>Chain · next to resolve first</h4>`+state.chain.slice().reverse().map(x=>{
      const ids=[x.target,...(x.extra||[])].filter(id=>id!=null);
      const target=(ids.length?' · #'+ids.join(', #'):'')+
        (x.runes?.length?' · runes '+x.runes.join(', '):x.counter_target?' · spell #'+x.counter_target:'')+
        (x.ref==='temporary'?' · Temporary':x.ref?.startsWith('legend:')?' · '+names[Number(x.ref.at(-1))]+' legend':cards[x.ref]?' · '+x.ref:'');
      return `<button class="item" data-card="${esc(x.name)}"><span>${label(x.owner)} · ${esc(x.kind)}${esc(target)}<b>${esc(x.name)}</b></span>${icon('right',14)}</button>`;
    }).join('')+`<p>${state.passed_priority?1:0} consecutive priority passes</p>`);
  }
  if(state.delayed.length)text.push('<h4>Delayed effects</h4>'+state.delayed.map(([n,s])=>`<p>${label(s)} · ${esc(n)}</p>`).join(''));
  if(state.moving.length)text.push(`<p>Selected for movement · #${state.moving.join(', #')}</p>`);
  if(state.aiming)text.push(`<p>${esc(state.aiming.card)} · Selected #${[state.aiming.target,...(state.aiming.extra||[])].join(', #')}</p>`);
  const pending=state.pending.concat(...state.unordered);
  if(pending.length)text.push('<h4>Pending triggers</h4>'+pending.map(([n,s])=>`<p>${label(s)} · ${esc(n)}</p>`).join(''));
  return text.join('');
}
function costText(c){
  if(!c)return '';
  return [c.energy+' energy',c.power?c.power+' '+c.domain+' power':'',c.any_power?c.any_power+' any power':''].filter(Boolean).join(' · ');
}
function inspect(){
  const a=cur.action;
  const chosen=frameTitle(cur,step);
  const code=esc(references(game,cur,prev));
  const events=cur.events.map((e,i)=>`<li class="ev-${e.kind}"><span>${esc(describeEvent(e,cur,prev))}</span></li>`).join('');
  const options=cur.legal.map((x,i)=>`<li class="${i===cur.index?'selected':''}">${i===cur.index?'✓ ':''}${esc(describeAction(x,cur,prev))}<small>${esc(costText(x.cost))}</small></li>`).join('');
  return `<div class="inspecthead"><span class="cap">Decision ${step} · ${cur.actor==null?'Setup':label(cur.actor)}</span>
    <h3>${esc(chosen)}</h3><small>${code}</small></div>
    ${cur.evaluation?`<div class="evalbox">${label(cur.evaluation.actor)} · Win estimates before #${step}<div>${estimateText(cur.evaluation)}</div><small>${estimateNote}</small></div>`:''}
    ${cur.search?`<button class="item compare" data-cmd="compare" aria-haspopup="dialog">${icon('tree',16)} Compare moves · ${countPaths(cur.search)} ${icon('right',14)}</button>`:''}
    ${game.match&&!step?`<button class="item" data-cmd="prep">View setup &amp; sideboard ${icon('right',14)}</button>`:''}
    ${a?.card?cardLink(a.card):''}
    ${step?`<div class="beforeafter"><button aria-pressed="${showingBefore}" data-cmd="before">Before</button><button aria-pressed="${!showingBefore}" data-cmd="after">After</button><button data-cmd="flag">${icon('flag',14)} ${typeof notes[hereKey()]==='string'?'Edit flag':'Flag'}</button></div>`:''}
    ${cur.events.some(e=>['score','victory','bonus_point','burn_out'].includes(e.kind))?'<p>'+prev.state.players.map(p=>p.points).join('–')+' → '+cur.state.players.map(p=>p.points).join('–')+' · '+esc(names.join(' / '))+'</p>':''}
    ${game.warnings[step]?.map(w=>`<p class="warn">${esc(w)}</p>`).join('')||''}
    <h4>Events in order</h4>
    ${events?`<ol class="events">${events}</ol>`:'<p>Selection only. No resources spent or units moved.</p>'}
    ${options?`<details><summary>${cur.legal.length} legal ${cur.legal.length===1?'option':'options'} before this step</summary><ol class="options">${options}</ol></details>`:''}
    ${chainInfo()}
    ${[0,1].map(s=>`<button data-zone="${s}" data-section="hand" class="item">${label(s)} · Inspect zones ${icon('right',15)}</button>`).join('')}
    <details><summary>Raw record</summary><pre>${esc(JSON.stringify({actor:cur.actor,index:cur.index,action:a,events:cur.events,state},null,2))}</pre></details>`;
}
function show(title,html,sub='',back=''){
  stop();
  $('modal').innerHTML=`<div class="modalhead">${back?btn(back,'Back','left'):''}<div><small class="cap">${esc(sub)}</small><h2>${esc(title)}</h2></div>${btn('close','Close','close')}</div><div id="inside">${html}</div>`;
  if(!$('pop').open)$('pop').showModal();
  $('inside').scrollTop=0;
}
function cardLink(name,tag=''){
  return `<button class="item cardlink" data-card="${esc(name)}"><span class="tiny">${crest(name)}</span><span>${esc(name)}<small>${esc(tag)}</small></span>${icon('right',14)}</button>`;
}
function cardInfo(n,uid,s){
  const c=cards[n];
  let u=state.units.find(x=>x.id===uid);
  const g=state.players.flatMap(x=>x.gear).find(x=>x.id===uid);
  const back=$('pop').open?($('sectionNav')?'zoneback':$('occupants')?'fieldback':$('prepSummary')?'prep':''):'';
  const properties=[c.supertype,c.type,c.domain!=='None'?c.domain.replace('|',' · '):'',...c.attributes].filter(Boolean).join(' · ');
  const numbers=`<div class="stats"><span>${icon('bolt')} ${c.energy_cost} Energy</span><span>${icon('gem')} ${c.power} Power</span>
    ${c.type==='Unit'?`<span>${icon('fight')} ${c.might} Might</span>`:''}</div>`;
  const modifiers=u?[u.buff?'Buffed':'',u.ganking?'Ganking':'',u.stunned?'Stunned':'',u.temporary?'Temporary':'',
     u.modifier?'Temporary Might '+(u.modifier>0?'+':'')+u.modifier:'',u.extra_assault?'Assault +'+u.extra_assault:'',
     u.token?'Token':'',state.showdown?.assigned[u.id]?state.showdown.assigned[u.id]+' damage assigned':''].filter(Boolean):[];
  show(n,`<div class="factbox"><div class="herald ${s===null?'':'p'+s}">${crest(n)}</div>
       <div><h4>${esc(properties)}</h4>${numbers}</div></div>
       <h4>Card text</h4><p class="rules">${esc(c.rules_text||'No printed ability.')}</p>
       ${u||g?`<h4>On the board</h4><p>${label(s)} · ${u&&u.location!==-1?esc(fieldLabel(state,u.location)):'Base'} · ${(u||g).ready?'Ready':'Exhausted'}${g?.temporary?' · Temporary':''}</p>`:''}
       ${u?`<div class="stats"><span>${u.might} current Might</span><span>${u.damage} marked damage</span></div>
       <p>${esc(modifiers.join(' · '))}</p>`:''}
       ${s!==null?`<button class="item" data-zone="${s}" data-section="legend">Inspect ${esc(names[s])}’s zones ${icon('right',15)}</button>`:''}`,
       uid?`Object #${uid} · ${showingBefore?"Before decision":"Decision"} ${step}`:'Origins · '+c.type,back);
}
let fieldNo;
function fieldInfo(i){
  fieldNo=i;
  const f=state.fields[i];
  const units=state.units.filter(u=>u.location===i);
  show(fieldLabel(state,i),`<p class="rules">${esc(cards[f.name].rules_text)}</p>
    <h4>Control</h4><p>${f.controller===null?'Uncontrolled':label(f.controller)+' controls this field.'} ${i in state.contested?'Contested by '+label(state.contested[i])+'.':''}</p>
    ${f.dreamed?`<p>Triggered this turn · ${f.dreamed.map(label).join(', ')||'Neither player'}</p>`:''}
    ${state.players.map((p,s)=>`<p>${label(s)} · ${p.scored.includes(i)?'Scored':'Has not scored'} here this turn</p>`).join('')}
    <h4 id="occupants">Units · ${units.length}</h4>
    ${units.map(u=>`<button class="item" data-card="${esc(u.name)}" data-id="${u.id}" data-seat="${u.owner}">
      <span>${label(u.owner)} · ${esc(u.name)} #${u.id}<small>${u.might} Might · ${u.damage} damage · ${u.ready?'Ready':'Exhausted'}${u.buff?' · Buffed':''}${u.stunned?' · Stunned':''}</small></span>${icon('right',14)}</button>`).join('')}
    <h4>Hidden cards · ${f.hidden.length}</h4>${f.hidden.map(([n,t])=>cardLink(n,'Hidden on turn '+t)).join('')}
    ${state.showdown?.field===i?chainInfo():''}`,'Field '+(i+1)+' · Supplied by '+names[i]);
}
let zoneSeat,zoneName;
function zone(s,section){
  zoneSeat=s;zoneName=section;const p=state.players[s];
  const types={legend:'Legend',hand:'Hand',deck:'Deck',trash:'Trash',runes:'Runes'};
  if(p.banishment?.length)types.banishment='Banishment';
  const rows=(zone,order)=>p[zone].map((n,i)=>cardLink(n,order?'#'+(i+1)+(i===0?' · Top':i===p[zone].length-1?' · Bottom':''):'')).join('')||'<p>Empty</p>';
  const head=`<div id="sectionNav">${Object.entries(types).map(([k,n])=>
    `<button data-zone="${s}" data-section="${k}" class="${section===k?'active':''}">${n}</button>`).join('')}</div>`;
  let content;
  if(section==='legend'){
    const champion=frames[0].state.players[s].champion;
    content=cardLink(p.legend,p.legend_ready?'Legend · Ready':'Legend · Exhausted')+cardLink(champion,p.champion?'Champion zone · Face up':'Chosen champion · Left champion zone')+
      `<h4>Gear · ${p.gear.length}</h4>${p.gear.map(g=>cardLink(g.name,'#'+g.id+(g.ready?' · Ready':' · Exhausted'))).join('')}
      <p>${p.played} cards played this turn · ${p.scored.length} fields scored</p>`;
  }else if(section==='runes'){
    const power=Object.entries(p.power).filter(([,v])=>v).map(([k,v])=>v+' '+k).join(' + ');
    content=`<p>Pool · ${p.energy} Energy · ${esc(power||0)} Power</p><h4>Channeled · ${p.runes.length}</h4>
      <div class="runelist">${p.runes.map(([d,r],i)=>`<span>${runeGem(d,r)} #${p.rune_ids[i]} ${d} · ${r?'Ready':'Exhausted'}</span>`).join('')}</div>
      <h4>Rune deck · ${p.rune_deck.length} · top first</h4>${rows('rune_deck',true)}`;
  }else content=`<h4>${types[section]} · ${p[section].length} ${section==='deck'?'· top first':''}</h4>`+rows(section,section==='deck');
  show(names[s]+' · '+types[section],head+content,`${showingBefore?"Before decision":"Decision"} ${step} · All cards revealed`);
}


function gameList(active=starters.indexOf(legend(games[seriesFor[gameNo].first]))){
  if(bestOfThree)return matchList(active);
  const grouped=games.length>6 && starters.length>1;
  const tabs=grouped?`<h4>Starting deck</h4><div id="starters">${starters.map((name,j)=>{
    const match=games.find(g=>legend(g)===name);
    return `<button data-starter="${j}" aria-pressed="${j===active}" class="p${opener(match)}">
      <span class="tiny">${crest(name)}</span>${esc(name)}</button>`;
  }).join('')}</div>`:'';
  const rows=games.map((g,i)=>{
    if(grouped && legend(g)!==starters[active])return '';
    const flags=listNotes().filter(x=>x.i===i).length;
    return `<button class="item gameitem ${gameNo===i?'selected':''}" data-game="${i}">
      <span class="cap">${serial(i)}</span>
      <span class="tiny p${opener(g,1)}">${crest(legend(g,1))}</span>
      <span><b>${esc(pair(g))}</b><small>${esc(site(g))} · ${esc(site(g,1))}</small></span>
      <span class="gameinfo"><small>${g.frames.at(-1).turn} turns</small>
        <small>${g.frames.length-1} decisions${flags?' · '+icon('flag',11,true)+flags:''}</small></span>
      ${icon('right',16)}</button>`;
  }).join('');
  show('Choose a replay',tabs+`<div id="matches">${rows}</div>`,
    'Origins · Best of 1 · '+games.length+(games.length===1?' game':' games'));
}
function turnList(){
  show('Jump to a decision',`<form id="seek"><input type="number" id="number" aria-label="Decision number" min="0" max="${last}" value="${step}" required>
    of ${last}<button class="gold" type="submit">Go</button></form><h4>Turn starts</h4>
    <div class="turnlist">${turns.map((n,j)=>toStep(n,`${dot(frames[n].state.turn_player)} ${j?'Turn '+frames[n].turn:'Setup'}<small>#${n}</small>`,n<=step&&(!turns[j+1]||turns[j+1]>step)?'selected':'')).join('')}</div>`,pair(game));
  $('seek').onsubmit=e=>{e.preventDefault();$('pop').close();go(Number($('number').value))};
}
function moments(){
  const items=Object.entries(game.landmarks);
  show('Review moments',items.map(([n,t])=>toStep(n,`<span><small class="cap">Turn ${frames[n].turn} · #${n}</small>${esc(t)}</span>${icon('right')}`,'item moment')).join('')+
    '<h4>Showdowns</h4>'+frames.map((f,n)=>{
      const e=f.events.find(e=>e.kind==='showdown');
      return e?toStep(n,`<span><small>Turn ${f.turn} · #${n} · ${e.combat?'Combat':'Showdown'}</small>${esc(names[e.player])} · ${esc(fieldLabel(state,e.field))}</span>${icon('right')}`,'item moment'):'';
    }).join(''),pair(game));
}
function checks(){
  const issues=Object.entries(game.warnings);
  const list=issues.map(([n,notes])=>toStep(n,`<span><small>Turn ${frames[n].turn} · #${n}</small>${esc(notes.join(' '))}</span>${icon('right')}`,'item moment')).join('');
  show('Replay checks',`<p><strong>${issues.length?issues.length+' decisions to check':'No warnings in '+last+' decisions'}</strong></p>
    ${list}
    <p>The simulator replayed the recorded choices and matched the saved result. A separate check compared events with the boards before and after each choice.</p>
    <h4>Checks included</h4>
    <ul>${game.match?'<li>Series score, starter choice, battlefield reuse and sideboard exchanges against registration</li>':''}<li>Opening zones, deck counts and mulligans</li><li>Turn order, regular draw and channel timing</li><li>Rune exhaustion, recycling and channel order</li><li>Move timing, routes, group membership and exhaustion</li><li>Opening Focus, pass sequences and board-wide healing</li><li>Repeated scores, final-point restrictions and point changes</li></ul>
    <p>These checks cover specific transitions. Use Inspect to review card interactions and flag anything that looks wrong.</p>`,pair(game)+' · Seed '+game.seed);
}
function flag(){
  const old=notes[hereKey()];
  show(typeof old==='string'?'Edit flag':'Flag this decision',`<p>${cur.actor!=null?label(cur.actor)+' · ':''}${esc(frameTitle(cur,step))}</p>
    <form id="flagform"><label for="note">What should be checked?</label>
    <textarea id="note" maxlength="4000" rows="5" placeholder="Describe what you expected to happen…">${esc(old)}</textarea>
    <p class="muted">Saved in this browser when available. Export flags to share the exact decision and both sides of the board.</p>
    <div class="endrow">${typeof old==='string'?'<button type="button" data-cmd="remove">Remove flag</button>':''}
    <button type="submit" class="gold">${icon('flag',15)} Save flag</button></div></form>`,
    `${pair(game)} · ${gameNumber(game)}Turn ${cur.turn} · #${step}`);
  $('note').focus();
  $('flagform').onsubmit=e=>{
    e.preventDefault();notes[hereKey()]=$('note').value.trim();persist();$('pop').close();render();
    notice(memoryOnly?'Saved for this session only. Export flags before closing.':'Flag saved for decision '+step);
  };
}
function flags(){
  const entries=listNotes();
  show('Flagged decisions',entries.length?entries.map(({g,i,n,f,note})=>
    `<button class="item moment" data-game="${i}" data-step="${n}"><span><small>${esc(pair(g))} · ${gameNumber(g)}Seed ${esc(g.seed)} · Turn ${f.turn} · #${n}</small>
      ${esc(note||describeAction(f.action,f,g.frames[n-1]||f))}</span>${icon('right')}</button>`).join('')+
    `<p>Open a flag and choose <b>Edit flag</b> to change or remove it. Export includes private cards, full legal choices and before/after snapshots.</p>
    <div class="endrow"><button class="gold" data-cmd="export">${icon('download')} Export flags (.json)</button></div>`:
    '<p>Use <b>Flag decision</b> or press <kbd>F</kbd> to mark a ruling or strategic choice. The game, decision, action and board state are attached automatically.</p>',
    memoryOnly?'Session only · export before closing':'All games in this viewer');
}
function download(){
  const flags=listNotes().map(({g,n,f,note})=>{
    const before=g.frames[n-1];
    return {match:pair(g),seed:g.seed,decks:g.decks,traceId:g.id,decision:n,turn:f.turn,note,
      matchContext:g.match,evaluation:f.evaluation,search:f.search,
      description:describeAction(f.action,f,before||f),references:references(g,f,before||f),warnings:g.warnings[n]||[],actor:f.actor,action:f.action,
      legalChoices:f.legal,choiceIndex:f.index,events:f.events,before:before?.state??null,after:f.state,nextPlayer:f.player,
      indices:g.frames.slice(1,n+1).map(x=>x.index)};
  });
  const link=document.createElement('a');
  const url=URL.createObjectURL(new Blob([JSON.stringify({format:'laneforge-review-1',flags},null,2)],{type:'application/json'}));
  link.href=url;link.download='LaneForge-flags.json';document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
}
function help(){
  show('Review guide',`<p>The board defaults to the state <strong>after</strong> each decision. The top player uses coral and the bottom player uses blue. Use <b>Setup</b> to see both opening hands.</p>
    <p>The first deck in each title starts the game. Choose a matchup at the top of the page. The ${icon('reverse',15)} button reverses ${bestOfThree?'the Game 1 matchup':'the matchup'} when available. If both decks supply the same battlefield, (1) is on the left and (2) is on the right.</p>
    ${bestOfThree?`<h4>Best of three</h4>
    <p>The match score updates at each result. Game buttons switch between games in this match. Game 3 appears after Game 2 if the score is tied. Use <b>Setup &amp; sideboard</b> to see who chose the starter, which cards changed, what was revealed earlier and which fields were available. You can jump straight to the final game there.</p>
    <p>${estimateNote} The model uses the information available to that player. An estimate can be wrong.</p>`:''}
    <div class="endrow">${toStep(0,icon('first')+' Go to setup','gold')}</div>
    ${searched.length?`<h4>Search comparisons</h4>
    <p>Use <b>Search</b> to jump to a decision or filter the action log by <b>Searched moves</b>. <b>Compare moves</b> shows each legal option and the search estimates from the acting player's perspective. ${sampleNote}</p>`:''}
    <h4>Reading the board</h4>
    <p>Each side’s color identifies its units. The number on a unit is current Might. Solid runes are ready. Outlines indicate exhausted runes. ${icon('ready',14)} means ready and ${icon('used',14)} means exhausted. The crossed swords on a combat row show total unstunned Might. Gold outlines mark activity in the selected decision.</p>
    <p>Select a unit, battlefield or legend for details. Open Hand, Deck, Trash or Runes to see either player's zones. Decks appear in draw order. Both hands and hidden cards are available only for offline review.</p>
    <h4>Checking timing</h4>
    <p>Use <b>Inspect</b> to switch between the before and after boards, review automatic effects in order, compare the model’s legal choices, and check core rule references. A single decision can finish one turn and start the next. Choose <b>Moments</b> to jump to a showdown.</p>
    <p>Flags are personal review notes. Choose <b>Flags → Export flags</b> and attach the JSON file to a message for investigation. Saved flags depend on local browser storage.</p>
    <h4>Keyboard</h4>
    <p><kbd>←</kbd> <kbd>→</kbd> Step · <kbd>Shift</kbd> + arrows Jump turns<br><kbd>Space</kbd> Play or pause · <kbd>Home</kbd> Setup · <kbd>End</kbd> Result<br><kbd>F</kbd> Flag · <kbd>I</kbd> Inspect · <kbd>Esc</kbd> Close dialog</p>`,'LaneForge · Origins');
}
const commands={
  before:()=>{stop();showingBefore=true;render()},after:()=>go(step),
  checks,help,compare:compareMoves,searchList,games:gameList,prep:matchSetup,flagSetup:()=>{go(0);flag()},
  flag,flags,export:download,turns:turnList,moments,play:toggle,home:()=>go(0),
  close:()=>$('pop').close(),next:()=>go(step+1),prev:()=>go(step-1),nextturn:()=>go(adjacentTurn(1)),
  prevturn:()=>go(adjacentTurn(-1)),speed:()=>{const on=!!timer;stop();rate=speeds[(speeds.indexOf(rate)+1)%speeds.length];if(on)toggle();transport()},
  zoneback:()=>zone(zoneSeat,zoneName),fieldback:()=>fieldInfo(fieldNo),
  remove:()=>{delete notes[hereKey()];persist();$('pop').close();render();notice('Flag removed')},
  chain:()=>show('Resolution order',chainInfo(),'Decision '+step),
};
document.addEventListener('click',e=>{
  const b=e.target.closest('button');
  if(!b||b.disabled)return;
  const d=b.dataset;
  if(d.cmd)commands[d.cmd]();
  else if(d.search!=null){go(+d.search);compareMoves()}
  else if(d.starter!=null){
    gameList(+d.starter);
    document.querySelector('#starters [aria-pressed=true]').focus({preventScroll:true});
  }
  else if(d.game!=null){$('pop').close();selectGame(+d.game,Number(d.step||0))}
  else if(d.go!=null){
    const inspectCurrent=b.classList.contains('current');
    $('pop').close();
    if(inspectCurrent)tab='inspector';
    go(+d.go);
  }else if(d.tab){stop();tab=d.tab;go(step)}
  else if(d.zone!=null)zone(+d.zone,d.section);
  else if(d.card)cardInfo(d.card,+d.id,d.seat==null?null:+d.seat);
  else if(d.field!=null)fieldInfo(+d.field);
});
$('pop').addEventListener('click',e=>{if(e.target===$('pop'))$('pop').close()});
$('position').addEventListener('input',e=>go(+e.target.value));
document.addEventListener('change',e=>{if(e.target.id==='filter'){stop();filter=e.target.value;renderPane()}});
document.addEventListener('keydown',e=>{
  if($('pop').open||e.metaKey||e.altKey||e.ctrlKey||e.target.tagName==='SELECT')return;
  const cmd={ArrowRight:e.shiftKey?'nextturn':'next',ArrowLeft:e.shiftKey?'prevturn':'prev',
    Home:'home',End:'end',' ':'play',f:'flag',F:'flag',i:'inspect',I:'inspect'}[e.key];
  if(!cmd)return;
  if(e.key===' ' && e.target.tagName==='BUTTON')return;
  e.preventDefault();
  if(cmd==='end')go(last);
  else if(cmd==='inspect'){stop();tab=tab==='log'?'inspector':'log';go(step)}
  else commands[cmd]();
});
document.addEventListener('visibilitychange',()=>{if(document.hidden)stop()});
readNotes();
selectGame(0,start);

