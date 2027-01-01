// Original heraldry for review markers. Geometry is local to a 48-unit square.
// Mirror paired elements about the vertical axis, keeping cutouts transparent.
const crest = (() => {
  const path = (d, opacity = 1) => '<path d="' + d + '" opacity="' + opacity + '"/>';
  const pair = (d, opacity) => {
    const left = path(d, opacity);
    return left + '<g transform="translate(48) scale(-1 1)">' + left + '</g>';
  };
  const gem = (x, y, w, h, opacity) =>
    path(`M${x} ${y - h}l${w} ${h} -${w} ${h} -${w} -${h}Z`, opacity);
  const wheel = (d, count, opacity) =>
    Array.from({length: count}, (_, i) =>
      `<g transform="rotate(${i * 360 / count} 24 24)">${path(d, opacity)}</g>`
    ).join('');
  const sun = wheel('M24 2L28 12H20Z', 8, .7) + gem(24, 24, 10, 10);
  const flight = pair('M20 18Q9 15 2 6L5 18L17 22L6 21L11 28L20 31Z');
  const drake = pair('M18 16L4 7L1 32L8 24L9 30L15 23L19 26L11 16L18 20Z');
  const mane = pair('M3 12L18 20L19 29L11 23L17 34L5 25L10 25Z', .7);
  const sword = path('M24 2L28 9L26 29L35 26L33 32H26V39L28 42L24 46L20 42L22 39V32H15L13 26L22 29L20 9Z');
  const axe = pair('M20 12Q10 11 7 4Q8 15 1 24Q12 26 20 17L11 19L20 15Z');
  const horn = pair('M12 20Q1 21 4 6L13 13L8 12L14 17Z', .78);
  const helmet = pair('M22 9Q10 11 10 22L9 35L20 42L17 29L13 26V23L22 26V20L17 15L22 17Z');
  const shield = path('M24 4Q15 11 6 10Q7 34 24 45Q41 34 42 10Q33 11 24 4ZM24 10L36 14Q35 29 24 38Q13 29 12 14Z', .72);
  const whiskers = pair('M3 20L17 25L5 25L16 30L6 29L19 37L21 29Z', .7);
  const leaf = pair('M21 35Q3 36 3 16Q16 17 20 28L10 22Z');
  const eye = path('M2 24Q24 -1 46 24Q24 49 2 24ZM10 24Q24 9 38 24Q24 39 10 24Z');
  const dart = path('M5 43L12 23L15 30L38 7L41 10L18 33L25 36Z');
  const spark = path('M24 4L29 19L43 24L29 29L24 44L19 29L5 24L19 19Z');
  const flame = path('M20 44C-4 36 16 20 11 14L18 20Q25 13 23 2Q36 10 31 24L39 17Q48 37 28 44Q34 36 26 27Q16 35 20 44Z');
  const crown = path('M5 10L18 20L24 6L30 20L43 10L38 31L24 26L10 31ZM12 34L24 30L36 34L32 39L24 36L16 39Z');
  const rune = pair('M22 3L5 23L22 45V36L12 23L22 12Z', .65);
  const order = pair('M22 8L9 15L13 29L22 38L18 21L22 22Z');
  const calm = pair('M22 35Q3 30 7 12Q13 21 22 23L15 25Z');
  const mind = eye + gem(24, 24, 5, 7);
  const body = path('M24 6L39 22L24 44L9 22ZM24 14L16 22L24 34L32 22Z') + gem(24, 23, 4, 6);
  const chaos = wheel('M24 2L28 16L23 13L18 20L11 17L19 16Z', 5, .85) + gem(24, 24, 5, 6);
  const blade = (angle) => '<g transform="rotate('+angle+' 24 24)">' + sword + '</g>';
  const gust = path('M3 14H27Q34 14 32 9Q30 6 26 11Q27 1 36 5Q44 14 33 19H8ZM6 23H39Q45 23 44 16Q49 27 38 28H13ZM9 32H28Q40 34 34 42Q26 48 23 39Q29 44 30 39Q30 37 24 37H14Z');
  const insignia = {
    'Annie': flame + gem(25, 39, 3, 5) + pair('M4 6L6 10L10 12L6 14L4 18L2 14L0 12L2 10Z', .8),
    'Master Yi': pair('M21 13L2 7L9 19L22 27L18 18L9 14L19 16ZM19 29L6 21L9 29L20 37Z') +
      gem(24, 10, 4, 8) + gem(24, 35, 4, 11),
    'Miss Fortune': pair('M4 8L22 25L17 29L10 22L12 20L4 14ZM22 36L17 41L10 39L4 43L3 39L10 32L13 32L10 30L14 27Z') +
      gem(24, 13, 4, 9,.8) + gem(24, 31, 5, 5),
    'Sett': pair('M2 4L18 14L20 22L8 13L15 25L4 20L13 36L22 43L18 30L10 25L21 29L17 22L12 18L22 23L20 12Z') +
      gem(24, 13, 4, 9) + gem(24, 33, 3, 7,.7),
    'Yasuo': path('M7 41Q36 20 38 2Q45 24 11 45ZM2 34Q27 24 26 9Q32 16 20 25L25 23Q18 33 2 34ZM8 12Q26 3 23 14L18 22Q23 8 8 12Z') +
      path('M37 43Q50 29 42 17Q42 31 21 39Q36 37 40 33Z',.75),
    'Cithria of Cloudfield': leaf + gem(24,13,6,10) + path('M24 24L28 33L24 46L20 33Z',.78),
    'Clockwork Keeper': wheel('M20 4H28L27 10H21Z',8,.74) +
      path('M24 10A14 14 0 1 1 24 38A14 14 0 1 1 24 10ZM24 14A10 10 0 1 0 24 34A10 10 0 1 0 24 14ZM22 16H25V23L31 26L29 29L22 25Z'),
    'Fiora': blade(45) + pair('M7 15Q18 9 21 6L12 6ZM25 39L19 41L24 44Z',.7),
    'First Mate': path('M21 2H25V28H21ZM18 6L3 28L18 25ZM28 4Q49 13 42 27L28 24ZM3 31H45L36 40H13Z') +
      path('M10 42H39L31 45H17Z',.68),
    'Kinkou Monk': pair('M22 30Q15 14 4 13Q8 30 21 35ZM20 38L2 30L9 39L22 42Z') + gem(24,14,6,12),
    'Mindsplitter': pair('M23 10L3 21L10 33L22 37L15 27L17 19L7 22L18 16L21 24L23 19Z') +
      path('M26 1L20 25L25 23L21 46L31 18L25 20L30 1Z'),
    'Mountain Drake': drake + gem(24,21,5,14) + path('M7 43L18 29L24 39L30 29L41 43Z',.72),
    'Pit Rookie': pair('M4 17L11 7L19 11L21 23L15 28L6 25ZM6 29L14 31L19 30L15 40L8 37Z') + gem(24,37,4,7),
    'Qiyana': path('M24 5A19 19 0 1 0 24 43A19 19 0 1 0 24 5ZM24 9A15 15 0 1 1 24 39A15 15 0 1 1 24 9Z') +
      wheel('M24 2L28 9L24 17L20 9Z',4) + gem(24,24,4,5,.7),
    'Ravenbloom Student': flight + path('M23 39L17 46L20 28Q12 16 22 10L31 14L26 15L30 29L31 45Z') + gem(24,5,3,4,.6),
    'Rhasa the Sunderer': pair('M21 17L3 2L8 19L4 17L10 30L17 34L13 23L22 29ZM12 39L21 33L19 43Z') + gem(24,15,4,11) + gem(24,37,3,8),
    'Sneaky Deckhand': path('M4 24Q11 7 20 5Q37 6 44 24L40 38L33 25L23 17L14 25L7 38Z') +
      pair('M22 27L15 24L20 31ZM22 34L10 29L16 39L22 43Z',.74),
    'Thousand-Tailed Watcher': mind + pair('M20 11Q18 4 6 2L16 13L4 11L9 16ZM20 37L12 45L22 42L15 35L2 37Z',.8),
    'Tideturner': path('M4 36Q10 4 38 8Q25 13 31 29Q35 38 46 30Q37 45 18 37Q14 33 4 36ZM12 31L24 32L22 19Z') +
      gem(37,19,4,7),
    'Traveling Merchant': path('M24 2L32 7L28 13H20L14 6ZM16 15H32Q59 42 24 44Q-11 42 16 15ZM24 20L15 29L24 39L33 29Z') + gem(24,29,3,5,.72),
    'Vi': pair('M2 9H8L18 31L22 12H24L24 43L17 40ZM11 7L17 20L20 7Z') + gem(24,7,4,5,.7),
    'Whiteflame Protector': shield + '<g transform="translate(11 10) scale(.55)">'+flame+'</g>',
    'Arena Bar': path('M6 9H32V15H43V29L32 34V41H6ZM32 20V29L38 26V20ZM12 14H16V35H12ZM21 14H25V35H21Z') +
      path('M4 3H34V7H4Z',.75),
    'Dazzling Aurora': wheel('M24 2L27 20L21 15Z',8) + gem(24,24,5,7,.8),
    'Scrapheap': wheel('M19 3H29L28 12L35 15L32 20L19 15Z',6,.85) + body,
    "Zhonya's Hourglass": path('M7 4H41V9H7ZM7 39H41V44H7ZM10 11H38L28 24L38 37H10L20 24ZM18 15L24 22L30 15ZM18 34H30L24 27Z'),
    'Bullet Time': pair('M13 8L18 13V26H8V13ZM8 28H18V34H8Z') + gem(24,34,4,10,.77),
    'Call to Glory': crown + gem(24,42,5,4),
    'Catalyst of Aeons': rune + gem(24,24,9,12),
    'Challenge': blade(42) + blade(-42),
    'En Garde': sword + pair('M9 29L4 23L9 12L11 21L9 28Z',.7),
    'Falling Star': spark + path('M6 16L23 1L16 12ZM33 15L46 1L39 17ZM35 32L45 21L41 31Z',.6),
    'Fight or Flight': flight + sword,
    'Find Your Center': calm + gem(24,14,5,12) + gem(24,39,3,7,.7),
    'Flash': path('M27 2L5 28H21L13 46L43 16H26Z') + gem(8,12,3,6,.6),
    'Gust': gust,
    'Hidden Blade': blade(-45) + gem(34,14,7,9,.68),
    'Icathian Rain': pair('M19 9L6 24L11 26L19 15ZM18 23L10 40L19 33Z') + gem(24,23,4,20),
    'Meditation': leaf + gem(24,14,6,12) + path('M7 37Q24 45 41 37L36 43H12Z',.7),
    'Mobilize': pair('M22 4L4 20L8 27L22 14ZM22 18L8 32L14 37L22 29Z') + gem(24,39,5,7,.72),
    'Primal Strength': flame + pair('M6 29L9 42L1 39Z',.65),
    'Rebuke': pair('M21 9L2 25L21 40V32L13 25L21 18Z') + gem(24,24,4,10,.7),
    'Retreat': path('M28 4L3 24L28 44V30Q39 29 45 40Q43 19 28 18Z'),
    'Ride the Wind': gust + gem(11,8,3,5,.65),
    'Sabotage': eye + blade(36),
    'Showstopper': gem(24,24,10,12) + mane,
    'Stacked Deck': path('M24 4L46 16L24 28L2 16ZM24 10L14 16L24 22L34 16ZM6 22L24 32L42 22L46 25L24 38L2 25ZM6 32L24 42L42 32L46 35L24 47L2 35Z'),
    'Darius': axe + path('M24 1L29 9L26 18V36L30 39L24 47L18 39L22 36V18L19 9Z') +
      pair('M6 28L18 23L19 34Z', .63),
    "Kai'Sa": pair('M19 12L3 5L10 23L20 29L10 15L21 19ZM20 33L3 21L9 32L22 41Z') +
      gem(24, 23, 5, 10, .78) + gem(24, 7, 3, 5),
    'Lee Sin': leaf + path('M24 2L32 16L24 30L16 16ZM24 9L21 16L24 21L27 16Z') +
      pair('M22 38Q12 39 4 34Q10 44 22 43Z', .63),
    'Anivia, Primal': flight + gem(24, 22, 5, 13) + pair('M21 36L14 44L19 32Z', .75),
    'Bilgewater Bully': path('M8 12L14 9L16 23H36L28 30H35L34 35L14 39L8 31L8 24L12 26ZM16 6L21 5L23 20H18ZM24 8H30V20H25ZM33 10L39 12L38 20H33ZM14 42L34 38L33 43L17 46Z'),
    'Blazing Scorcher': drake + path('M24 6L29 24L24 42L19 24ZM24 19L22 24L24 30L26 24Z') +
      pair('M17 29L12 36L20 40Z', .62),
    'Captain Farron': helmet + path('M24 2L34 7L24 14L14 7ZM24 29L28 39L24 46L20 39Z') + mane,
    'Daring Poro': horn + shield + gem(24, 23, 6, 9),
    'Deadbloom Predator': pair('M21 40L6 30L3 14L15 23L6 21L14 31L11 24L19 29ZM20 18L10 10L18 11L16 5L23 10Z') + gem(24, 23, 4, 8, .76),
    'Draven, Showboat': wheel('M27 22Q43 21 36 6Q55 22 32 31L20 23L9 21L12 17Z', 2),
    'Dune Drake': drake + path('M15 9L24 15L33 9L28 26L24 36L20 26ZM12 32L24 40L36 32L24 46Z'),
    'Faithful Manufactor': wheel('M20 3H28L27 12H21Z', 8, .7) +
      path('M24 10A14 14 0 1 0 24 38A14 14 0 1 0 24 10ZM24 16L32 24L24 32L16 24Z'),
    'Jeweled Colossus': gem(24, 17, 10, 14) +
      pair('M20 31L8 14L3 24L7 32L12 25L21 39Z', .7) + gem(24, 39, 4, 6),
    'Lecturing Yordle': pair('M22 20Q14 14 4 16V35Q13 33 22 39ZM18 24L9 21V24L18 27Z') + gem(24, 10, 5, 7, .72),
    'Legion Rearguard': helmet + path('M24 3L30 6L24 23L18 6ZM24 28L28 40L24 45L20 40Z'),
    'Magma Wurm': flame,
    'Malzahar, Fanatic': eye + gem(24, 24, 4, 7) + gem(24, 6, 6, 5, .75) + gem(24, 42, 6, 5, .75),
    'Mega-Mech': pair('M22 6L10 9L7 18L12 32L22 35L20 24L12 18L22 20ZM8 31L2 28V15L6 12Z') + gem(24, 39, 6, 6, .76),
    'Noxus Hopeful': sword + pair('M17 22L6 11L8 20L17 25Z', .7),
    'Pakaa Cub': whiskers + pair('M20 18L17 12L8 5L11 19L17 22L13 14Z') + gem(24, 26, 5, 11),
    'Petty Officer': path('M24 3A8 8 0 1 0 24 19A8 8 0 1 0 24 3ZM24 7A4 4 0 1 0 24 15A4 4 0 1 0 24 7ZM21 19H27V22H34V26H27V37Q35 34 36 30L32 29L43 23L42 36L39 33L24 46L9 33L6 36L5 23L16 29L12 30Q13 34 21 37V26H14V22H21Z'),
    'Pouty Poro': horn + pair('M15 18L23 25L19 34L12 30L8 21L17 26Z') + gem(24, 37, 5, 6, .7),
    'Recruit': shield + path('M24 14L31 22H26V29L24 34L22 29V22H17Z'),
    'Shen, Kinkou': pair('M21 20L7 13L1 5L3 16L17 24L8 23L16 35L22 40L20 27L13 19Z') +
      gem(24, 12, 6, 10) + gem(24, 34, 3, 10, .65),
    'Soaring Scout': flight + path('M19 11L24 6L32 11L27 12L24 41Z'),
    'Sona, Harmonious': pair('M17 4Q0 18 13 32L22 40L22 33Q9 25 13 15L17 20V13L13 10ZM17 15H22V29L18 25Z') +
      gem(24, 8, 4, 6, .74) + gem(24, 41, 6, 5, .74),
    'Sprite': pair('M20 19L3 8Q2 24 17 25Q8 27 9 39L20 31Z') + gem(24, 24, 4, 14, .8),
    'Sprite Mother': pair('M16 20L2 9L6 23L13 25L6 34L18 32L21 28Z') + gem(24, 21, 7, 13) +
      gem(24, 40, 4, 6, .67),
    'Stalwart Poro': horn + path('M24 12L38 22Q34 38 24 42Q14 38 10 22ZM24 18L17 24L24 34L31 24Z'),
    'Sunlit Guardian': sun,
    'Tasty Faefolk': leaf + gem(24, 17, 6, 12) + path('M21 34L26 31V44H21Z', .62),
    'Trifarian Gloryseeker': pair('M21 8L3 4L12 13L20 16L8 15L16 24L20 25Z', .7) + sword,
    'Vanguard Captain': crown + gem(24, 41, 4, 5, .7),
    'Vanguard Sergeant': pair('M22 7L4 20L7 27L22 17ZM22 22L7 32L11 39L22 32Z') + gem(24, 39, 4, 6, .68),
    'Warwick, Hunter': pair('M22 17L6 3L10 17L3 15L10 26L7 27L19 39L15 27L22 31L20 24L11 17L22 21Z') +
      gem(24, 37, 5, 8, .78),
    'Watchful Sentry': eye + gem(24, 24, 4, 8) + pair('M21 9L10 13L13 6Z M21 39L10 35L13 42Z', .7),
    'Wielder of Water': path('M24 1C24 13 8 19 8 30A16 16 0 0 0 40 30Q40 19 30 12Q39 31 23 34Q15 28 25 19Q30 12 24 1Z') + gem(27, 26, 3, 5, .6),
    'Wizened Elder': leaf + path('M24 2L30 18L24 27L18 18ZM24 28L32 43L24 40L16 43Z'),
    'Energy Conduit': rune + path('M30 4L13 27H22L18 43L34 20H25Z'),
    'Iron Ballista': pair('M21 12Q5 15 3 34Q14 18 20 19ZM6 35L20 25L20 30Z') + sword,
    'Mask of Foresight': pair('M22 10L3 4L6 27L18 37L22 30V23L17 17L14 18L19 26L10 22L8 13L22 18Z') + gem(24, 38, 5, 6),
    'Seal of Focus': calm + gem(24, 13, 6, 9),
    'Seal of Insight': mind,
    'Seal of Rage': flame,
    'Seal of Strength': body,
    'Seal of Unity': order,
    'Cannon Barrage': path('M4 30L19 3H29L12 31ZM18 33L35 10H43L24 37ZM13 35L21 39L35 32L30 43H8Z'),
    'Charm': path('M24 42C-15 15 14 -6 24 14C34 -6 63 15 24 42ZM24 18L18 24L24 32L30 24Z'),
    'Cleave': axe + path('M24 3L28 9L26 44H22L20 9Z'),
    'Confront': '<g transform="rotate(48 24 24)">' + sword + '</g><g transform="rotate(-48 24 24)">' + sword + '</g>',
    'Consult the Past': eye + gem(24, 24, 6, 10) + pair('M22 4L8 14L21 10Z', .65),
    'Defy': shield + path('M24 13L30 19L26 22V31L24 35L22 31V22L18 19Z'),
    'Discipline': calm + gem(24, 14, 6, 9) + gem(24, 41, 7, 5, .65),
    'Falling Comet': path('M39 3L19 23L12 19L10 29L2 35L13 37L19 45L23 35L33 31L26 28L45 8L33 15Z'),
    'Facebreaker': pair('M3 5L20 16L15 19L22 26L14 25L21 43L4 28L10 28L1 15L11 18Z'),
    'Fading Memories': eye + gem(24, 24, 5, 7, .5) + pair('M19 33L22 36L19 46L16 39Z', .75),
    'Flurry of Blades': wheel('M24 21L22 11L34 3L28 12L29 20Z', 5) + gem(24, 24, 4, 4, .7),
    'Grand Strategem': crown,
    'Hextech Ray': dart + gem(36, 12, 10, 10, .72),
    'Progress Day': sun,
    'Rune Prison': rune + gem(24, 24, 6, 11),
    'Salvage': wheel('M18 4H30L26 15H22Z', 6, .72) + gem(24, 24, 10, 9),
    'Smoke Screen': path('M5 38Q-2 23 14 21Q9 9 25 8Q36 8 35 20Q49 22 43 35Q34 43 26 34Q18 22 13 33Q17 30 20 38Z'),
    'Sprite Call': spark + gem(38, 10, 4, 6, .66) + gem(10, 37, 4, 6, .66),
    'Stupefy': wheel('M24 2L29 17L19 17Z', 6) + gem(24, 24, 5, 5),
    'Thermo Beam': dart + path('M10 16L23 3L17 15ZM29 39L45 19L37 34Z', .7),
    'Time Warp': path('M9 3H39V7H9ZM9 41H39V45H9ZM12 10H36L26 24L36 38H12L22 24ZM16 12L24 20L32 12Z'),
    'Unchecked Power': path('M31 2L8 27H22L16 46L40 18H25Z') + pair('M9 8L12 13L4 12Z', .75),
    'Unyielding Spirit': shield + gem(24, 23, 7, 11),
    'Vayne': flight + path('M24 2L31 16L27 14V35L32 29V36L24 45L16 36V29L21 35V14L17 16Z'),
    'Vengeance': sword + pair('M18 10L7 6L11 16L19 21Z', .72),
    'Void Seeker': dart + pair('M22 4L6 12L3 27L12 15Z', .7),
    'Volibear': pair('M4 4Q16 2 14 14L7 17Q0 11 4 4ZM22 7L8 21L13 36L17 30L22 32L20 24L13 21L21 20Z') +
      path('M17 35L24 33L31 35L24 43Z'),
    'Wind Wall': path('M2 14H28Q34 14 32 9Q30 6 26 11Q27 1 36 5Q44 14 33 19H8ZM6 23H39Q45 23 44 16Q49 27 38 28H13ZM9 32H28Q40 34 34 42Q26 48 23 39Q29 44 30 39Q30 37 24 37H14Z'),
  };
  for (const domain of ['Body', 'Calm', 'Chaos', 'Fury', 'Mind', 'Order']) {
    insignia[domain + ' Rune'] = {Body:body, Calm:calm, Chaos:chaos, Fury:flame, Mind:mind, Order:order}[domain];
  }
  return function crest(name) {
    const key = String(name).replaceAll('’', "'").split(',')[0];
    const known = n => Object.hasOwn(insignia, n);
    const icon = known(name) ? insignia[name] : known(key) ? insignia[key] : spark;
    return '<svg aria-hidden="true" focusable="false" width="100%" height="100%" viewBox="0 0 48 48" fill="currentColor" fill-rule="evenodd">' + icon + '</svg>';
  };
})();
