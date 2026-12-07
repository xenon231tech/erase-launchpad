/* Erase Launchpad — bonding-curve token launcher frontend.
 * Reads live chain state via the Gno RPC abci_query vm/qeval endpoint
 * (no wallet needed). Writes go through the Adena wallet extension.
 * TESTNET ONLY (Onyx, chain-id onyx-1). Play money: testnet GNOT only.
 *
 * Measured gas budgets (local gnodev e2e, 8 Dec 2026, v2 realm):
 *   CreateToken ~5.0–6.0M gas · Buy ~4.3M · Sell ~4.8M · Claim ~2.8M
 * All calls use 15,000,000 wanted / 15,000 fee — about 3x headroom.
 * Chain minimum fee is 1 ugnot per 1000 gas, so fee >= wanted/1000.
 */

const DEPLOYER = 'g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r';
const LAUNCH_PATH = 'gno.land/r/' + DEPLOYER + '/erase_launchpad_v2';

const CHAIN_ID = 'onyx-1';
const DEFAULT_RPC = 'https://rpc.latest.testnets.gno.land:443';
const GAS = { wanted: 15000000, fee: 15000 };
const CREATE_FEE_UGNOT = 10000; // 0.01 GNOT

const params = new URLSearchParams(location.search);
const RPC = params.get('rpc') || DEFAULT_RPC;

let account = null; // { address, coins, chainId } from Adena
let tokens = [];    // parsed GetToken/ListTokens rows
let trades = [];    // parsed RecentTrades rows, newest first
let tokensLoaded = false; // true once a chain read has confirmed the list (even when empty)
let launchStats = null; // { tokens, trades, volume, fees }
let currentDetailId = null;

const $ = (id) => document.getElementById(id);

/* ---------- formatting ---------- */
function ugnotToGnot(u) {
  return (Number(u) / 1e6).toLocaleString('en-US', { maximumFractionDigits: 6 });
}
function gnotToUgnot(g) { return Math.round(Number(g) * 1e6); }
function fmtInt(n) { return Number(n || 0).toLocaleString('en-US'); }
/* priceMicro is ugnot per whole token, scaled by 1e6. */
function fmtPrice(pm) {
  return (Number(pm) / 1e6).toFixed(4) + ' ugnot';
}
function shortAddr(a) {
  if (!a) return '—';
  return a.length > 16 ? a.slice(0, 8) + '…' + a.slice(-6) : a;
}
function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function showToast(msg, isError) {
  const el = $('toast');
  el.textContent = msg;
  el.className = 'toast' + (isError ? ' err' : '');
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add('hidden'), 5000);
}
function setStatus(msg, isError) {
  const el = $('statusLine');
  el.textContent = msg;
  el.className = 'status-line' + (isError ? ' err' : '');
}

/* Human-readable chain errors: the raw qeval dump (InvalidPkgPathError +
 * a 15-line stack trace) means nothing to a visitor. Map known causes to
 * one short line; anything else gets trimmed to its first sentence.
 * The full error is still logged to the console for debugging. */
function friendlyChainError(e) {
  const msg = (e && e.message) || String(e || 'unknown error');
  console.warn('chain read failed:', e);
  if (/InvalidPkgPathError|package not found/i.test(msg)) {
    return 'Erase Launchpad is not live on-chain yet — it is still in the testnet review queue. Launches appear automatically once it is enabled.';
  }
  if (/RPC HTTP \d+|bad RPC response|Failed to fetch|NetworkError|network|timeout/i.test(msg)) {
    return 'Could not reach the chain right now — the testnet RPC is having a moment. Retrying automatically.';
  }
  const first = msg.split(/[.\n]/)[0].trim();
  return (first.length > 140 ? first.slice(0, 137) + '…' : first) + ' — retrying.';
}

/* ---------- chain reads (qeval) ---------- */
async function qeval(expr) {
  const data = encodeURIComponent(btoa(expr));
  const res = await fetch(`${RPC}/abci_query?path=vm/qeval&data=${data}`);
  if (!res.ok) throw new Error('RPC HTTP ' + res.status);
  const json = await res.json();
  const r = json.result && json.result.response;
  if (!r) throw new Error('bad RPC response');
  if (r.ResponseBase && r.ResponseBase.Error) throw new Error('qeval error: ' + (r.ResponseBase.Log || 'unknown'));
  const raw = r.ResponseBase ? r.ResponseBase.Data : r.Data;
  return atob(raw || '');
}
/* Tolerant parsers for qeval output like:
 *   (123 int64)  ("1" string)  (g1abc… address)  (true bool) */
function intsIn(str) {
  return [...str.matchAll(/(-?\d+) int64/g)].map((m) => Number(m[1]));
}
function stringsIn(str) {
  return [...str.matchAll(/"((?:[^"\\]|\\.)*)"/g)].map((m) => m[1]);
}
/* qeval renders a returned string as ("..." string) with Go escapes.
 * Unwrap it to the raw string (needed for ListTokens/GetToken).
 * Escape order matters: protect literal backslashes first, then
 * decode \n, \" and \t. */
function unwrapQevalString(s) {
  let out = s.trim();
  if (out.startsWith('("') && out.endsWith('" string)')) {
    out = out.slice(2, -9); // drop (" prefix and " string) suffix
  }
  const BS = '\u0000';
  return out
    .replace(/\\\\/g, BS)
    .replace(/\\n/g, '\n')
    .replace(/\\"/g, '"')
    .replace(/\\t/g, '\t')
    .replace(new RegExp(BS, 'g'), '\\');
}

/* ---------- token rows ---------- */
/* GetToken/ListTokens field order (v2 — 16 fields):
 * id|name|symbol|description|creator|createdHeight|poolGnot|
 * tokenReserve|priceMicro|marketCapUgnot|trades|volumeGnot|holders|
 * creatorFees|priceHistoryCSV|imageURL */
function parseToken(line) {
  const f = line.split('|');
  if (f.length < 15) return null;
  const history = f[14] ? f[14].split(',').map(Number).filter((n) => Number.isFinite(n)) : [];
  return {
    id: f[0], name: f[1], symbol: f[2], description: f[3],
    creator: f[4], createdHeight: Number(f[5]),
    poolGnot: Number(f[6]), tokenReserve: Number(f[7]),
    priceMicro: Number(f[8]), marketCapUgnot: Number(f[9]),
    trades: Number(f[10]), volumeGnot: Number(f[11]),
    holders: Number(f[12]), creatorFees: Number(f[13]),
    history,
    imageURL: (f[15] || '').trim(),
  };
}
/* RecentTrades() — one pipe-delimited line per trade, newest first:
 * trader|tokenID|side|gnotAmount|tokenAmount|priceMicro|height
 * gnotAmount is ugnot sent for buys, gross ugnot out (before the 1%
 * fee) for sells; tokenAmount is tokens out for buys, tokens in for
 * sells. */
function parseTrade(line) {
  const f = line.split('|');
  if (f.length < 7) return null;
  return {
    trader: f[0], tokenID: f[1], side: f[2],
    gnotAmount: Number(f[3]), tokenAmount: Number(f[4]),
    priceMicro: Number(f[5]), height: Number(f[6]),
  };
}
function changePct(tok) {
  if (!tok.history || tok.history.length < 2) return null;
  const first = tok.history[0];
  if (!first) return null;
  return ((tok.history[tok.history.length - 1] - first) / first) * 100;
}
function fmtChange(pct) {
  if (pct == null) return '<span>—</span>';
  const sign = pct >= 0 ? '+' : '';
  const cls = pct >= 0 ? 'up' : 'down';
  return `<span class="${cls}">${sign}${pct.toFixed(1)}%</span>`;
}

/* ---------- per-token gradient avatars ----------
 * Deterministic gradient per token (stable hash over id:symbol) from a
 * small curated palette — neon greens with one red-orange accent, tuned
 * for the dark theme. Same token always gets the same gradient. */
const TOKEN_GRADIENTS = [
  { bg: 'linear-gradient(135deg,#29b900 0%,#0a5c00 100%)', fg: '#eaffea' },
  { bg: 'linear-gradient(135deg,#7cfc00 0%,#14532d 100%)', fg: '#04120a' },
  { bg: 'linear-gradient(135deg,#cc4011 0%,#5c1500 100%)', fg: '#ffe9e2' },
  { bg: 'linear-gradient(135deg,#22c55e 0%,#052e16 100%)', fg: '#dcfce7' },
  { bg: 'linear-gradient(135deg,#a3e635 0%,#166534 100%)', fg: '#04120a' },
  { bg: 'linear-gradient(135deg,#1a2e12 0%,#29b900 100%)', fg: '#eaffea' },
];
function tokenGradient(tok) {
  const key = String(tok.id) + ':' + tok.symbol;
  let h = 0;
  for (let i = 0; i < key.length; i++) h = (h * 31 + key.charCodeAt(i)) >>> 0;
  // Final avalanche mix: the plain hash clustered short similar keys —
  // all four live tokens landed on one palette entry. The mix spreads
  // them across the palette while staying fully deterministic.
  // NOTE: JS ^ yields a *signed* 32-bit int, so the final step must
  // >>> 0 back to unsigned — otherwise h % 6 can go negative and the
  // palette lookup returns undefined (seen live on TACO/KNJ).
  h ^= h >>> 16;
  h = Math.imul(h, 2246822519) >>> 0;
  h = (h ^ (h >>> 13)) >>> 0;
  return TOKEN_GRADIENTS[h % TOKEN_GRADIENTS.length];
}
/* ---------- token tiles (image or gradient) ----------
 * A token with an imageURL shows the image; anything else (no image,
 * or an image that fails to load) falls back to the deterministic
 * gradient letter tile. The gradient + letters sit underneath the
 * <img>, so a broken image degrades gracefully instead of showing a
 * broken-image icon. */
function tileHTML(tok) {
  const grad = tokenGradient(tok);
  const letters = esc(tok.symbol.slice(0, 4));
  const img = tok.imageURL
    ? `<img src="${esc(tok.imageURL)}" alt="" loading="lazy" onerror="this.remove()">`
    : '';
  return `<div class="symbol-tile" style="background:${grad.bg};color:${grad.fg}"><span>${letters}</span>${img}</div>`;
}
function setTile(el, tok) {
  const grad = tokenGradient(tok);
  el.style.background = grad.bg;
  el.style.color = grad.fg;
  const letters = esc(tok.symbol.slice(0, 4));
  const img = tok.imageURL
    ? `<img src="${esc(tok.imageURL)}" alt="" loading="lazy" onerror="this.remove()">`
    : '';
  el.innerHTML = `<span>${letters}</span>${img}`;
}

/* ---------- sparkline / chart ---------- */
function sparklineSVG(history, width, height, stroke) {
  if (!history || history.length === 0) return '';
  const w = width || 260, h = height || 44;
  const min = Math.min(...history), max = Math.max(...history);
  const span = (max - min) || 1;
  const pts = history.map((v, i) => {
    const x = history.length === 1 ? w / 2 : (i / (history.length - 1)) * w;
    const y = h - 4 - ((v - min) / span) * (h - 8);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');
  const color = stroke || (history[history.length - 1] >= history[0] ? '#29b900' : '#cc4011');
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">` +
    `<polyline points="${pts}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
}

/* ---------- full chain refresh ---------- */
async function refreshAll() {
  setStatus('Loading…');
  try {
    let count = 0;
    try {
      const [n] = intsIn(await qeval(`${LAUNCH_PATH}.TokenCount()`));
      count = Number.isFinite(n) ? n : 0;
    } catch (e) {
      // Never clobber the last good list on a failed read: a flaky RPC
      // used to empty the feed and print "No tokens launched yet" while
      // the hero still showed tokens — a false empty state.
      setStatus(friendlyChainError(e), true);
      renderHeroStats();
      renderGrid();
      renderActivity();
      renderTicker();
      renderTrending();
      return;
    }
    if (count > 0) {
      const raw = unwrapQevalString(await qeval(`${LAUNCH_PATH}.ListTokens()`));
      tokens = raw.split('\n').map((l) => parseToken(l.trim())).filter(Boolean);
    } else {
      tokens = [];
    }
    tokensLoaded = true;
    try {
      const [t, tr, vol, fees] = intsIn(await qeval(`${LAUNCH_PATH}.Stats()`));
      launchStats = { tokens: t || 0, trades: tr || 0, volume: vol || 0, fees: fees || 0 };
    } catch (_) { launchStats = null; }
    try {
      const rawTrades = unwrapQevalString(await qeval(`${LAUNCH_PATH}.RecentTrades()`));
      trades = rawTrades.trim()
        ? rawTrades.split('\n').map((l) => parseTrade(l.trim())).filter(Boolean)
        : [];
    } catch (_) { trades = []; }
    renderHeroStats();
    renderGrid();
    renderActivity();
    renderTicker();
    renderTrending();
    updatePlatformFees(); // deployer-only footer line; no-op for others
    setStatus(tokens.length
      ? `${tokens.length} token${tokens.length === 1 ? '' : 's'} loaded from the chain.`
      : 'No tokens launched yet — be the first to launch one below.');
    if (currentDetailId) openDetail(currentDetailId, true);
  } catch (e) {
    setStatus(friendlyChainError(e), true);
    renderGrid();
    renderActivity();
    renderTicker();
    renderTrending();
  }
}

/* ---------- hero stats ---------- */
function renderHeroStats() {
  $('statTokens').textContent = launchStats ? fmtInt(launchStats.tokens) : '—';
  $('statTrades').textContent = launchStats ? fmtInt(launchStats.trades) : '—';
  $('statVolume').textContent = launchStats ? ugnotToGnot(launchStats.volume) + ' GNOT' : '—';
  $('statFees').textContent = launchStats ? ugnotToGnot(launchStats.fees) + ' GNOT' : '—';
}

/* ---------- launches grid ---------- */
function filteredTokens() {
  const q = ($('searchInput').value || '').trim().toLowerCase();
  const sort = $('sortSelect').value;
  let list = tokens.filter((t) => !q || t.name.toLowerCase().includes(q) || t.symbol.toLowerCase().includes(q));
  if (sort === 'mcap') list = [...list].sort((a, b) => b.marketCapUgnot - a.marketCapUgnot);
  else if (sort === 'price') list = [...list].sort((a, b) => b.priceMicro - a.priceMicro);
  else if (sort === 'trades') list = [...list].sort((a, b) => b.trades - a.trades);
  return list; // 'newest' is the ListTokens order already
}

function renderGrid() {
  const grid = $('tokenGrid');
  const list = filteredTokens();
  $('gridCount').textContent = !tokensLoaded
    ? 'Couldn’t load launches.'
    : tokens.length
      ? `Showing ${list.length} of ${tokens.length} token${tokens.length === 1 ? '' : 's'}`
      : 'No tokens launched yet.';
  if (!tokensLoaded) {
    grid.innerHTML = '<p class="empty-state">Couldn’t load launches from the chain — the testnet RPC is having a moment. Your tokens are safe; <button type="button" class="link-btn" onclick="refreshAll()">tap to try again</button>.</p>';
    return;
  }
  if (!tokens.length) {
    grid.innerHTML = '<p class="empty-state">No tokens launched yet. Launch the first one — it takes one click and 0.01 GNOT.</p>';
    return;
  }
  if (!list.length) {
    grid.innerHTML = '<p class="empty-state">No launches match that search. Try a different name or symbol.</p>';
    return;
  }
  grid.innerHTML = '';
  list.forEach((tok) => {
    const card = document.createElement('article');
    card.className = 'token-card';
    card.tabIndex = 0;
    card.setAttribute('role', 'button');
    card.setAttribute('aria-label', tok.name);
    const pct = changePct(tok);
    // Pool backing as a share of market cap — a real ratio from realm
    // data, shown as a thin bar. Both fields are ugnot-denominated,
    // so the ratio is poolGnot / marketCapUgnot (NOT poolGnot in GNOT).
    const poolPct = tok.marketCapUgnot > 0 ? Math.max(0, Math.min(100, (tok.poolGnot / tok.marketCapUgnot) * 100)) : 0;
    card.innerHTML = `
      <div class="token-top">
        ${tileHTML(tok)}
        <div>
          <div class="token-name">${esc(tok.name)}</div>
          <div class="token-sym">${esc(tok.symbol)} · #${esc(tok.id)}</div>
        </div>
      </div>
      <p class="token-desc">${esc(tok.description || 'No description.')}</p>
      <div class="spark">${sparklineSVG(tok.history)}</div>
      <div class="token-metrics">
        <div><span>Price</span><strong>${fmtPrice(tok.priceMicro)}</strong> ${fmtChange(pct)}</div>
        <div><span>Market cap</span><strong class="money">${ugnotToGnot(tok.marketCapUgnot)} GNOT</strong></div>
        <div><span>Trades</span><strong>${fmtInt(tok.trades)}</strong></div>
        <div><span>Volume</span><strong>${ugnotToGnot(tok.volumeGnot)} GNOT</strong></div>
      </div>
      <div class="pool-bar">
        <div class="pool-bar-label">Pool backing <strong>${poolPct.toFixed(1)}%</strong> of market cap</div>
        <div class="pool-bar-track"><div class="pool-bar-fill" style="width:${poolPct.toFixed(1)}%"></div></div>
      </div>`;
    card.addEventListener('click', () => openDetail(tok.id));
    card.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openDetail(tok.id); } });
    grid.appendChild(card);
  });
}

/* ---------- ticker strip + trending ---------- */
/* Top tokens by volume, from the same live ListTokens data. The realm has
 * no time window, so volumes are totals since launch — labelled as such. */
function topByVolume(n) {
  return [...tokens].sort((a, b) => b.volumeGnot - a.volumeGnot).slice(0, n);
}
function renderTicker() {
  const strip = $('tickerStrip');
  if (!tokensLoaded || !tokens.length) { strip.classList.add('hidden'); strip.innerHTML = ''; return; }
  strip.classList.remove('hidden');
  strip.innerHTML = '';
  topByVolume(8).forEach((tok) => {
    const pill = document.createElement('button');
    pill.type = 'button';
    pill.className = 'ticker-pill';
    pill.innerHTML = `<span class="tp-sym">${esc(tok.symbol)}</span><span class="tp-price">${fmtPrice(tok.priceMicro)}</span>${fmtChange(changePct(tok))}`;
    pill.addEventListener('click', () => openDetail(tok.id));
    strip.appendChild(pill);
  });
}
function renderTrending() {
  const section = $('trendingSection');
  const grid = $('trendingGrid');
  if (!tokensLoaded || !tokens.length) { section.classList.add('hidden'); grid.innerHTML = ''; return; }
  section.classList.remove('hidden');
  grid.innerHTML = '';
  topByVolume(3).forEach((tok) => {
    const card = document.createElement('article');
    card.className = 'trend-card';
    card.tabIndex = 0;
    card.setAttribute('role', 'button');
    card.setAttribute('aria-label', tok.name);
    const pct = changePct(tok);
    card.innerHTML = `
      <div class="trend-top">
        ${tileHTML(tok)}
        <div>
          <div class="trend-name">${esc(tok.name)}</div>
          <div class="trend-sym">${esc(tok.symbol)} · #${esc(tok.id)}</div>
        </div>
      </div>
      <p class="trend-desc">${esc(tok.description || 'No description.')}</p>
      <div class="trend-metrics">
        <div><span>Price</span><strong>${fmtPrice(tok.priceMicro)}</strong> ${fmtChange(pct)}</div>
        <div><span>Market cap</span><strong class="money">${ugnotToGnot(tok.marketCapUgnot)} GNOT</strong></div>
        <div><span>Trades</span><strong>${fmtInt(tok.trades)}</strong></div>
        <div><span>Volume</span><strong class="money">${ugnotToGnot(tok.volumeGnot)} GNOT</strong></div>
      </div>`;
    card.addEventListener('click', () => openDetail(tok.id));
    card.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openDetail(tok.id); } });
    grid.appendChild(card);
  });
}

/* ---------- activity: real trade feed ---------- */
/* RecentTrades() from the realm — every buy/sell, newest first.
 * (v1 showed the token list again here; v2 shows actual trade events.) */
function renderActivity() {
  const body = $('activityBody');
  if (!tokensLoaded) {
    body.innerHTML = '<tr><td colspan="7" class="empty-state">Couldn’t load activity from the chain yet — the testnet RPC is having a moment. Try again in a bit.</td></tr>';
    $('activityFoot').textContent = '';
    return;
  }
  if (!trades.length) {
    body.innerHTML = '<tr><td colspan="7" class="empty-state">No trades yet. When the first token launches and trades, it will appear here.</td></tr>';
    $('activityFoot').textContent = launchStats
      ? `${launchStats.tokens} tokens · ${launchStats.trades} trades · ${ugnotToGnot(launchStats.volume)} GNOT volume · ${ugnotToGnot(launchStats.fees)} GNOT fees collected (1% per trade).`
      : '';
    return;
  }
  body.innerHTML = '';
  trades.forEach((tr) => {
    const tok = tokens.find((x) => String(x.id) === String(tr.tokenID));
    const row = document.createElement('tr');
    const sideCls = tr.side === 'buy' ? 'up' : 'down';
    row.innerHTML = `
      <td><code>${shortAddr(tr.trader)}</code></td>
      <td><strong>${tok ? esc(tok.name) : 'Token #' + esc(tr.tokenID)}</strong> <span style="color:var(--faint)">${tok ? esc(tok.symbol) + ' · #' + esc(tr.tokenID) : ''}</span></td>
      <td><span class="trade-side ${sideCls}">${tr.side === 'buy' ? 'Buy' : 'Sell'}</span></td>
      <td>${ugnotToGnot(tr.gnotAmount)} GNOT</td>
      <td>${fmtInt(tr.tokenAmount)}</td>
      <td>${fmtPrice(tr.priceMicro)}</td>
      <td>${fmtInt(tr.height)}</td>`;
    row.style.cursor = 'pointer';
    row.addEventListener('click', () => openDetail(tr.tokenID));
    body.appendChild(row);
  });
  $('activityFoot').textContent = launchStats
    ? `${launchStats.tokens} tokens · ${launchStats.trades} trades · ${ugnotToGnot(launchStats.volume)} GNOT volume · ${ugnotToGnot(launchStats.fees)} GNOT fees collected (1% per trade).`
    : '';
}

/* ---------- token detail ---------- */
async function openDetail(id, keepOpen) {
  const tok = tokens.find((x) => String(x.id) === String(id));
  if (!tok) return;
  currentDetailId = String(id);
  // Deep link: keep the URL on the open token so it can be shared.
  // Preserves other params (e.g. ?rpc=) and never creates history spam.
  try {
    const u = new URL(location.href);
    u.searchParams.set('token', String(id));
    history.replaceState(null, '', u.pathname + u.search);
  } catch (_) { /* non-http(s) contexts: ignore */ }
  setTile($('detailTile'), tok);
  $('detailName').textContent = tok.name;
  $('detailSymbol').textContent = tok.symbol;
  $('detailId').textContent = tok.id;
  $('detailHeight').textContent = fmtInt(tok.createdHeight);
  $('detailDescription').textContent = tok.description || 'No description.';
  $('detailCreator').textContent = shortAddr(tok.creator);
  $('detailCreator').title = tok.creator || '';
  $('detailPrice').textContent = fmtPrice(tok.priceMicro);
  $('detailMcap').textContent = ugnotToGnot(tok.marketCapUgnot) + ' GNOT';
  $('detailPool').textContent = ugnotToGnot(tok.poolGnot) + ' GNOT';
  $('detailHolders').textContent = fmtInt(tok.holders);
  $('detailTrades').textContent = fmtInt(tok.trades);
  $('detailVolume').textContent = ugnotToGnot(tok.volumeGnot) + ' GNOT';
  const pct = changePct(tok);
  $('detailChange').innerHTML = pct == null ? '' : '(' + fmtChange(pct) + ' since launch)';
  $('detailChart').innerHTML = sparklineSVG(tok.history, 620, 120, '#29b900') ||
    '<p class="muted">No price data yet.</p>';
  $('detailHistoryNote').textContent = tok.history.length < 2
    ? 'Only the launch price so far — buy or sell to move the price.'
    : `${tok.history.length} price points on-chain (launch to latest trade).`;
  $('detailStatus').textContent = '';
  $('detailStatus').className = 'form-status';

  // Your balance + creator fees (tolerate chain read failure).
  let myBalance = null;
  if (account) {
    try {
      const [b] = intsIn(await qeval(`${LAUNCH_PATH}.BalanceOf("${tok.id}", "${account.address}")`));
      myBalance = Number.isFinite(b) ? b : 0;
    } catch (_) { myBalance = null; }
  }
  $('yourBalance').textContent = myBalance == null ? '—' : fmtInt(myBalance) + ' ' + tok.symbol;
  const isCreator = account && tok.creator === account.address;
  $('claimLine').textContent = 'Creator fees: ' + ugnotToGnot(tok.creatorFees) + ' GNOT' +
    (isCreator ? ' (yours)' : ' (to ' + shortAddr(tok.creator) + ')');
  const claimBtn = $('claimBtn');
  if (isCreator && tok.creatorFees > 0) {
    claimBtn.classList.remove('hidden');
    claimBtn.textContent = 'Claim creator fees — ' + ugnotToGnot(tok.creatorFees) + ' GNOT';
  } else {
    claimBtn.classList.add('hidden');
  }
  updateBuyQuote();
  updateSellQuote();
  if (!keepOpen) {
    $('detailModal').classList.remove('hidden');
    document.body.style.overflow = 'hidden';
  }
}
function closeDetail() {
  $('detailModal').classList.add('hidden');
  document.body.style.overflow = '';
  currentDetailId = null;
  try {
    const u = new URL(location.href);
    u.searchParams.delete('token');
    history.replaceState(null, '', u.pathname + (u.search ? u.search : ''));
  } catch (_) { /* ignore */ }
}

async function copyTokenLink() {
  const tok = tokens.find((x) => String(x.id) === String(currentDetailId));
  if (!tok) return;
  const u = new URL(location.href);
  u.searchParams.set('token', tok.id);
  const url = u.toString();
  try {
    await navigator.clipboard.writeText(url);
    showToast('Token link copied.');
  } catch (_) {
    // Clipboard API needs a secure context; fall back to a temp textarea.
    try {
      const ta = document.createElement('textarea');
      ta.value = url;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
      showToast('Token link copied.');
    } catch (e2) {
      showToast('Copy failed — the link is: ' + url, true);
    }
  }
}

async function updateBuyQuote() {
  const tok = tokens.find((x) => String(x.id) === String(currentDetailId));
  if (!tok) return;
  const g = Number($('buyAmount').value);
  if (!Number.isFinite(g) || g <= 0) {
    $('buyQuote').textContent = 'Enter an amount to see the quote.';
    return;
  }
  const ugnot = gnotToUgnot(g);
  if (ugnot < 1000) { $('buyQuote').textContent = 'Minimum buy is 0.001 GNOT.'; return; }
  try {
    const [out, fee] = intsIn(await qeval(`${LAUNCH_PATH}.QuoteBuy("${tok.id}", ${ugnot})`));
    $('buyQuote').innerHTML = `You get <strong>${fmtInt(out)} ${esc(tok.symbol)}</strong> · fee ${ugnotToGnot(fee)} GNOT (1%).`;
  } catch (_) {
    $('buyQuote').textContent = 'Quote unavailable — check the chain and retry.';
  }
}
async function updateSellQuote() {
  const tok = tokens.find((x) => String(x.id) === String(currentDetailId));
  if (!tok) return;
  const n = Number($('sellAmount').value);
  if (!Number.isFinite(n) || n <= 0) {
    $('sellQuote').textContent = 'Enter an amount to see the quote.';
    return;
  }
  try {
    const [gross, fee, net] = intsIn(await qeval(`${LAUNCH_PATH}.QuoteSell("${tok.id}", ${Math.floor(n)})`));
    $('sellQuote').innerHTML = `You get <strong>${ugnotToGnot(net)} GNOT</strong> · fee ${ugnotToGnot(fee)} GNOT (1%).`;
  } catch (_) {
    $('sellQuote').textContent = 'Quote unavailable — check the chain and retry.';
  }
}

/* ---------- Adena ---------- */
// NOTE: this helper must NOT be named `adena` — the Adena extension injects
// its own `window.adena` object, which overwrites a global function of the
// same name and makes `adena()` throw "adena is not a function".
function getAdena() {
  if (typeof window.adena === 'undefined' || typeof window.adena.DoContract !== 'function') {
    throw new Error('Adena wallet not found. Install it from adena.app and reload.');
  }
  return window.adena;
}

async function connectWallet() {
  try {
    const a = getAdena();
    await a.AddEstablish('Erase Launchpad');
    const res = await a.GetAccount();
    if (res.status !== 'success' || !res.data) throw new Error(res.message || 'Could not read Adena account.');
    account = res.data;
    const btn = $('connectBtn');
    btn.textContent = shortAddr(account.address);
    btn.classList.add('connected');
    btn.title = account.address;
    if (account.chainId && account.chainId !== CHAIN_ID) {
      showToast(`Adena is on ${account.chainId} — switch to ${CHAIN_ID} (Onyx testnet).`, true);
      try { await a.SwitchNetwork(CHAIN_ID); } catch (_) { /* user may switch manually */ }
    } else {
      showToast('Wallet connected. Testnet GNOT only.');
    }
    await refreshAll();
  } catch (e) {
    showToast('Wallet error: ' + e.message, true);
  }
}

async function doContract(pkgPath, func, args, sendUgnot, gas) {
  const a = getAdena();
  if (!account) throw new Error('Connect Adena first.');
  const g = gas || GAS;
  // Send-field rules, learned the hard way:
  //   "0ugnot"  -> chain parseCoins error (non-positive coin amount)
  //   omitted   -> Adena "invalid format" (the key must be present)
  //   "1ugnot"  -> /vm.UnobservedSendError (realm never observes the coins)
  // Correct value for zero-funds calls is the EMPTY string.
  const res = await a.DoContract({
    messages: [{
      type: '/vm.m_call',
      value: {
        caller: account.address,
        send: sendUgnot > 0 ? sendUgnot + 'ugnot' : '',
        pkg_path: pkgPath,
        func: func,
        args: args,
      },
    }],
    gasFee: g.fee,
    gasWanted: g.wanted,
  });
  if (res.status !== 'success') throw new Error(res.message || 'Transaction failed.');
  return res.data; // BroadcastTxCommitResult { hash, ... }
}

async function runTx(label, fn, after) {
  if (!account) { showToast('Connect Adena first (top right).', true); return null; }
  showToast(label + '… confirm in Adena.');
  try {
    const tx = await doContract(...fn());
    showToast(label + ' broadcast! Tx: ' + (tx && tx.hash ? tx.hash : 'pending'));
    await new Promise((r) => setTimeout(r, 5000));
    await refreshAll();
    if (after) after();
    return tx;
  } catch (e) {
    showToast(label + ' failed: ' + e.message, true);
    return null;
  }
}

/* ---------- actions ---------- */
async function buyToken() {
  const tok = tokens.find((x) => String(x.id) === String(currentDetailId));
  if (!tok) return;
  const g = Number($('buyAmount').value);
  if (!Number.isFinite(g) || g <= 0) { $('detailStatus').textContent = 'Enter a GNOT amount to buy.'; $('detailStatus').className = 'form-status err'; return; }
  const ugnot = gnotToUgnot(g);
  if (ugnot < 1000) { $('detailStatus').textContent = 'Minimum buy is 0.001 GNOT.'; $('detailStatus').className = 'form-status err'; return; }
  let minOut = '0';
  try {
    const [out] = intsIn(await qeval(`${LAUNCH_PATH}.QuoteBuy("${tok.id}", ${ugnot})`));
    minOut = String(Math.floor(out * 0.99));
  } catch (_) { /* minOut stays 0: the realm still enforces the curve */ }
  $('detailStatus').textContent = 'Buying… confirm in Adena.';
  $('detailStatus').className = 'form-status';
  await runTx('Buy ' + tok.symbol, () => [LAUNCH_PATH, 'Buy', [tok.id, minOut], ugnot]);
  $('detailStatus').textContent = '';
}

async function sellToken() {
  const tok = tokens.find((x) => String(x.id) === String(currentDetailId));
  if (!tok) return;
  const n = Number($('sellAmount').value);
  if (!Number.isFinite(n) || n <= 0) { $('detailStatus').textContent = 'Enter a token amount to sell.'; $('detailStatus').className = 'form-status err'; return; }
  const amount = Math.floor(n);
  let minOut = '0';
  try {
    const [, , net] = intsIn(await qeval(`${LAUNCH_PATH}.QuoteSell("${tok.id}", ${amount})`));
    minOut = String(Math.floor(net * 0.99));
  } catch (_) { /* minOut stays 0 */ }
  $('detailStatus').textContent = 'Selling… confirm in Adena.';
  $('detailStatus').className = 'form-status';
  await runTx('Sell ' + tok.symbol, () => [LAUNCH_PATH, 'Sell', [tok.id, String(amount), minOut], 0]);
  $('detailStatus').textContent = '';
}

async function claimFees() {
  const tok = tokens.find((x) => String(x.id) === String(currentDetailId));
  if (!tok) return;
  $('detailStatus').textContent = 'Claiming… confirm in Adena.';
  $('detailStatus').className = 'form-status';
  await runTx('Claim creator fees', () => [LAUNCH_PATH, 'ClaimCreatorFees', [tok.id], 0]);
  $('detailStatus').textContent = '';
}

/* ---------- platform fees (keeper only) ----------
 * The realm accrues 0.5% of every trade as platform fees, claimable only
 * by the keeper (the deployer). This footer line stays hidden unless the
 * connected wallet is the deployer. */
async function updatePlatformFees() {
  const line = $('platformFeesLine');
  if (!account || account.address !== DEPLOYER) { line.classList.add('hidden'); return; }
  line.classList.remove('hidden');
  try {
    const [amt] = intsIn(await qeval(`${LAUNCH_PATH}.PlatformFees()`));
    const ugnot = Number.isFinite(amt) ? amt : 0;
    $('platformFeesAmount').textContent = ugnotToGnot(ugnot) + ' GNOT';
    $('claimPlatformWrap').style.display = ugnot > 0 ? '' : 'none';
  } catch (_) {
    $('platformFeesAmount').textContent = '—';
    $('claimPlatformWrap').style.display = 'none';
  }
}
async function claimPlatformFees() {
  $('platformFeesAmount').textContent = 'Claiming… confirm in Adena.';
  await runTx('Claim platform fees', () => [LAUNCH_PATH, 'ClaimPlatformFees', [], 0]);
  await updatePlatformFees();
}

/* ---------- token image: upload + URL (launch form) ---------- */
/* Mirrors the realm's CreateToken imageURL validation exactly: https,
 * max 500 chars, no whitespace, no |, ending in .png/.jpg/.jpeg/
 * .webp/.gif, or a Vercel Blob URL. Empty string = no image. */
let uploadedImageURL = '';
let uploadInFlight = false;

function isValidImageURL(u) {
  if (!u) return true; // empty = no image
  if (u.length > 500 || /\s/.test(u) || u.includes('|')) return false;
  if (!u.startsWith('https://')) return false;
  const lower = u.toLowerCase();
  if (lower.includes('.blob.vercel-storage.com')) return true;
  return /\.(png|jpe?g|webp|gif)$/.test(lower);
}
function setUploadStatus(msg, isError) {
  const el = $('uploadStatus');
  el.textContent = msg;
  el.className = 'field-hint' + (isError ? ' err' : '');
}
function showImagePreview(url) {
  const wrap = $('imagePreviewWrap');
  const img = $('launchImagePreview');
  if (!url) { wrap.classList.add('hidden'); img.removeAttribute('src'); return; }
  img.src = url;
  wrap.classList.remove('hidden');
}
function clearUploadedImage() {
  uploadedImageURL = '';
  $('launchImageFile').value = '';
  showImagePreview('');
  setUploadStatus('Upload a square image (PNG, JPG, WebP or GIF, max 4 MB). It is stored on the site and shown on the token card.', false);
}
async function handleImageFile(file) {
  if (!file) return;
  if (!file.type || !file.type.startsWith('image/')) {
    setUploadStatus('That file is not an image — pick a PNG, JPG, WebP or GIF.', true);
    return;
  }
  if (file.size > 4 * 1024 * 1024) {
    setUploadStatus('Image is bigger than 4 MB — pick a smaller one.', true);
    return;
  }
  // Local preview first, then upload in the background.
  showImagePreview(URL.createObjectURL(file));
  setUploadStatus('Uploading…', false);
  $('launchBtn').disabled = true;
  uploadInFlight = true;
  try {
    const res = await fetch('/api/upload?filename=' + encodeURIComponent(file.name), {
      method: 'POST',
      headers: { 'Content-Type': file.type },
      body: file,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || ('upload HTTP ' + res.status));
    if (!data.url || !data.url.startsWith('https://')) throw new Error('upload returned no URL');
    uploadedImageURL = data.url;
    showImagePreview(uploadedImageURL);
    setUploadStatus('Uploaded — this image will be attached to your token.', false);
  } catch (e) {
    uploadedImageURL = '';
    showImagePreview('');
    setUploadStatus('Upload failed (' + e.message + ') — try again, or paste an image URL below.', true);
  } finally {
    uploadInFlight = false;
    $('launchBtn').disabled = false;
  }
}

async function launchToken(e) {
  e.preventDefault();
  if (!account) { $('launchStatus').textContent = 'Connect Adena first (top right).'; $('launchStatus').className = 'form-status err'; return; }
  const name = $('launchName').value.trim();
  const symbol = $('launchSymbol').value.trim();
  const description = $('launchDescription').value.trim();
  if (!name || !symbol) {
    $('launchStatus').textContent = 'Fill in the token name and symbol.';
    $('launchStatus').className = 'form-status err';
    return;
  }
  if (/[|\n\r]/.test(name + symbol + description)) {
    $('launchStatus').textContent = 'Name, symbol and description cannot contain | or newlines.';
    $('launchStatus').className = 'form-status err';
    return;
  }
  // Image: an uploaded image takes priority over the URL field.
  const imageURL = uploadedImageURL || $('launchImageUrl').value.trim();
  if (!isValidImageURL(imageURL)) {
    $('launchStatus').textContent = 'That image URL is not valid — use an https link ending in .png, .jpg, .jpeg, .webp or .gif (or a Vercel Blob URL).';
    $('launchStatus').className = 'form-status err';
    return;
  }
  const btn = $('launchBtn');
  btn.disabled = true;
  $('launchStatus').textContent = 'Launching… confirm in Adena (0.01 GNOT).';
  $('launchStatus').className = 'form-status';
  try {
    const tx = await doContract(LAUNCH_PATH, 'CreateToken', [name, symbol, description, imageURL], CREATE_FEE_UGNOT);
    $('launchStatus').textContent = 'Launched! Tx: ' + (tx && tx.hash ? tx.hash : 'pending') + ' — refreshing launches…';
    $('launchForm').reset();
    clearUploadedImage();
    await new Promise((r) => setTimeout(r, 5000));
    await refreshAll();
    showView('launches');
  } catch (err) {
    $('launchStatus').textContent = 'Launch failed: ' + err.message;
    $('launchStatus').className = 'form-status err';
  } finally {
    btn.disabled = false;
  }
}

/* ---------- views / nav ---------- */
function showView(name) {
  ['Launches', 'Activity', 'Launch'].forEach((v) => {
    $('view' + v).classList.toggle('hidden', v.toLowerCase() !== name);
    $('nav' + v).classList.toggle('active', v.toLowerCase() === name);
  });
  window.scrollTo({ top: 0 });
  if (name === 'activity') renderActivity();
}

$('navLaunches').addEventListener('click', () => showView('launches'));
$('navActivity').addEventListener('click', () => showView('activity'));
$('navLaunch').addEventListener('click', () => showView('launch'));
$('navHow').addEventListener('click', () => { showView('launches'); document.querySelector('.how-strip').scrollIntoView({ behavior: 'smooth' }); });
$('topLaunchBtn').addEventListener('click', () => showView('launch'));
$('heroLaunchBtn').addEventListener('click', () => showView('launch'));
$('heroExploreBtn').addEventListener('click', () => { showView('launches'); document.querySelector('.feed-head').scrollIntoView({ behavior: 'smooth' }); });
$('brandHome').addEventListener('click', (e) => { e.preventDefault(); showView('launches'); });
$('connectBtn').addEventListener('click', connectWallet);
$('refreshBtn').addEventListener('click', refreshAll);
$('detailCloseBtn').addEventListener('click', closeDetail);
$('detailModal').addEventListener('click', (e) => { if (e.target === $('detailModal')) closeDetail(); });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeDetail(); });
$('buyAmount').addEventListener('input', updateBuyQuote);
$('sellAmount').addEventListener('input', updateSellQuote);
$('buyBtn').addEventListener('click', buyToken);
$('sellBtn').addEventListener('click', sellToken);
$('claimBtn').addEventListener('click', claimFees);
$('copyLinkBtn').addEventListener('click', copyTokenLink);
$('claimPlatformBtn').addEventListener('click', claimPlatformFees);
$('launchForm').addEventListener('submit', launchToken);
$('launchImageFile').addEventListener('change', (e) => handleImageFile(e.target.files[0]));
$('removeImageBtn').addEventListener('click', clearUploadedImage);
$('launchImageUrl').addEventListener('input', () => {
  // Live preview for a pasted URL — only when nothing was uploaded.
  if (uploadedImageURL) return;
  const u = $('launchImageUrl').value.trim();
  showImagePreview(isValidImageURL(u) && u ? u : '');
});
$('searchInput').addEventListener('input', renderGrid);
$('sortSelect').addEventListener('change', renderGrid);

/* ---------- boot ---------- */
$('rpcLabel').textContent = 'RPC: ' + RPC;
refreshAll();
setInterval(refreshAll, 30000);

// Deep link: ?token=<id> opens the token detail once loaded.
const bootToken = params.get('token');
if (bootToken) {
  const tryOpen = () => {
    if (tokens.some((x) => String(x.id) === String(bootToken))) {
      openDetail(bootToken);
      return true;
    }
    return false;
  };
  if (!tryOpen()) {
    const iv = setInterval(() => { if (tryOpen()) clearInterval(iv); }, 500);
    setTimeout(() => clearInterval(iv), 10000);
  }
}

// Deep link: ?view=activity|launch|launches opens that view on load
// (also used to screenshot the Activity feed and launch form).
const bootView = params.get('view');
if (bootView === 'activity' || bootView === 'launch' || bootView === 'launches') {
  showView(bootView);
}
