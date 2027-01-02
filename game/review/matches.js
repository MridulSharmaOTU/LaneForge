// A match keeps stable player IDs. Each game re-seats the starter at the
// bottom (seat 0), so every boundary between these spaces must be explicit.
const bestOfThree = Boolean(games[0].match);
const indexBySeries = new Map();
const series = [];
const seriesFor = games.map((g,i)=>{
  const id=g.match?.id??g.id;
  if(!indexBySeries.has(id)){
    const group={first:i, number:series.length, indices:[]};
    series.push(group);
    indexBySeries.set(id,group);
  }
  const group=indexBySeries.get(id);
  group.indices.push(i);
  return group;
});
const matchSeat=(m,id) => id===m.starter?0:1;
const gameNumber=g=>g.match?'Game '+g.match.number+' · ':'';
const references=(g,f,p)=>ruleRefs(f,p,g.match?488:487);
const estimateNote='These uncalibrated win estimates describe the position before each choice from the acting player’s perspective. They do not compare possible actions.';

function estimateText(e){
  const pct=p=>(p*100).toFixed(1)+'%';
  return `<span>Game <strong>${pct(e.game)}</strong></span>
    <span>Match <strong>${pct(e.match)}</strong></span>`;
}

function renderSeries(ended){
  const m=game.match;
  if(!m)return;
  const group=seriesFor[gameNo];
  const wins=[m.score[m.starter],m.score[1-m.starter]];
  if(ended && game.winner!=null)wins[game.winner]++;
  const over=Math.max(...wins)>=2;
  // Until game 2 finishes, the existence of a decider would spoil the result.
  const visible=Math.max(2,m.number+(ended?1:0));
  const nav=group.indices.slice(0,visible).map((i,j)=>
    `<button data-game="${i}" aria-pressed="${i===gameNo}" title="Go to Game ${j+1} setup">Game ${j+1}</button>`).join('');
  const chooser=matchSeat(m,m.chooser);
  const estimate=cur.evaluation;
  const context=estimate?
    `<span class="est-label">Uncalibrated${searched.length?"":" win estimates"} before #${step}</span>
       ${label(estimate.actor)} ${estimateText(estimate)}`:
    `${label(chooser)} chose to go ${chooser===0?'first':'second'}`;
  const title=over?'Match won':ended?'After Game '+m.number:'Before Game '+m.number;
  $('series').hidden=false;
  $('series').innerHTML=`
    <div id="seriesScore" title="${title}" aria-label="Match score · ${title}">
      <span class="cap">${over?'Final':'Match'}</span>${label(0)}
      <strong>${wins[0]} <span>–</span> ${wins[1]}</strong> ${label(1)}
    </div>
    <div id="gameSteps" aria-label="Switch games within this match">${nav}</div>
    <button class="prep" data-cmd="prep" aria-haspopup="dialog">${icon('layers',15)} Setup &amp; sideboard</button>
    ${searched.length?`<button class="compare" data-cmd="compare" aria-haspopup="dialog">${icon('tree',15)} ${cur.search?'Compare moves':'Search · '+searched.length}</button>`:''}
    <div id="modelEstimate" title="${estimate?estimateNote:''}">${context}</div>`;
}

function prepChip(card,qty){
  const name=esc(card), text=(qty?qty+' × ':'')+name;
  return cards[card]?`<button class="prepchip" data-card="${name}">${text}</button>`:`<span>${text}</span>`;
}

function prepSeat(seat){
  const m=game.match, id=seat===0?m.starter:1-m.starter;
  const opening=frames[0].state.players[seat], swaps=m.swaps[id];
  const changed=Object.keys(swaps.in).length>0;
  const list=xs=>xs.map(card=>prepChip(card)).join('');
  const exchange=entries=>Object.entries(entries).map(([card,n])=>prepChip(card,n)).join('');
  const otherFields=m.unused[id].filter(card=>card!==m.fields[id]);
  const mode=!otherFields.length?' · last available':m.learn_fields===false?' · fixed plan':
    m.learn_fields?' · model choice':'';
  const previous=seriesFor[gameNo].indices.slice(0,m.number-1).map(i=>games[i].match.fields[id]);
  return `<section class="prepseat p${seat}">
    <div class="seathead"><span class="tiny">${crest(names[seat])}</span>
      ${label(seat)} <small>${seat?'Second':'First'}</small></div>
    <h4>Chosen champion</h4>${prepChip(opening.champion)}
    <h4>Battlefield${mode}</h4>${prepChip(m.fields[id])}
    ${otherFields.length?`<small>Also available</small>${list(otherFields)}`:''}
    ${previous.length?`<small>Earlier fields</small>${list(previous)}`:''}
    <h4>Sideboard · private</h4>
    ${changed?`<div class="incoming"><small>In</small>${exchange(swaps.in)}</div>
      <div class="outgoing"><small>Out</small>${exchange(swaps.out)}</div>`:
      `<p>${m.number===1?'Registered deck':'No changes from Game 1'}</p>`}
    <h4>Public cards · earlier games</h4>
    ${m.seen[id].length?list(m.seen[id]):'<p>None recorded</p>'}
  </section>`;
}

function setupLog(m){
  if(!m.choices?.length)return '';
  const wording={battlefield:'Presents',first:'Chooses to go first',second:'Chooses to go second',
    board_in:'Adds',board_out:'Removes',board_done:'Confirms sideboard'};
  const rows=m.choices.map(({action,player,evaluation},i)=>{
    const [game,match]=evaluation;
    return `<li><span>${i+1}</span>${label(matchSeat(m,player))}
        <span>${esc(wording[action.kind]||action.kind)} ${esc(action.card||'')}</span>
        <span>${estimateText({game,match})}</span></li>`;
  }).join('');
  return `<details id="setupLog"><summary>Setup decisions &amp; win estimates · ${m.choices.length}</summary>
    <p class="muted">${estimateNote}</p><ol>${rows}</ol></details>`;
}

function matchSetup(){
  const m=game.match, group=seriesFor[gameNo];
  const chooser=matchSeat(m,m.chooser);
  const preScore=[m.score[m.starter],m.score[1-m.starter]].join('–');
  show('Game '+m.number+' setup',
    `<div id="prepSummary">
      <p>${label(chooser)} ${m.number===1?'won the roll':'lost the previous game'} and chose to go <b>${chooser===0?'first':'second'}</b>.</p>
      ${searchCheckpoint(m.analysis,true)}
      <p class="muted">Swaps compare this game with the registered list. Only this offline review reveals both players’ private choices. Earlier public cards show what each player exposed, regardless of what they kept in their deck.</p>
      ${setupLog(m)}
      <div class="prepgrid">${prepSeat(0)}${prepSeat(1)}</div>
      <div class="prepfoot"><button data-cmd="flagSetup">${icon('flag',15)} Flag setup</button>
      <button data-game="${group.indices.at(-1)}">Jump to last game ${icon('right',16)}</button></div>
    </div>`,
    `Match ${serial(group.number)} · ${names[0]} ${preScore} ${names[1]}`);
}

function matchList(active){
  const grouped=series.length>6 && starters.length>1;
  const tabs=grouped?`<h4>Game 1 starting deck</h4><div id="starters">${starters.map((name,i)=>
    `<button data-starter="${i}" aria-pressed="${i===active}" class="p0"><span class="tiny">${crest(name)}</span>${esc(name)}</button>`
  ).join('')}</div>`:'';
  const flags=listNotes();
  const rows=series.map(group=>{
    const g=games[group.first];
    if(grouped && legend(g)!==starters[active])return '';
    const count=flags.filter(x=>seriesFor[x.i]===group).length;
    return `<button class="item gameitem ${seriesFor[gameNo]===group?'selected':''}" data-game="${group.first}">
      <span class="cap">${serial(group.number)}</span>
      <span class="tiny p1">${crest(legend(g,1))}</span>
      <span><b>${esc(pair(g))}</b><small>${esc(site(g))} · ${esc(site(g,1))}</small></span>
      <span class="gameinfo">${count?icon('flag',12)+count:''}</span>${icon('right',16)}</button>`;
  }).join('');
  show('Choose a match',tabs+`<div id="matches">${rows}</div>`,
    'Origins · Best of 3 · '+series.length+(series.length===1?' match':' matches'));
}

// Only verified legal options and aggregate root statistics are available.
// The replay's private zones and recorded future are never used to score a move.
const countPaths=s=>s.simulations.toLocaleString('en-US')+(s.simulations===1?' simulation':' simulations');
const sampleNote='A few visits can give a misleading estimate. Small differences may be sampling noise.';
function searchCheckpoint(a,setup=false){
  if(a?.search_mode!=='tree')return '';
  const count=n=>esc(n.toLocaleString('en-US'));
  return `<div class="searchModel">
    <span>${icon('tree',14)} Checkpoint · Round ${count(a.round)}</span>
    <span>${count(a.trained_matches)} training matches</span>
    ${setup?`<span>Tree search · ${count(a.simulations)} requested simulations per move · Turn limit ${count(a.turns)}</span>`:''}
  </div>`;
}

// These flags guide review. Adaptive visits and model estimates do not
// constitute independent trials, so no confidence interval is implied.
const lowVisitLimit=8, closeGap=2;
const searchTenths=q=>Math.round(1000*q);
const searchPercent=q=>(searchTenths(q)/10).toFixed(1)+'%';
function searchDiagnostics(search){
  const visited=search.actions.filter(a=>a.visits>0).sort((a,b)=>b.value-a.value);
  const most=visited.reduce((n,a)=>Math.max(n,a.visits),0);
  const leaders=visited.filter(a=>a.visits===most);
  // Compare to the precision shown in the table so displayed ties stay tied.
  const gap=visited.length>1?(searchTenths(visited[0].value)-searchTenths(visited[1].value))/10:null;
  const top=gap>0?visited[0]:null;
  const popular=leaders.length===1?leaders[0]:null;
  return {top,popular,gap,split:Boolean(top && popular && top!==popular),
          unvisited:search.actions.length-visited.length,
          low:visited.some(a=>a.visits<lowVisitLimit)};
}
function searchCautions(d){
  const notes=[];
  if(d.split)notes.push('The most visited move and the highest estimate differ.');
  if(d.unvisited)notes.push('Some moves were never sampled.');
  if(d.low)notes.push('Moves marked Low have fewer than '+lowVisitLimit+' visits.');
  if(d.gap!==null && d.gap<=closeGap){
    notes.push('The top two estimates are too close to rank reliably.');
  }
  return notes.length?`<div class="searchNote">${notes.join(' ')}</div>`:'';
}
function searchList(){
  const entries=searched.map(n=>{
    const f=frames[n];
    const {split}=searchDiagnostics(f.search);
    return `<button class="item moment" data-search="${n}">
      <span><small>${searchStep(n)} · ${countPaths(f.search)}</small>
      ${label(f.actor)} · ${esc(frameTitle(f,n))}
      ${split?'<small class="split">Most visits and highest estimate differ</small>':''}</span>${icon('right',15)}</button>`;
  });
  show('Searched moves',searchCheckpoint(game.match.analysis)+entries.join(''),gameNumber(game)+pair(game));
}
function searchStep(n){
  const t=frames[n-1].turn;
  return (t?'Turn '+t:'Mulligan')+' · #'+n;
}
function compareMoves(){
  if(!cur.search)return searchList();
  const search=cur.search;
  const diagnostics=searchDiagnostics(search);
  const entries=search.actions.map((a,i)=>({...a,index:i}));
  // Keep the original legal index. A low-visit move can still be the one played.
  entries.sort((a,b)=>b.visits-a.visits||b.value-a.value||b.prior-a.prior||a.index-b.index);
  const rows=entries.map(({index,prior,value,visits})=>{
    const chosen=index===cur.index;
    const description=describeAction(cur.legal[index],cur,prev);
    const share=100*visits/search.simulations;
    const move=search.actions[index];
    const badges=[
      chosen?'<span class="playedTag">Played</span>':'',
      move===diagnostics.popular?'<span class="visitTag">Most visits</span>':'',
      move===diagnostics.top?'<span class="meanTag">Highest mean</span>':''
    ].join('');
    return `<tr class="${chosen?'played':''}">
      <th scope="row">${esc(description)}${badges?'<div class="moveTags">'+badges+'</div>':''}</th>
      <td>${searchPercent(prior)}</td>
      <td>${visits>0 && visits<lowVisitLimit?'<span class="fewVisits">Low</span>':''}${visits.toLocaleString('en-US')}<div class="sampleBar"><i style="width:${share}%"></i></div></td>
      <td>${value==null?'<span aria-label="Unvisited" title="Unvisited">—</span>':searchPercent(value)}</td>
    </tr>`;
  }).join('');
  const pos=searched.indexOf(step);
  const jump=(n,dir,name)=>`<button ${n==null?'disabled':'data-search="'+n+'"'} aria-label="${name} searched move" title="${name} searched move">${icon(dir,15)}</button>`;
  show('Compare moves',`<section id="searchResults">
    <nav aria-label="Searched moves">
      <span>${label(cur.actor)} · ${countPaths(search)}</span>
      <button data-cmd="searchList" title="All searched moves">${icon('log',15)} ${pos+1} / ${searched.length}</button>
      ${jump(searched[pos-1],'left','Previous')}${jump(searched[pos+1],'right','Next')}
    </nav>
    ${searchCheckpoint(game.match.analysis)}
    <p class="depth">Turn limit ${search.turns} · Deepest path ${search.max_depth} ${search.max_depth===1?'decision':'decisions'} · Uncalibrated estimates</p>
    ${searchCautions(diagnostics)}
    <details><summary>How to read these estimates</summary>
      <p><b>Prior</b> is the initial probability of choosing a move. <b>Visits</b> counts simulations starting with that move.</p>
      <p><b>Match win</b> averages the acting player’s estimated chance of winning the match after that move. Simulations sample unknown cards and future draws. Unfinished lines use model estimates. A dash means the search did not try that move.</p>
      <p>The board shows the position estimate before the decision. <b>Played</b> marks the recorded choice. Tree search favors the most visits and breaks ties by mean estimate, then prior. Only unique leaders get badges.</p>
      <p>${sampleNote} We flag gaps of ${closeGap} percentage points or less and moves with fewer than ${lowVisitLimit} visits for review. Larger gaps can also be misleading. Search allocates visits adaptively, so these flags have no statistical confidence level.</p>
    </details>
    <table aria-label="Search results for legal moves">
      <thead><tr><th scope="col">Legal move</th><th scope="col">Prior</th>
        <th scope="col">Visits</th><th scope="col">Match win</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    </section>`,gameNumber(game)+searchStep(step));
}
