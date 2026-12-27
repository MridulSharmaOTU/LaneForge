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
  const insignia = {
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
    'Flurry of Blades': wheel('M24 21L22 11L34 3L28 12L29 20Z', 5) + gem(24, 24, 4, 4, .7),
    'Grand Strategem': crown,
    'Hextech Ray': dart + gem(36, 12, 10, 10, .72),
    'Progress Day': sun,
    'Rune Prison': rune + gem(24, 24, 6, 11),
    'Smoke Screen': path('M5 38Q-2 23 14 21Q9 9 25 8Q36 8 35 20Q49 22 43 35Q34 43 26 34Q18 22 13 33Q17 30 20 38Z'),
    'Sprite Call': spark + gem(38, 10, 4, 6, .66) + gem(10, 37, 4, 6, .66),
    'Stupefy': wheel('M24 2L29 17L19 17Z', 6) + gem(24, 24, 5, 5),
    'Thermo Beam': dart + path('M10 16L23 3L17 15ZM29 39L45 19L37 34Z', .7),
    'Vengeance': sword + pair('M18 10L7 6L11 16L19 21Z', .72),
    'Void Seeker': dart + pair('M22 4L6 12L3 27L12 15Z', .7),
    'Wind Wall': path('M2 14H28Q34 14 32 9Q30 6 26 11Q27 1 36 5Q44 14 33 19H8ZM6 23H39Q45 23 44 16Q49 27 38 28H13ZM9 32H28Q40 34 34 42Q26 48 23 39Q29 44 30 39Q30 37 24 37H14Z'),
  };
  for (const domain of ['Body', 'Calm', 'Fury', 'Mind', 'Order']) {
    insignia[domain + ' Rune'] = {Body:body, Calm:calm, Fury:flame, Mind:mind, Order:order}[domain];
  }
  return function crest(name) {
    const key = String(name).replaceAll('’', "'").split(',')[0];
    const known = n => Object.hasOwn(insignia, n);
    const icon = known(name) ? insignia[name] : known(key) ? insignia[key] : spark;
    return '<svg aria-hidden="true" focusable="false" width="100%" height="100%" viewBox="0 0 48 48" fill="currentColor" fill-rule="evenodd">' + icon + '</svg>';
  };
})();
