/* faxto.music: the nave and the office.
   Reads catalog/catalog.json (what exists, from the stores) and catalog/words.json
   (your words) and builds the page. Nothing about a release is written here by hand,
   so a new release shows up by itself. */
(() => {
  'use strict';

  const doc = document.documentElement;
  const ROOT = doc.dataset.root || './';
  const $ = (id) => document.getElementById(id);

  // Build an element. Text always goes in as text, never as markup.
  function el(tag, props, ...kids) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props || {})) {
      if (value == null || value === false) continue;
      if (key === 'class') node.className = value;
      else if (key === 'text') node.textContent = value;
      else if (key === 'vars') for (const [name, v] of Object.entries(value)) node.style.setProperty(name, v);
      else if (key === 'on') for (const [name, fn] of Object.entries(value)) node.addEventListener(name, fn);
      else node.setAttribute(key, value === true ? '' : value);
    }
    for (const kid of kids.flat()) if (kid != null && kid !== false) node.append(kid);
    return node;
  }

  /* ---------- small formatters ---------- */

  const NUMERALS = [[1000, 'M'], [900, 'CM'], [500, 'D'], [400, 'CD'], [100, 'C'], [90, 'XC'], [50, 'L'], [40, 'XL'], [10, 'X'], [9, 'IX'], [5, 'V'], [4, 'IV'], [1, 'I']];
  function roman(n) {
    let left = Math.max(0, Math.floor(n || 0)), out = '';
    for (const [value, sign] of NUMERALS) while (left >= value) { out += sign; left -= value; }
    return out || '0';
  }
  const p2 = (n) => String(n).padStart(2, '0');
  function length(ms) {
    const s = Math.round((ms || 0) / 1000);
    return Math.floor(s / 60) + ':' + p2(s % 60);
  }
  const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
  const DAYS = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'];
  function ymd(iso) {
    const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(iso || '');
    return m ? { y: +m[1], m: +m[2], d: +m[3] } : null;
  }
  function dayMonth(iso) {
    const p = ymd(iso);
    return p ? p2(p.d) + ' ' + MONTHS[p.m - 1] : '';
  }
  function fullDate(iso) {
    const p = ymd(iso);
    return p ? dayMonth(iso) + ' ' + p.y : '';
  }
  function ago(iso) {
    const p = ymd(iso);
    if (!p) return '';
    const now = new Date();
    const days = Math.round((new Date(now.getFullYear(), now.getMonth(), now.getDate()) - new Date(p.y, p.m - 1, p.d)) / 864e5);
    if (days <= 0) return 'today';
    if (days === 1) return 'yesterday';
    if (days < 60) return days + ' days ago';
    const months = Math.round(days / 30.44);
    if (months < 24) return months + ' months ago';
    return Math.round(days / 365.25) + ' years ago';
  }

  /* ---------- state ---------- */

  const PLATFORMS = [['apple', 'Apple Music'], ['spotify', 'Spotify'], ['youtube_music', 'YouTube']];
  const HOURS = { lauds: 'dawn', sext: 'day', vespers: 'dusk', compline: 'night' };
  const CYCLE = ['', 'lauds', 'sext', 'vespers', 'compline'];
  const NEUTRAL = { ink: '#e9e4d8', glow: 'rgba(233, 228, 216, .4)' };

  // play: what is loaded in the player, or null. { slug, track, plat }
  const S = { list: [], words: {}, sel: '', track: -1, plat: 'spotify', hour: '', play: null };
  let bays = [], cards = [], rows = [];
  const inks = {};

  function remember(key, value) {
    try {
      if (value === undefined) return localStorage.getItem(key);
      localStorage.setItem(key, value);
    } catch (e) { /* private mode, or storage off: carry on without it */ }
    return null;
  }

  const bySlug = (slug) => S.list.find((r) => r.slug === slug);
  const selected = () => bySlug(S.sel);
  const indexOfSel = () => S.list.findIndex((r) => r.slug === S.sel);
  const wordsOf = (r) => S.words[r.slug] || {};
  const hasLights = (r) => r.tracks.length > 1;
  const trackTitle = (r, t) => (wordsOf(r).track_titles || {})[String(t.number)] || t.title;
  const lyricsOf = (r, t) => (wordsOf(r).lyrics || {})[String(t.number)] || '';
  function hasWords(r) {
    const w = wordsOf(r);
    return !!(w.line || (w.story && w.story.length) || Object.keys(w.lyrics || {}).length);
  }
  const label = (r) => r.title + ', ' + r.kind + ', ' + fullDate(r.date);
  const pathOf = (r) => r.slug + (S.track >= 0 ? '/' + p2(S.track + 1) : '');
  function coverVar(r) {
    if (!r.cover) return 'repeating-linear-gradient(135deg, #1b1a20 0 10px, #26252d 10px 20px)';
    return 'url("' + encodeURI(ROOT + r.cover) + '")';
  }
  function platformsOf(r) {
    return PLATFORMS.filter(([key]) => r.links && r.links[key]);
  }
  function platformFor(r) {
    const have = platformsOf(r);
    return have.find(([key]) => key === S.plat) || have[0] || null;
  }

  /* ---------- the glass ---------- */

  function lights(r, shape) {
    return el('span', { class: 'lights ' + shape, role: 'group', 'aria-label': 'Movements', 'data-slug': r.slug },
      r.tracks.map((t, n) => el('button', {
        type: 'button', class: 'light', 'data-n': n, 'aria-pressed': 'false',
        'aria-label': 'Movement ' + (n + 1) + ': ' + trackTitle(r, t),
        on: { click: () => pickTrack(n) },
      }, el('span', { class: 'chip', text: p2(n + 1) }))));
  }

  function glass(r, shape, extra, opts) {
    const o = opts || {};
    return el('span', { class: 'rim ' + shape + (extra ? ' ' + extra : '') },
      el('span', { class: 'pane ' + shape + (o.shade ? ' shade' : '') },
        el('span', { class: 'img bevel' }),
        el('span', { class: 'lip ' + shape }),
        el('span', { class: 'img core ' + shape }),
        o.lights ? lights(r, shape) : null,
        el('span', { class: 'sheen' }),
        r.cover ? null : el('span', { class: 'nocover', text: r.title })));
  }

  /* ---------- 0: nave ---------- */

  function buildBays() {
    bays = S.list.map((r) => {
      const btn = el('button', { type: 'button', class: 'bay', 'aria-label': label(r), title: r.title, on: { click: () => select(r.slug) } },
        el('span', { class: 'hd' },
          el('span', { class: 'num', text: roman(r.number) }),
          el('span', { class: 'date', text: dayMonth(r.date) })),
        el('span', { class: 'body' },
          glass(r, 'arch', 'slit', { shade: true }),
          el('span', { class: 'cap', text: r.title }),
          el('span', { class: 'pool', 'aria-hidden': 'true' })));
      const wrap = el('div', { class: 'bay-off', vars: { '--cv': coverVar(r) } }, btn);
      return { r, wrap, btn, on: false, inner: null };
    });
    $('bays').replaceChildren(...bays.map((b) => b.wrap));
  }

  function panel(r) {
    const w = wordsOf(r);
    const have = platformsOf(r);
    return el('div', { class: 'inner' },
      el('p', { class: 'strip' },
        el('span', { class: 'num', text: roman(r.number) }),
        el('span', { text: [r.kind, fullDate(r.date), length(r.duration_ms)].filter(Boolean).join(' · ') })),
      el('div', { class: 'open rise' },
        el('div', { class: 'gwcol' + (hasLights(r) ? ' album' : '') },
          el('span', { class: 'halo' }, glass(r, 'great', 'gw', { lights: hasLights(r) })),
          el('span', { class: 'pool', 'aria-hidden': 'true' })),
        el('div', { class: 'info' },
          el('h1', { text: r.title }),
          w.line ? el('p', { text: w.line }) : null,
          hasWords(r) ? null : el('p', { class: 'note new', text: 'arrived by itself · words pending' }),
          hasLights(r) ? el('p', { class: 'note', text: roman(r.tracks.length) + ' lights. Pick a movement in the window.' }) : null,
          have.length ? el('div', { class: 'plats', role: 'group', 'aria-label': 'Listen on' },
            el('span', { class: 'lbl', 'aria-hidden': 'true', text: 'listen on' }),
            have.map(([key, name]) => el('button', {
              type: 'button', class: 'plat', 'data-k': key, 'aria-pressed': 'false', text: name,
              on: { click: () => setPlatform(key) },
            }))) : null,
          have.length ? el('button', { type: 'button', class: 'player', id: 'player', on: { click: play } },
            el('span', { class: 'go', 'aria-hidden': 'true' }, el('span', { class: 'tri' })),
            el('span', { class: 'what' },
              el('span', { id: 'player-what' }),
              el('span', { class: 'sub', id: 'player-sub' }))) : null,
          el('p', { class: 'more' },
            have.length ? el('a', { id: 'direct', target: '_blank', rel: 'noopener' }) : null,
            r.links && r.links.smart ? el('a', { href: r.links.smart, target: '_blank', rel: 'noopener', text: 'every platform ↗' }) : null))));
  }

  function paintBays() {
    const row = $('bays');
    for (const b of bays) {
      const on = b.r.slug === S.sel;
      if (on === b.on) continue;
      b.on = on;
      b.wrap.className = on ? 'bay-on' : 'bay-off';
      b.btn.hidden = on;
      if (b.inner) { b.inner.remove(); b.inner = null; }
      if (on) { b.inner = panel(b.r); b.wrap.append(b.inner); }
    }
    // When the row is wider than the screen, keep the open bay in view.
    const open = bays.find((b) => b.on);
    if (open && row.scrollWidth > row.clientWidth) {
      const left = open.wrap.offsetLeft - row.offsetLeft, right = left + open.wrap.offsetWidth;
      if (left < row.scrollLeft) row.scrollLeft = left;
      else if (right > row.scrollLeft + row.clientWidth) row.scrollLeft = right - row.clientWidth;
    }
  }

  // Closed bays narrow a little before the row starts to scroll.
  function fitBays() {
    const row = $('bays'), n = S.list.length;
    if (n < 2) return;
    const each = Math.floor((row.clientWidth - 560) / (n - 1));
    row.style.setProperty('--bayw', Math.max(60, Math.min(92, each)) + 'px');
    row.classList.toggle('tight', each < 88);
  }

  /* ---------- the phone deck ---------- */

  function buildDeck() {
    cards = S.list.map((r) => {
      const pick = el('button', { type: 'button', class: 'pick', 'aria-label': label(r), on: { click: () => select(r.slug) } });
      const node = el('div', { class: 'card px', vars: { '--cv': coverVar(r) } }, glass(r, 'great', '', { lights: hasLights(r) }), pick);
      return { r, node, pick };
    });
    $('deck').replaceChildren(...cards.map((c) => c.node));
  }

  function paintDeck() {
    const idx = indexOfSel();
    cards.forEach((c, n) => {
      const d = n - idx, near = Math.abs(d) <= 2;
      c.node.className = 'card ' + (d === 0 ? 'p0' : d === 1 ? 'p1' : d === 2 ? 'p2' : d === -1 ? 'm1' : d === -2 ? 'm2' : d > 0 ? 'px' : 'mx');
      c.node.setAttribute('aria-hidden', String(!near));
      c.pick.tabIndex = near ? 0 : -1;
    });
    $('count').textContent = roman(S.list[idx].number) + ' / ' + roman(S.list.length);
    $('newer').setAttribute('aria-disabled', String(idx === 0));
    $('older').setAttribute('aria-disabled', String(idx === S.list.length - 1));
  }

  function flip(by) {
    const to = S.list[indexOfSel() + by];
    if (to) select(to.slug);
  }

  /* ---------- 1: ordo ---------- */

  function buildRows() {
    rows = S.list.map((r) => ({
      r,
      node: el('button', { type: 'button', class: 'row', 'aria-pressed': 'false', on: { click: () => select(r.slug) } },
        el('span', { class: 'n', text: roman(r.number) }),
        el('span', { class: 'd', text: dayMonth(r.date) }),
        el('span', { class: 't', text: r.title }),
        el('span', { class: 'k', text: r.kind }),
        el('span', { class: 'l', text: length(r.duration_ms) })),
    }));
    $('rows').replaceChildren(...rows.map((x) => x.node));
    $('tally').textContent = roman(S.list.length) + ' transmissions. Newest: ' + ago(S.list[0].date) + '.';
  }

  function paintRows() {
    for (const x of rows) x.node.setAttribute('aria-pressed', String(x.r.slug === S.sel));
  }

  /* ---------- 2: verba ---------- */

  function renderWords() {
    const r = selected(), w = wordsOf(r);
    const has = [Object.keys(w.lyrics || {}).length ? 'lyrics' : '', w.story && w.story.length ? 'story' : ''].filter(Boolean);
    $('words-title').textContent = r.title + (has.length ? ' · ' + has.join(' and ') : '');
    const kids = [];
    if (!hasWords(r)) {
      kids.push(el('p', { class: 'mute', text: 'This one arrived by itself. Its words are still to come.' }));
    } else {
      r.tracks.forEach((t, n) => {
        const text = lyricsOf(r, t);
        const head = () => [
          el('span', { class: 'n', text: p2(t.number) }),
          el('span', { class: 'name', text: trackTitle(r, t) }),
          el('span', { class: 'len', text: length(t.duration_ms) }),
        ];
        kids.push(text
          ? el('details', { 'data-n': n },
            el('summary', {}, el('span', { class: 'part' }, head(), el('span', { class: 'tog', text: 'lyrics' }))),
            el('p', { class: 'lyr', text }))
          : el('div', { class: 'trk', 'data-n': n }, el('span', { class: 'part' }, head(), el('span', {}))));
      });
      if (w.story && w.story.length) {
        kids.push(el('details', { class: 'story' },
          el('summary', {}, el('span', { text: 'story' }), el('span', { class: 'tog', text: 'read' })),
          el('div', { class: 'text' }, w.story.map((para) => el('p', { text: para })))));
      }
    }
    $('words').replaceChildren(...kids);
  }

  /* ---------- players ---------- */

  // Each store's own player. Nothing from a store loads until the visitor presses play.
  // "exact" says whether the player opens the picked movement or only the whole release.

  const possessive = (name) => name + (name.endsWith('s') ? '’' : '’s');

  function directLink(r, t, key) {
    const href = r.links[key];
    if (t && key === 'apple' && t.apple_id) return href + (href.includes('?') ? '&' : '?') + 'i=' + encodeURIComponent(t.apple_id);
    return href;
  }

  function appleEmbed(r, t) {
    let url;
    try { url = new URL(r.links.apple); } catch (e) { return null; }
    if (url.protocol !== 'https:' || url.hostname !== 'music.apple.com') return null;
    url.hostname = 'embed.music.apple.com';
    const one = t || (r.tracks.length === 1 ? r.tracks[0] : null);
    const song = one && /^\d+$/.test(String(one.apple_id || '')) ? String(one.apple_id) : '';
    if (song) url.searchParams.set('i', song);
    url.searchParams.set('theme', 'dark');
    return {
      src: url.href, height: song ? 175 : 450, exact: !t || !!song,
      allow: 'autoplay *; encrypted-media *; fullscreen *; clipboard-write',
      sandbox: 'allow-forms allow-popups allow-same-origin allow-scripts allow-storage-access-by-user-activation allow-top-navigation-by-user-activation',
    };
  }

  function spotifyEmbed(r, t) {
    const m = /^https:\/\/open\.spotify\.com\/(album|track)\/([A-Za-z0-9]{22})(?:[/?#]|$)/.exec(r.links.spotify || '');
    if (!m) return null;
    const song = t && /^[A-Za-z0-9]{22}$/.test(t.spotify_id || '') ? t.spotify_id : '';
    const kind = song ? 'track' : m[1];
    return {
      src: 'https://open.spotify.com/embed/' + kind + '/' + (song || m[2]) + '?theme=0',
      height: kind === 'album' && r.tracks.length > 1 ? 352 : 152, exact: !t || !!song,
      allow: 'autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture',
    };
  }

  function youtubeEmbed(r, t) {
    let url;
    try { url = new URL(r.links.youtube_music); } catch (e) { return null; }
    if (url.protocol !== 'https:' || !/(^|\.)youtube\.com$/.test(url.hostname)) return null;
    const safe = (id) => (/^[A-Za-z0-9_-]{6,}$/.test(id || '') ? id : '');
    const list = safe(url.searchParams.get('list')), video = safe(url.searchParams.get('v'));
    if (!list && !video) return null;
    const base = 'https://www.youtube-nocookie.com/embed/';
    return {
      src: (list ? base + 'videoseries?list=' + list + '&' : base + video + '?') + 'autoplay=1&playsinline=1',
      video: true, exact: !t,
      allow: 'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share',
      fullscreen: true,
    };
  }

  const EMBEDS = { apple: appleEmbed, spotify: spotifyEmbed, youtube_music: youtubeEmbed };

  function embedFor(r, t, key) {
    return r.links && r.links[key] && EMBEDS[key] ? EMBEDS[key](r, t) : null;
  }

  function paintStage(reveal) {
    const stage = $('stage'), frame = $('stage-frame');
    const r = S.play && bySlug(S.play.slug);
    const found = r && PLATFORMS.find(([key]) => key === S.play.plat);
    const t = r && S.play.track >= 0 ? r.tracks[S.play.track] : null;
    const player = found ? embedFor(r, t, found[0]) : null;
    if (!player) {
      S.play = null;
      stage.hidden = true;
      frame.replaceChildren();
      return;
    }
    const name = found[1];
    // Name what the player really holds: the movement only when the store can open it by itself.
    const what = r.title + (t && player.exact ? ' · ' + p2(t.number) + ' ' + trackTitle(r, t) : '');
    // The same address means the same player: leave it alone so the music keeps going.
    const now = frame.firstElementChild;
    if (!now || now.getAttribute('src') !== player.src) {
      const node = el('iframe', {
        src: player.src, allow: player.allow, sandbox: player.sandbox, allowfullscreen: player.fullscreen,
        referrerpolicy: 'strict-origin-when-cross-origin',
      });
      if (player.height) node.style.height = player.height + 'px';
      frame.className = player.video ? 'video' : '';
      frame.replaceChildren(node);
    }
    frame.firstElementChild.title = what + ', ' + possessive(name) + ' player';
    $('stage-what').textContent = what;
    $('stage-on').textContent = 'on ' + name;
    const direct = $('stage-direct');
    direct.href = directLink(r, t, found[0]);
    direct.textContent = 'open in ' + name + ' ↗';
    stage.hidden = false;
    if (reveal) stage.scrollIntoView({ block: 'nearest' });
  }

  function play() {
    const r = selected(), chosen = platformFor(r);
    if (!chosen) return;
    S.play = { slug: r.slug, track: S.track, plat: chosen[0] };
    paintStage(true);
    paintListen();
  }

  function stop() {
    S.play = null;
    paintStage();
    paintListen();
  }

  // Once a player is open, picking another movement of the same release moves the player to it.
  function followPlay() {
    if (!S.play || S.play.slug !== S.sel || S.track < 0 || S.play.track === S.track) return;
    S.play.track = S.track;
    paintStage();
    paintListen();
  }

  /* ---------- selection ---------- */

  function paintListen() {
    const r = selected();
    const chosen = platformFor(r);
    document.querySelectorAll('.plat').forEach((b) => b.setAttribute('aria-pressed', String(!!chosen && b.dataset.k === chosen[0])));
    const box = $('player');
    if (!box || !chosen) return;
    const [key, name] = chosen;
    const t = S.track >= 0 ? r.tracks[S.track] : null;
    const player = embedFor(r, t, key);
    const loaded = !!S.play && S.play.slug === r.slug && S.play.track === S.track && S.play.plat === key;
    box.disabled = !player;
    box.setAttribute('aria-pressed', String(loaded));
    $('player-what').textContent = t ? p2(t.number) + ' ' + trackTitle(r, t) : r.title;
    $('player-sub').textContent = !player ? 'No player for this one on ' + name
      : loaded ? (player.exact ? 'Loaded below ↓' : 'The whole release is loaded below ↓')
        : player.exact ? 'Plays here, in ' + possessive(name) + ' player'
          : possessive(name) + ' player opens the whole release';
    const direct = $('direct');
    direct.href = directLink(r, t, key);
    direct.textContent = 'open in ' + name + ' ↗';
  }

  function paintTrack() {
    document.querySelectorAll('.lights').forEach((group) => {
      const on = group.dataset.slug === S.sel ? S.track : -1;
      group.classList.toggle('picked', on >= 0);
      group.querySelectorAll('.light').forEach((b) => b.setAttribute('aria-pressed', String(+b.dataset.n === on)));
    });
    // The picked movement's lyrics open, and the pane scrolls to them.
    const box = $('words');
    box.querySelectorAll('[data-n]').forEach((node) => {
      const on = +node.dataset.n === S.track;
      node.querySelector('.part').classList.toggle('on', on);
      if (S.track < 0) return;
      if (node.tagName === 'DETAILS') node.open = on;
      if (on && box.scrollHeight > box.clientHeight) box.scrollTop = node.offsetTop - box.offsetTop;
    });
    paintListen();
  }

  function paintInk() {
    const c = inks[S.sel] || NEUTRAL;
    document.body.style.setProperty('--ink', c.ink);
    document.body.style.setProperty('--glow', c.glow);
  }

  function writeHash() {
    const hash = '#/' + pathOf(selected());
    if (location.hash !== hash) history.replaceState(null, '', hash);
  }

  function select(slug, track, quiet) {
    const r = bySlug(slug);
    if (!r) return false;
    const changed = slug !== S.sel;
    S.sel = slug;
    S.track = hasLights(r) && track >= 0 && track < r.tracks.length ? track : -1;
    if (changed) { paintBays(); renderWords(); }
    paintDeck();
    paintRows();
    paintInk();
    paintTrack();
    followPlay();
    document.title = r.title + ' · FaXto';
    if (!quiet) writeHash();
    return true;
  }

  function pickTrack(n) {
    S.track = S.track === n ? -1 : n;
    paintTrack();
    followPlay();
    writeHash();
  }

  function setPlatform(key) {
    S.plat = key;
    remember('faxto.platform', key);
    // An open player moves to the chosen store, if that store has what is playing.
    if (S.play && S.play.plat !== key) {
      const r = bySlug(S.play.slug);
      if (r && embedFor(r, S.play.track >= 0 ? r.tracks[S.play.track] : null, key)) {
        S.play.plat = key;
        paintStage();
      }
    }
    paintListen();
  }

  function readHash() {
    const m = /^#\/([^/]+)(?:\/(\d+))?$/.exec(location.hash);
    if (!m) return false;
    let slug = m[1];
    try { slug = decodeURIComponent(slug); } catch (e) { return false; }
    return select(slug, m[2] ? +m[2] - 1 : -1, true);
  }

  /* ---------- the hour ---------- */

  function clock() {
    const now = new Date(), h = now.getHours();
    return {
      now, h,
      name: h < 5 ? 'matins' : h < 8 ? 'lauds' : h < 11 ? 'terce' : h < 14 ? 'sext' : h < 17 ? 'nones' : h < 20 ? 'vespers' : 'compline',
      light: h < 5 || h >= 20 ? 'night' : h < 8 ? 'dawn' : h < 17 ? 'day' : 'dusk',
    };
  }

  function paintLight() {
    const c = clock();
    const name = S.hour || c.name;
    doc.dataset.light = S.hour ? HOURS[S.hour] : c.light;
    $('hour').textContent = name + ' ' + (S.hour ? '(held)' : p2(c.h) + ':' + p2(c.now.getMinutes()));
    $('today').textContent = DAYS[c.now.getDay()] + ' ' + c.now.getDate() + ' ' + MONTHS[c.now.getMonth()] + ' ' + c.now.getFullYear();
    if (S.list.length) $('nave-note').textContent = roman(S.list.length) + ' windows · light of ' + name;
  }

  function setHour(name) {
    S.hour = name;
    paintLight();
  }

  /* ---------- a colour for each release, taken from its cover ---------- */

  function inkFrom(img) {
    const n = 32, canvas = document.createElement('canvas');
    canvas.width = canvas.height = n;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(img, 0, 0, n, n);
    const d = ctx.getImageData(0, 0, n, n).data, px = d.length / 4;
    const BINS = 18, weight = new Float64Array(BINS), xs = new Float64Array(BINS), ys = new Float64Array(BINS), chromas = new Float64Array(BINS);
    let colour = 0, R = 0, G = 0, B = 0;
    const hueOf = (r, g, b, max, spread) => ((max === r ? (g - b) / spread : max === g ? (b - r) / spread + 2 : (r - g) / spread + 4) * 60 + 360) % 360;
    for (let i = 0; i < d.length; i += 4) {
      const r = d[i] / 255, g = d[i + 1] / 255, b = d[i + 2] / 255;
      const max = Math.max(r, g, b), spread = max - Math.min(r, g, b), light = max - spread / 2;
      R += r; G += g; B += b;
      if (spread < 0.04) continue;
      // Colourful mid-tones count most; near-black and near-white count least.
      const k = spread * (0.35 + 0.65 * Math.max(0, 1 - Math.abs(light - 0.5) * 1.6));
      const hue = hueOf(r, g, b, max, spread), bin = Math.floor(hue / (360 / BINS)) % BINS, angle = hue * Math.PI / 180;
      weight[bin] += k; xs[bin] += Math.cos(angle) * k; ys[bin] += Math.sin(angle) * k; chromas[bin] += spread * k;
      colour += k;
    }
    let hue, sat;
    if (colour / px < 0.004) {
      // A black and white cover. Keep whatever faint tint the whole picture has.
      R /= px; G /= px; B /= px;
      const max = Math.max(R, G, B), spread = max - Math.min(R, G, B);
      if (spread < 0.008) return { ink: '#ebebeb', glow: 'rgba(235, 235, 235, .38)' };
      hue = hueOf(R, G, B, max, spread);
      sat = 0.08;
    } else {
      const around = (arr, i) => arr[i] + 0.5 * (arr[(i + 1) % BINS] + arr[(i + BINS - 1) % BINS]);
      let best = 0;
      for (let i = 1; i < BINS; i++) if (around(weight, i) > around(weight, best)) best = i;
      hue = (Math.atan2(around(ys, best), around(xs, best)) * 180 / Math.PI + 360) % 360;
      sat = Math.min(1, 0.08 + 1.5 * around(chromas, best) / around(weight, best));
    }
    // Vivid covers get a deeper colour, muted covers a paler one. Dark text stays readable on all of them.
    const light = 0.76 - 0.14 * Math.min(1, Math.max(0, (sat - 0.3) / 0.7));
    const h = Math.round(hue), s = Math.round(sat * 100);
    return {
      ink: 'hsl(' + h + ', ' + s + '%, ' + Math.round(light * 100) + '%)',
      glow: 'hsla(' + h + ', ' + Math.min(100, s + 12) + '%, 56%, .5)',
    };
  }

  function loadInk(r) {
    if (!r.cover) return;
    const key = 'faxto.ink.v1:' + r.slug + ':' + (r.cover_source || r.cover);
    try {
      const kept = JSON.parse(remember(key) || 'null');
      if (kept && kept.ink && kept.glow) { inks[r.slug] = kept; return; }
    } catch (e) { /* fall through and work it out again */ }
    const img = new Image();
    img.onload = () => {
      try {
        inks[r.slug] = inkFrom(img);
        remember(key, JSON.stringify(inks[r.slug]));
        if (S.sel === r.slug) paintInk();
      } catch (e) { /* the neutral colour stays */ }
    };
    img.src = ROOT + r.cover;
  }

  /* ---------- start ---------- */

  async function getJSON(path) {
    const res = await fetch(ROOT + path, { cache: 'no-cache' });
    if (!res.ok) throw new Error(path + ': ' + res.status);
    return res.json();
  }

  function wire() {
    $('newer').addEventListener('click', () => flip(-1));
    $('older').addEventListener('click', () => flip(1));
    $('hour').addEventListener('click', () => setHour(CYCLE[(CYCLE.indexOf(S.hour) + 1) % CYCLE.length]));
    $('stage-close').addEventListener('click', stop);
    $('about-key').addEventListener('click', (e) => {
      const about = $('about');
      about.hidden = !about.hidden;
      e.currentTarget.setAttribute('aria-expanded', String(!about.hidden));
    });

    // Swipe the deck.
    let sx = null, sy = 0;
    const deck = $('deck');
    deck.addEventListener('touchstart', (e) => {
      const t = e.touches[0];
      sx = t ? t.clientX : null;
      sy = t ? t.clientY : 0;
    }, { passive: true });
    deck.addEventListener('touchend', (e) => {
      const t = e.changedTouches[0];
      if (!t || sx == null) return;
      const dx = t.clientX - sx, dy = t.clientY - sy;
      sx = null;
      if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy) * 1.5) flip(dx < 0 ? 1 : -1);
    }, { passive: true });

    // Left and right walk the nave.
    document.addEventListener('keydown', (e) => {
      if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
      if (/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
      if (e.key === 'ArrowLeft') flip(-1);
      else if (e.key === 'ArrowRight') flip(1);
    });

    window.addEventListener('hashchange', readHash);
    window.addEventListener('resize', fitBays);
  }

  async function start() {
    wire();
    paintLight();
    setInterval(paintLight, 20000);
    const kept = remember('faxto.platform');
    if (PLATFORMS.some(([key]) => key === kept)) S.plat = kept;

    try {
      const [catalog, words] = await Promise.all([
        getJSON('catalog/catalog.json'),
        getJSON('catalog/words.json').catch(() => ({ releases: {} })),
      ]);
      S.list = (catalog.releases || [])
        .filter((r) => r && r.slug && r.title && Array.isArray(r.tracks) && r.tracks.length)
        .sort((a, b) => String(b.date || '').localeCompare(String(a.date || '')) || (b.number || 0) - (a.number || 0));
      S.words = (words && words.releases) || {};
      if (!S.list.length) throw new Error('empty catalog');
    } catch (e) {
      $('nave-note').textContent = 'no signal';
      $('wait').replaceChildren('The catalog did not load. ', el('a', { href: ROOT + 'links.html', text: 'Listen here instead.' }));
      return;
    }

    for (const r of S.list) loadInk(r);
    buildBays();
    buildDeck();
    buildRows();
    fitBays();
    paintLight();
    if (!readHash()) select(S.list[0].slug, -1, true);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
