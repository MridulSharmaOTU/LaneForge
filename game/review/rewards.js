
const $ = id => document.getElementById(id);
const esc = v => String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const fmt = n => Math.abs(n) > 99999 ? n.toExponential(2) :
  n.toLocaleString('en-US',{maximumFractionDigits:3}).replace(/^-0$/, '0');
const diff = n => `<span class="${n>0?'s0':n<0?'s1':'zero'}">${n>0?'+':''}${fmt(n)}</span>`;
const seats = g => [g.frames[0].state.turn_player, 1-g.frames[0].state.turn_player];
const names = g => seats(g).map(i=>g.frames[0].state.players[i].legend.split(',')[0]);
const turnName = t => t ? 'Turn '+t : 'Mulligan';
const price = {...weights}, keys = Object.keys(price);
const labels = {
  energy:'Energy spent', power:'Power spent', might:'Lasting Might', damage:'Damage',
  cards:'Cards in hand', combat:'Combat wins', overcommit:'Excess spending',
  penultimate:'Win setup', win:'Game win'
};
let game, pair, turns, steps, turn, step, scope, plotTurns;
const amounts = (raw, key) => raw.map(v=>(v[key]||0)*price[key]);
const zeros = () => [{},{}];
function add(raw, pair){
  for (const s of [0,1])
    for (const [k,n] of Object.entries(pair[s])) raw[s][k]=(raw[s][k]||0)+n;
  return raw;
}
function total(raw, rates=price){
  return raw.map(r=>Object.entries(r).reduce((n,[k,qty])=>n+qty*rates[k],0));
}

// Mirror RewardStream over settled entries. Any conditional advance is deducted
// at victory. A changed weight can change the entire curve, including its scale.
function recalculate(){
  let balance=0, advanced=0, ordinary=0;
  const raw=zeros();
  for (const item of steps){
    add(raw,item.raw);
    item.values=total(item.raw);
    item.total=total(raw);
    item.play=raw.map(r=>Object.entries(r).reduce((n,[k,qty])=>
      k==='penultimate'||k==='win'?n:n+qty*price[k],0));
    let change=0;
    for(const s of [0,1]){
      const sign=s===0?1:-1;
      for (const [k,n] of Object.entries(item.raw[s])) {
        if(k!=='win' && k!=='penultimate') change+=sign*n*price[k];
      }
      if(item.raw[s].penultimate) advanced=sign*Math.min(.75,price.penultimate/price.win);
      if(item.raw[s].win) advanced=sign;
    }
    ordinary+=change;
    const next=.25*Math.tanh(4*ordinary/price.win)+advanced;
    item.training=next-balance;
    item.train=[next,-next];
    balance=next;
  }
  render();
}

function loadGame(){
  game=games[+$('game').value];
  pair=names(game);
  const seatsHere=seats(game), opening=game.frames[0].state;
  const reverse=games.findIndex(g=>g!==game && seatsHere.every((s,i)=>game.decks[s]===g.decks[seats(g)[1-i]]));
  $('reverse').hidden=reverse<0;
  $('reverse').onclick=()=>{ $('game').value=reverse;loadGame(); };
  turns=[];
  steps=game.frames.slice(1).map((f,i)=>{
    const prev=game.frames[i], t=prev.turn;
    if(!turns[t]) turns[t]=[];
    const events=f.events.filter(e=>!['assign','move'].includes(e.kind) && (e.kind!=='draw'||e.turn));
    const detail=events.map(e=>e.kind==='expire'?
      'Lasting Might '+seatsHere.map(s=>e.might[s]).join('–'):describeEvent(e,f,prev)).join(' · ');
    const item={id:i+1,t,after:f.turn,actor:seatsHere.indexOf(f.actor),raw:seatsHere.map(s=>f.units[s]),
                action:describeAction(f.action,f,prev),detail};
    turns[t].push(item);
    return item;
  });
  const last=game.frames.at(-1).state;
  const outcome=game.truncated?'Step limit reached':game.winner==null?'Draw':
    pair[seatsHere.indexOf(game.winner)]+' wins';
  $('result').textContent=outcome+' · '+seatsHere.map(s=>last.players[s].points).join('–')+' · Goal '+game.goal;
  $('goal').textContent=seatsHere.map(s=>opening.fields[s].name).join('  /  ');
  $('setups').replaceChildren();
  function shortcut(label,id,style){
    const button=document.createElement('button');
    button.className=style;
    button.textContent=label+' · #'+id;
    button.onclick=()=>chooseStep(steps[id-1]);
    $('setups').append(button);
  }
  for(const setup of game.setups){
    const s=seatsHere.indexOf(setup.seat);
    const label=pair[s]+' · Point '+(game.goal-1)+' · '+setup.result;
    shortcut(label,setup.index,'s'+s);
    const extra=setup.threat?' · Both fields controlled at handoff':'';
    const cost=setup.cost?' · Capture cost '+fmt(setup.cost)+' energy equivalents':'';
    const item=steps[setup.index-1];
    item.detail+=' · '+setup.result+cost+extra;
    for(const id of setup.excess) shortcut(pair[s]+' · Excess payment',id,'excess');
  }
  $('turn').replaceChildren(...turns.map((_,t)=>new Option(turnName(t),t)));
  $('jump').max=steps.length;
  $('jump').value='';
  $('jump').title='Jump to decision 1–'+steps.length;
  for(const key of keys.filter(k=>k.startsWith('point_'))){
    const points=Object.keys(game.tiers).filter(p=>game.tiers[p]===key);
    const label=!points.length?'Tier '+key.slice(-1)+' (unused)':points.length===1?'Point '+points[0]:
      'Points '+points[0]+'–'+points.at(-1);
    $('label-'+key).textContent=label;
    $('label-'+key).title='Reward tier '+key.slice(-1);
  }
  $('label-penultimate').textContent='Point '+(game.goal-1)+' hold setup';
  scope='whole';
  turn=turns.length>1?1:0;
  step=turns[turn][0];
  $('entries').scrollTop=0;
  recalculate();
}

function breakdown(){
  const focus=scope==='whole'?steps:scope==='oneTurn'?turns[turn]:[step];
  $('oneTurn').textContent=turnName(turn);
  $('oneStep').textContent='Decision #'+step.id;
  for(const b of document.querySelectorAll('.tabs button')) b.setAttribute('aria-pressed',b.id===scope);
  const text=scope==='whole'?steps.length+' decisions · '+game.frames.at(-1).turn+' turns':
    scope==='oneTurn'?'Decisions #'+focus[0].id+'–'+focus.at(-1).id:pair[step.actor]+' · '+step.action;
  $('scope').textContent=text+' · Net = '+pair[0]+' − '+pair[1];
  const raw=focus.reduce((r,it)=>add(r,it.raw),zeros());
  for(const key of keys){
    const [a,b]=amounts(raw,key);
    const cells=$('row-'+key).cells;
    for(const [i,n] of [a,b].entries()){
      const qty=raw[i][key]||0;
      cells[i+2].textContent=qty?fmt(n):'—';
      cells[i+2].className=qty?'s'+i:'zero';
      cells[i+2].title=pair[i]+' · '+qty+' × '+price[key]+' = '+fmt(n);
    }
    cells[4].innerHTML=diff(a-b);
  }
  const [a,b]=total(raw), train=focus.reduce((n,it)=>n+it.training,0);
  $('first').textContent=fmt(a);
  $('second').textContent=fmt(b);
  $('net').innerHTML=diff(a-b);
  $('train0').textContent=fmt(train);
  $('train1').textContent=fmt(-train);
  if(!$('export').disabled){
    const [oldA,oldB]=total(raw,weights);
    $('status').innerHTML=keys.some(k=>price[k]!==weights[k])?
      'Original net '+diff(oldA-oldB)+' · Change '+diff((a-b)-(oldA-oldB))+' · Replay unchanged':
      'Adjust a weight to rescore every replay. Actions and game results stay fixed.';
  }
  for(const row of $('entries').children) row.setAttribute('aria-pressed',scope==='oneStep' && +row.dataset.id===step.id);
}

function log(){
  $('turn').value=turn;
  $('prev').disabled=!turn;
  $('next').disabled=turn===turns.length-1;
  const scroll=$('entries').scrollTop;
  $('entries').innerHTML=turns[turn].map(it=>{
    const [a,b]=it.values;
    const transition=it.after!==it.t?' → T'+it.after:'';
    return `<button class="entry" data-id="${it.id}">
      <span>${it.id}</span>
      <span><b class="s${it.actor}">${esc(pair[it.actor])}</b> · ${esc(it.action)}${transition}
        ${it.detail?'<small>'+esc(it.detail)+'</small>':''}</span>
      <span class="${a?'s0':'zero'}">${fmt(a)}</span>
      <span class="${b?'s1':'zero'}">${fmt(b)}</span>
      ${diff(a-b)}</button>`;
  }).join('');
  $('entries').scrollTop=scroll;
}
function chart(){
  const svg=$('chart'), mode=$('scale').value;
  const points=turns.map(group=>group.at(-1)[mode]);
  const w=svg.clientWidth,h=svg.clientHeight;
  const start=50, end=w-14, top=11, bottom=h-28;
  const min=Math.min(0,...points.flat()), max=Math.max(0,...points.flat())||1;
  const x=t=>start+(end-start)*t/Math.max(1,points.length-1);
  const y=v=>bottom-(bottom-top)*(v-min)/(max-min);
  plotTurns=px=>Math.max(0,Math.min(points.length-1,Math.round((px-start)/(end-start)*(points.length-1))));
  svg.setAttribute('viewBox',`0 0 ${w} ${h}`);
  svg.setAttribute('aria-label',$('scale').selectedOptions[0].text+' through each turn');
  $('players').innerHTML=pair.map((name,s)=>`
    <div class="player s${s}"><i>${crest(name)}</i>
      <div><b>${esc(name)}</b><small>P${s+1} · ${s?'Second':'First'}</small></div>
      <strong>${fmt(points.at(-1)[s])}</strong>
    </div>`).join('');
  let output='';
  for(let n=0;n<=4;n++){
    const v=min+(max-min)*n/4;
    output+=`<path d="M${start} ${y(v)}H${end}" stroke="#2a3749" stroke-dasharray="4 4"/>
       <text x="${start-8}" y="${y(v)+4}" text-anchor="end">${fmt(v)}</text>`;
  }
  if(min<0) output+=`<path d="M${start} ${y(0)}H${end}" stroke="#647389"/>`;
  const interval=Math.max(1,Math.ceil(points.length*30/(end-start)));
  points.forEach((_,t)=>{
    if(t%interval===0||t===turn) {
      if(t!==turn && Math.abs(x(t)-x(turn))<24) return;
      output+=`<text x="${x(t)}" y="${h-7}" text-anchor="middle" class="${turn===t?'highlight':''}">${t||'M'}</text>`;
    }
  });
  output+=`<text x="${start-9}" y="${h-7}" text-anchor="end">Turn</text>
    <path d="M${x(turn)} 0V${bottom+6}" stroke="var(--gold)" opacity=".55"/>`;
  for(const s of [0,1]){
    const coords=points.map((p,t)=>[x(t),y(p[s])]);
    output+=`<g class="s${s}"><defs>
      <linearGradient id="shade${s}" x1="0" x2="0" y1="0" y2="1">
      <stop stop-color="currentColor" stop-opacity=".18"/><stop offset="1" stop-color="currentColor" stop-opacity=".01"/>
      </linearGradient></defs>
      <polygon fill="url(#shade${s})" points="${start},${bottom} ${coords.join(' ')} ${end},${bottom}"/>
      <polyline fill="none" stroke="currentColor" stroke-width="2.3" stroke-linejoin="round" points="${coords.join(' ')}"/>
      ${coords.map(([cx,cy],t)=>`<circle cx="${cx}" cy="${cy}" r="${t===turn?4:2.4}" fill="var(--panel)" stroke="currentColor" stroke-width="1.8"/>`).join('')}</g>`;
  }
  svg.innerHTML=output;
}


function render(){
  log();
  breakdown();
  chart();
}
function chooseTurn(t,selected=turns[t][0]){
  turn=t;
  step=selected;
  scope='oneTurn';
  $('entries').scrollTop=0;
  render();
}
function chooseStep(item){
  if(item.t!==turn) chooseTurn(item.t,item);
  step=item;
  scope='oneStep';
  breakdown();
  const row=$('entries').querySelector('[aria-pressed=true]');
  row.scrollIntoView({block:'nearest'});
  if(matchMedia('(max-width:940px)').matches) $('editor').scrollIntoView();
}
function setPrice(){
  let invalid;
  for(const key of keys){
    const input=$(key), v=input.valueAsNumber;
    const valid=Number.isFinite(v) && v>=0 && v<=1e100 && (key!=='win'||v>0);
    input.setAttribute('aria-invalid',!valid);
    input.classList.toggle('edited',v!==weights[key]);
    if(!valid) invalid=key;
  }
  $('export').disabled=!!invalid;
  if(invalid){
    $('status').textContent='Totals paused. Enter weights from 0 to 1e100. Game win must be positive.';
    return;
  }
  for(const key of keys) price[key]=$(key).valueAsNumber;
  recalculate();
}

$('weights').innerHTML=keys.map(k=>`
  <tr id="row-${k}"><th><label id="label-${k}" for="${k}">${labels[k]||k}</label></th>
   <td><input id="${k}" type="number" min="0" max="1e100" step="any" value="${price[k]}" required></td>
   <td></td><td></td><td></td></tr>`).join('');
$('weights').oninput=setPrice;
$('reset').onclick=()=>{ for(const k of keys) $(k).value=weights[k]; setPrice(); };
$('export').onclick=()=>{
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([JSON.stringify(price,null,2)+'\n'],{type:'application/json'}));
  a.download='rewards.json';
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
$('help').onclick=()=>$('guide').showModal();
for(const b of document.querySelectorAll('.tabs button')){
  b.onclick=()=>{ scope=b.id;breakdown(); };
}
$('entries').onclick=e=>{
  const row=e.target.closest('button');
  if(row) chooseStep(steps[+row.dataset.id-1]);
};
$('find').onsubmit=e=>{
  e.preventDefault();
  chooseStep(steps[$('jump').valueAsNumber-1]);
};
$('prev').onclick=()=>chooseTurn(turn-1);
$('next').onclick=()=>chooseTurn(turn+1);
$('turn').onchange=()=>chooseTurn(+$('turn').value);
$('scale').onchange=chart;
const hoverTurn=e=>plotTurns(e.clientX-$('chart').getBoundingClientRect().left);
$('chart').onclick=e=>chooseTurn(hoverTurn(e));
$('chart').onpointermove=e=>{
  const t=hoverTurn(e), values=turns[t].at(-1)[$('scale').value];
  const tip=$('tip');
  tip.innerHTML=turnName(t)+pair.map((n,i)=>`<div class="s${i}">${esc(n)} · ${fmt(values[i])}</div>`).join('');
  tip.hidden=false;
  tip.style.left=Math.max(0,Math.min(e.clientX-$('chart').getBoundingClientRect().left+12,
    $('chart').clientWidth-tip.offsetWidth))+'px';
};
$('chart').onpointerleave=()=>$('tip').hidden=true;
$('game').replaceChildren(...games.map((g,i)=>new Option(`${i+1} · ${names(g).join(' vs ')}`,i)));
$('game').onchange=loadGame;
loadGame();
new ResizeObserver(chart).observe($('plot'));

