// Review text uses the state on each side of the decision. The prior board
// still knows the names of units killed and spells countered by this step.
const {describeAction, describeEvent, ruleRefs, fieldLabel} = (() => {
  const ids = xs => xs.map(n => '#' + n).join(', ');
  const count = (n, noun) => n + ' ' + noun + (n === 1 ? '' : 's');
  const status = ready => ready ? 'ready' : 'exhausted';
  const fieldLabel = (s, i) => s.fields[i].name +
    (s.fields[0].name === s.fields[1].name ? ' (' + (i + 1) + ')' : '');
  const location = (f, i) => i === -1 ? 'base' : fieldLabel(f.state,i);
  const player = (f, i) => f.state.players[i].legend.split(',')[0];
  const unit = (f, prev, id) => {
    for (const s of [prev.state, f.state]) {
      const piece = s.units.find(u => u.id === id) ||
        s.players.flatMap(p => p.gear).find(g => g.id === id);
      if (piece) return piece.name + ' #' + id;
    }
    return '#' + id;
  };
  const targets = (a, f, prev) => [a.target, ...(a.extra||[])].filter(x=>x!=null)
    .map(uid=>unit(f,prev,uid)).join(' + ');
  function play(a, f, prev) {
    const power = a.accelerate ? ' (accelerated)' : a.card==='Clockwork Keeper' && a.cost?.power ? ' (+1 Calm)' : '';
    const origin = a.source === 'champion' ? ' from champion zone' :
                   a.kind === 'free_play' ? ' from banishment' :
                   a.source === 'hidden' ? ' from hiding' : '';
    const tax = a.extra?.length && ['Meditation','Call to Glory'].includes(a.card);
    const extra = tax ? (a.card === 'Meditation' ? ' · exhausts ' : ' · spends buff on ') +
      unit(f, prev, a.extra[0]) : '';
    const aim = a.target != null ? ' targeting ' + (tax ? unit(f,prev,a.target) : targets(a,f,prev)) : '';
    const dest = a.destination != null ? (a.source==='hidden'||a.card==='Bullet Time'?' at ':' to ') + location(f, a.destination) : '';
    const spell = prev.state.chain.find(x => a.counter_target != null && x.spell_id === a.counter_target);
    return 'Plays ' + a.card + power + origin + aim + dest + extra +
      (spell ? ' targeting ' + spell.name + ' #' + spell.spell_id : '');
  }

  function describeAction(a, f, prev) {
    if (!a) return 'Game setup';
    const where = a.destination != null ? location(f, a.destination) : '';
    const target = a.target != null ? unit(f, prev, a.target) : '';
    switch (a.kind) {
      case 'mulligan': return a.cards.length ? 'Mulligans ' + a.cards.join(' and ') : 'Keeps all four cards';
      case 'free_play':
      case 'play': return play(a, f, prev);
      case 'aim': return 'Selects ' + unit(f,prev,a.extra?.at(-1)??a.target) +
        ' for ' + a.card + ' · hit ' + ((a.extra?.length||0)+1);
      case 'pay': return 'Pays ' + a.cost.any_power + ' power for ' + a.card + ' at ' + where;
      case 'target': {
        if(a.source==='return') return 'Pays '+a.cost.energy+' energy to return '+a.card+' on resolution';
        const choice = a.rune_uid!=null ? 'rune #' + a.rune_uid :
          a.source?.startsWith('legend:') ? player(f,Number(a.source.split(':')[1])) + ' legend' :
          a.source==='trash' ? a.cards.join(' + ') + ' in trash' : targets(a,f,prev);
        return 'Selects ' + (choice||'no targets') + ' for ' + a.card;
      }
      case 'decline': return 'Declines ' + a.card;
      case 'save': return 'Saves ' + target + ' with ' + a.card;
      case 'draw': return 'Chooses to draw with ' + a.card;
      case 'channel': return 'Chooses to channel with ' + a.card;
      case 'discard': return a.source==='Mindsplitter' ? 'Chooses ' + a.card + ' for opponent to discard' :
        'Discards ' + a.card + (a.source ? ' for ' + a.source : '');
      case 'activate': return 'Activates ' + a.card + (a.source === 'legend' ? '' : ' #' + a.source) +
        (target ? (a.card === 'Malzahar, Fanatic' ? ' sacrificing ' : ' targeting ') + target : '') +
        (where ? ' to ' + where : '') + (a.cards?.length ? ' · recycles ' + a.cards.join(', ') : '');
      case 'hide': return 'Hides ' + a.card + ' at ' + where;
      case 'add': return 'Adds ' + a.source + ' from ' + a.card + (a.rune_uid == null ? '' : ' #' + a.rune_uid);
      case 'end': return 'Ends the main phase';
      case 'pass': return prev.state.chain.length ? 'Passes priority' : 'Passes Focus';
      case 'move':
      case 'join':
      case 'commit': {
        // An unchosen move must never borrow the recorded move's group.
        const move = f.events.find(e => e.kind === 'move');
        if (move && a.kind === f.action?.kind && a.target === f.action.target &&
            a.destination === f.action.destination) {
          return 'Moves ' + (move.units.length === 1 ? unit(f, prev, move.units[0]) :
            count(move.units.length, 'unit')) + ' to ' + where;
        }
        if (a.kind === 'commit') return 'Moves ' + ids(prev.state.moving) + ' to ' + where;
        return 'Selects ' + target + ' for move to ' + where;
      }
      case 'assign': {
        const hit = f.events.find(e => e.kind === 'assign' && e.target === a.target);
        return 'Assigns ' + (hit ? hit.amount + ' ' : '') + 'damage to ' + target;
      }
      case 'order': return 'Orders ' + a.card + ' next' +
        (target ? ' for ' + target : where ? ' at ' + where : '') + ' (trigger ' + (Number(a.source) + 1) + ')';
      case 'select_showdown': return 'Opens showdown at ' + where;
      case 'select_rune': return 'Selects rune #' + a.rune_uid + ' for ' + a.card;
      case 'recycle_rune': return 'Recycles '+a.source+' rune #'+a.rune_uid+' for '+a.card;
      case 'spend_buff': return 'Spends the buff on '+target+' for '+a.card;
      case 'kill_gear': return 'Chooses to kill '+target+' with '+a.card;
      case 'stun': return 'Chooses to stun '+target+' with '+a.card;
      case 'finish_targets': return 'Finishes choosing runes for ' + a.card;
      case 'keep': return a.source==='The Candlelit Sanctum' ? 'Keeps on top, first to last · '+a.cards.join(' → ') :
        a.source==='Stacked Deck' ? 'Takes ' + a.card + ' into hand' : 'Keeps ' + a.card + ' on top';
      case 'recycle': return a.source==='The Candlelit Sanctum' ? 'Recycles '+a.cards.join(' and ')+' with '+a.source :
        a.source==='Sabotage' ? 'Chooses ' + a.card + ' for opponent to recycle' :
        'Recycles ' + a.card + ' to the bottom';
      case 'summon': return 'Summons ' + a.card + ' to ' + where;
      default: return [a.kind.replaceAll('_',' '),a.card,target,where].filter(Boolean).join(' · ');
    }
  }

  function payment(e) {
    const cost = [], sources = [];
    if (e.energy) cost.push(e.energy + ' energy');
    if (e.power) cost.push(e.power + ' ' + e.domain + ' power');
    if (e.any_power) cost.push(e.any_power + ' power of any domain');
    if (e.exhausted.length) sources.push('exhausts ' + (e.exhausted.length === 1 ? 'rune ' : 'runes ') + ids(e.exhausted));
    if (e.recycled.length) sources.push('recycles ' + (e.recycled.length === 1 ? 'rune ' : 'runes ') + ids(e.recycled));
    if (e.gear.length) sources.push('exhausts gear ' + ids(e.gear));
    if (e.legend) sources.push('exhausts legend');
    return (cost.length ? 'pays ' + cost.join(' + ') : 'pays no energy or power') +
      (sources.length ? ' · ' + sources.join(' · ') : '');
  }

  function describeEvent(e, f, prev) {
    const p = e.player == null ? '' : player(f, e.player);
    const field = e.field == null ? '' : location(f, e.field);
    const ref = id => unit(f, prev, id);
    switch (e.kind) {
      case 'setup': return e.legend + ' · ' + e.champion + ' · ' + e.battlefield +
        ' · ' + e.main + ' main + ' + e.runes + ' runes';
      case 'phase': return 'Turn ' + e.turn + ' · ' + p + ' · ' + e.phase[0].toUpperCase() + e.phase.slice(1);
      case 'mulligan': return p + (e.count ? ' recycles ' + count(e.count, 'card') + ' to the bottom' : ' keeps all four cards');
      case 'draw': return p + ' draws ' + count(e.count, 'card');
      case 'reveal': return p + ' reveals ' + (e.cards.join(', ') || 'no cards');
      case 'banish': return p + ' banishes ' + e.card;
      case 'recycle_rune': return p+' recycles '+e.domain+' rune #'+e.rune+' without adding Power';
      case 'stun': return ref(e.unit)+' is stunned';
      case 'extra_turn': return p+' gets an extra turn after this one';
      case 'prevent_damage': return e.card+' prevents spell and ability damage this turn';
      case 'prevented': return e.amount+' damage from '+e.card+' to '+ref(e.unit)+' prevented';
      case 'temporary': return ref(e.uid)+' gains Temporary';
      case 'discard': return p + ' discards ' + e.card;
      case 'return': return ref(e.uid) + ' returns to ' + p + '’s hand';
      case 'recycle': return p + ' recycles ' + count(e.count, 'card') + ' to the bottom';
      case 'recover': return p + ' returns ' + e.card + ' from trash to hand';
      case 'spend_buff': return p + ' spends the buff on ' + ref(e.unit);
      case 'exhaust': return p + ' exhausts ' + ref(e.unit);
      case 'save': return e.card + ' heals, exhausts and recalls ' + ref(e.uid);
      case 'bonus_point': return p + ' gains ' + count(e.points,'point') + ' from ' + e.card;
      case 'channel': return p + ' channels ' + e.count + (e.count !== e.requested ? ' of ' + e.requested : '') +
        (e.count ? ' ' + status(e.ready) + ' · ' + e.domains.join(', ') : ' runes');
      case 'burn_out': return p + ' burns out · ' + e.recycled + ' recycled · ' + player(f, 1-e.player) + ' +' + e.points;
      case 'priority': return p + ' has priority · ' + e.window;
      case 'pass': return p + (e.window === 'chain' ? ' passes priority' : ' passes Focus');
      case 'focus': return p + ' has Focus at ' + field;
      case 'payment': return p + ' ' + payment(e);
      case 'add': return p + ' adds ' + (e.amount || 1) + ' ' + e.mode + ' from ' + e.source +
        (e.rune == null ? '' : ' #' + e.rune);
      case 'play':
      case 'activate': {
        const action = describeAction(f.action, f, prev);
        return p + ' ' + action[0].toLowerCase() + action.slice(1);
      }
      case 'hide': return p + ' hides ' + f.action.card + ' at ' + field;
      case 'move': return p + ' exhausts and moves ' + e.units.map(ref).join(', ') + ' to ' + location(f, e.destination);
      case 'effect_move': return ref(e.unit) + ' moves to ' + location(f, e.destination) + ' by effect';
      case 'enter': return e.card + ' #' + e.uid + ' enters ' + status(e.ready) + ' at ' + location(f, e.location);
      case 'trigger': return p + ' · ' + e.card + (e.delayed ? ' delayed trigger' : ' triggers') +
        (e.target != null ? ' · #' + e.target : '') + (e.extra?.length?' · targets '+ids(e.extra):'') +
        (e.runes?.length ? ' · runes ' + ids(e.runes) : '');
      case 'resolve': return p + ' resolves ' + e.card + ' · ' + e.category;
      case 'counter': return p + ' counters ' + e.card + ' #' + e.spell_id;
      case 'ready_rune': return p + ' readies rune #' + e.rune;
      case 'damage': return e.card + ' deals ' + e.amount + ' to ' + ref(e.unit);
      case 'kill': return e.card + ' #' + e.uid + ' dies';
      case 'showdown': return p + ' opens ' + (e.combat ? 'combat' : 'a non-combat showdown') + ' at ' + field;
      case 'promote': return 'Showdown becomes combat at ' + field;
      case 'designate': return ref(e.unit) + ' · ' + e.role;
      case 'showdown_close': return 'Showdown closes at ' + field;
      case 'showdown_result': return (p ? 'Only ' + p + ' remains at ' : 'No units remain at ') + field;
      case 'combat_total': return p + ' has ' + e.amount + ' damage to assign';
      case 'assign': return p + ' assigns ' + e.amount + ' damage to ' + ref(e.target);
      case 'combat_damage': return 'Simultaneous combat damage · ' + (e.assigned.map(([id, n]) => n + ' to #' + id).join(', ') || 'none');
      case 'recall': return ref(e.uid) + ' recalled to base';
      case 'combat_result': return p ? p + ' wins combat at ' + field :
        'No Result · ' + ({recall:'attackers recalled', both:'both sides remain', empty:'no survivors'}[e.reason] || e.reason);
      case 'combat_end': return 'Combat ends at ' + field;
      case 'control': return p ? p + ' gains control of ' + field : field + ' becomes uncontrolled';
      case 'score': return p + ' ' + e.method + 's ' + field + (e.points ? ' · +1 point' : ' · draw instead of the last point');
      case 'heal_all': return 'Heal all units' + (e.healed.length ? ' · damage cleared on ' + ids(e.healed) : ' · no damage marked');
      case 'expire': return 'This-turn effects expire together';
      case 'empty_pools': return 'Both rune pools empty';
      case 'victory': return p + ' wins ' + e.points[e.player] + '–' + e.points[1-e.player];
      default: return [p,e.kind.replaceAll('_',' '),e.card,e.unit!=null?ref(e.unit):'',field].filter(Boolean).join(' · ');
    }
  }

  function ruleRefs(f, prev, format=487) {
    if (!f.action) return 'CR 110–116 · '+format;
    const a = f.action, state = prev.state;
    const phase = {
      mulligan:'117 · 417', end:'317 · 315 · '+format+'.7',
      move:'144 · 447–455', join:'144 · 447–455', commit:'144 · 447–455',
      pass:state.chain.length ? '337–340' : '345–348',
      play:'349–359', free_play:'349–359', aim:'355', target:'355 · 383', pay:'359',
      activate:'399–407', hide:'422 · 811', add:'430', draw:'414', channel:'431',
      discard:'423', save:'367–370', decline:state.phase==='replacement'?'367–370':'383',
      order:'383.3.d', select_showdown:'323.11–12',
      select_rune:'355 · 383', finish_targets:'355 · 383',
      recycle_rune:'355.10.f · 417', spend_buff:'383 · 427', kill_gear:'355.12', stun:'355.11 · 424',
      keep:a.source==='Stacked Deck'?'359 · 417':a.source==='The Candlelit Sanctum'?'383 · 355.10.a':'437 · 817',
      recycle:a.source==='The Candlelit Sanctum'?'383 · 417':a.source==='Sabotage'?'359 · 417':'417 · 437 · 817',
      summon:'185 · 420.3', assign:'467',
    }[a.kind];
    const refs = [phase];
    const has = kind => f.events.some(e => e.kind === kind);
    if (a.kind === 'play' || a.kind === 'activate') {
      if (state.chain.length) refs.push('813');
      else if (state.showdown) refs.push('806 · 813');
      if (a.accelerate) refs.push('805');
      if (a.source === 'hidden') refs.push('811');
      if (a.cost?.any_power && a.target!=null) refs.push('809');
    }
    if (has('counter')) refs.push('426');
    if (has('extra_turn')) refs.push('734–738');
    if (has('prevented') || has('prevent_damage')) refs.push('438');
    if (has('temporary')) refs.push('816');
    if (has('combat_result') || has('combat_damage')) refs.push('468');
    else if (has('showdown')) refs.push(f.state.showdown?.combat ? '466' : '344–348');
    else if (has('combat_total') && a.kind !== 'assign') refs.push('467');
    if (has('score')) refs.push('469–474');
    return 'CR ' + refs.filter(Boolean).join(' · ');
  }
  return {describeAction, describeEvent, ruleRefs, fieldLabel};
})();
