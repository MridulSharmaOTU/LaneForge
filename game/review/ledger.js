// Review text uses the state on each side of the decision. The prior board
// still knows the names of units killed and spells countered by this step.
const {describeAction, describeEvent, ruleRefs} = (() => {
  const ids = xs => xs.map(n => '#' + n).join(', ');
  const count = (n, noun) => n + ' ' + noun + (n === 1 ? '' : 's');
  const status = ready => ready ? 'ready' : 'exhausted';
  const location = (f, i) => i === -1 ? 'base' : f.state.fields[i].name;
  const player = (f, i) => f.state.players[i].legend.split(',')[0];
  const unit = (f, prev, id) => {
    for (const s of [prev.state, f.state]) {
      const piece = s.units.find(u => u.id === id) ||
        s.players.flatMap(p => p.gear).find(g => g.id === id);
      if (piece) return piece.name + ' #' + id;
    }
    return '#' + id;
  };
  function play(a, f, prev) {
    const power = a.accelerate ? ' (accelerated)' : '';
    const origin = a.source === 'champion' ? ' from champion zone' :
                   a.source === 'hidden' ? ' from hiding' : '';
    const aim = a.target != null ? ' targeting ' + unit(f, prev, a.target) : '';
    const dest = a.destination != null ? ' to ' + location(f, a.destination) : '';
    const spell = prev.state.chain.find(x => a.counter_target != null && x.spell_id === a.counter_target);
    return 'Plays ' + a.card + power + origin + aim + dest +
      (spell ? ' targeting ' + spell.name + ' #' + spell.spell_id : '');
  }

  function describeAction(a, f, prev) {
    if (!a) return 'Game setup';
    const where = a.destination != null ? location(f, a.destination) : '';
    const target = a.target != null ? unit(f, prev, a.target) : '';
    switch (a.kind) {
      case 'mulligan': return a.cards.length ? 'Mulligans ' + a.cards.join(' and ') : 'Keeps all four cards';
      case 'play': return play(a, f, prev);
      case 'activate': return 'Activates ' + a.card + (a.source === 'legend' ? '' : ' #' + a.source) +
        (target ? (a.card === 'Malzahar, Fanatic' ? ' sacrificing ' : ' targeting ') + target : '');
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
      case 'finish_targets': return 'Finishes choosing runes for ' + a.card;
      case 'keep': return 'Keeps ' + a.card + ' on top';
      case 'recycle': return 'Recycles ' + a.card + ' to the bottom';
      case 'summon': return 'Summons ' + a.card + ' to ' + where;
      default: return a.kind;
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
        (e.target != null ? ' · #' + e.target : '') + (e.runes.length ? ' · runes ' + ids(e.runes) : '');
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
      default: return e.kind;
    }
  }

  function ruleRefs(f, prev) {
    if (!f.action) return 'CR 110–116 · 487';
    const a = f.action, state = prev.state;
    const phase = {
      mulligan:'117 · 417', end:'317 · 315 · 487.7',
      move:'144 · 447–455', join:'144 · 447–455', commit:'144 · 447–455',
      pass:state.chain.length ? '337–340' : '345–348',
      play:'349–359', activate:'399–407', hide:'422 · 811', add:'430',
      order:'383.3.d', select_showdown:'323.11–12',
      select_rune:'355 · 383', finish_targets:'355 · 383',
      keep:'437 · 817', recycle:'417 · 437 · 817', summon:'185 · 420.3', assign:'467',
    }[a.kind];
    const refs = [phase];
    const has = kind => f.events.some(e => e.kind === kind);
    if (a.kind === 'play' || a.kind === 'activate') {
      if (state.chain.length) refs.push('813');
      else if (state.showdown) refs.push('806 · 813');
      if (a.accelerate) refs.push('805');
      if (a.source === 'hidden') refs.push('811');
      if (a.cost?.any_power) refs.push('809');
    }
    if (has('counter')) refs.push('426');
    if (has('combat_result') || has('combat_damage')) refs.push('468');
    else if (has('showdown')) refs.push(f.state.showdown?.combat ? '466' : '344–348');
    else if (has('combat_total') && a.kind !== 'assign') refs.push('467');
    if (has('score')) refs.push('469–474');
    return 'CR ' + refs.filter(Boolean).join(' · ');
  }
  return {describeAction, describeEvent, ruleRefs};
})();
