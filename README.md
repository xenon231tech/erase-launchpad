# Erase Launchpad

A bonding-curve token launcher (pump.fun-style) on Gno.land (Onyx testnet).
Anyone can launch a token for 0.01 GNOT; anyone can buy and sell it
against a constant-product bonding curve with virtual reserves — every
token is tradable from the first block, no liquidity pool to seed, no
counterparty needed.

Built for the **Gnome Tavern Hackathon** (DoraHacks, deadline 18 Dec 2026
08:00 WIB). Testnet play money only.

## Status: LIVE on Onyx testnet (deployed 8 Dec 2026)

The realm is live and seeded; the frontend is live on Vercel. Testnet
play money only.

> Onyx parks every new package (inert policy) until the gpao
> package-approvals oracle enables it. A deploy that reports
> `success:true` may still sit in the review queue for hours or days —
> that happened to Tavern Market (4 submissions, all `success:true`,
> still queued 8 Dec 2026). Do not re-submit while queued.

## How it works

One realm, `erase_launchpad`, holds every token as an internal ledger
(Gno cannot deploy realms dynamically, so there is no per-token realm).

- **Launch** — `CreateToken(name, symbol, description)` costs exactly
  0.01 GNOT (10,000 ugnot). Name 1–32 chars, symbol 1–8 uppercase
  A–Z0–9, description ≤ 280 chars. Token IDs are sequential strings
  ("1", "2", …). Every token starts with the same virtual reserves:
  **30 GNOT + 1,000,000,000 whole-unit tokens**, so the launch price is
  always 0.03 ugnot per token and the initial market cap is 30 GNOT.
- **Price** — constant-product curve, the same shape as TavernSwap:
  `out = in × reserveOut / (reserveIn + in)`. Every buy pushes the
  price up; every sell pulls it down. Price history is recorded
  on-chain (capped at 50 points per token) and drawn as a chart in the
  frontend.
- **Fee** — 1% on every trade, split 50/50: 0.5% to the token creator
  (claimable per token via `ClaimCreatorFees`), 0.5% to the platform
  keeper (claimable via `ClaimPlatformFees`). The fee is taken off the
  top, so the curve itself is fee-free: a full round trip (buy then
  immediately sell the same tokens) returns the input minus the two
  1% fees.
- **Tokens are whole units (0 decimals)** and live only in the realm
  ledger — they are **not GRC20 coins and cannot leave the realm**.
  That is a deliberate v1 trade-off (see Honest limits).

## Realm functions

| Function | Type | Notes |
| --- | --- | --- |
| `CreateToken(name, symbol, description)` | call | Exact 0.01 GNOT via OriginSend; returns token ID |
| `Buy(tokenID, minOut)` | call | OriginSend GNOT, 0.001–1,000 GNOT; returns tokens out |
| `Sell(tokenID, amountIn, minOut)` | call | Ledger debit, no OriginSend; returns net GNOT |
| `ClaimCreatorFees(tokenID)` | call | Creator only; returns amount claimed |
| `ClaimPlatformFees()` | call | Keeper (deployer) only; returns amount claimed |
| `TokenCount()` | view | Number of tokens launched |
| `GetToken(id)` / `ListTokens()` | view | Pipe-delimited, 15 fields; newest first |
| `BalanceOf(id, addr)` | view | Whole-unit balance |
| `Price(id)` | view | ugnot per token × 1e6 (initial 30,000) |
| `MarketCap(id)` | view | ugnot (initial 30,000,000 = 30 GNOT) |
| `QuoteBuy(id, amountIn)` | view | (tokensOut, fee) |
| `QuoteSell(id, amountIn)` | view | (grossOut, fee, netOut) |
| `Keeper()` / `PlatformFees()` / `CreatorFees(id)` | view | Fee state |
| `Stats()` | view | (tokens, trades, volumeGnot, fees) |

## Verified numbers (local, 8 Dec 2026)

- `gno fmt` clean; `gno lint` 0; **`gno test` 12/12 pass**
  (create, validation, buy/sell math, fee split, round trip, price
  movement, claims, list/stats, 100-GNOT buy, render).
- **Local e2e `e2e/run-e2e.py`: ALL PASS 38/38** against a local
  gnodev — 3 tokens created, buys/sells with exact balances, fee
  claims, quotes, final stats.
- Exact math (verified independently in Python first):
  buy 1 GNOT → **31,945,788** tokens (fee 10,000: 5,000 creator +
  5,000 platform; pool 990,000; reserve 968,054,212; price 32,012;
  mcap 32,012,669); sell half (15,972,894) → gross 503,034, fee
  5,030, net **498,004**; full round trip net **980,100** (exactly the
  two 1% fees; 1 ugnot truncation dust stays in the pool); second
  1 GNOT buy → 29,967,907 tokens (price moved up); price history
  `30000,32012,34090`; buy 100 GNOT → 767,441,860 tokens.

### Gas used (measured, local gnodev)

| Call | Gas |
| --- | --- |
| CreateToken | ~4.86–5.05M |
| Buy | 3,940,217 |
| Sell | 4,069,586 |
| ClaimCreatorFees | 2,691,839 |

Frontend uses GAS_WANTED 15,000,000 / fee 15,000 for all calls (~3×
headroom).

### Storage cost per call (measured, local gnodev, 100 ugnot/byte)

| Call | Storage delta | Total tx cost |
| --- | --- | --- |
| CreateToken | 2,756 bytes | 290,600 ugnot |
| Buy | 218 bytes | 36,800 ugnot |
| Sell | 39 bytes | 18,900 ugnot |

On Onyx the effective storage rate observed is ~160 ugnot/byte, so
on-chain costs run ~1.6× the storage-fee component above.

## Estimated deploy cost (Onyx, from measured sizes)

- **addpkg** — source is 31,029 bytes (the realm .gno **plus** its
  _test.gno, which `addpkg` uploads too): deposit 3.10–4.96 GNOT
  at 100–160 ugnot/byte + 0.03 GNOT gas = **3.13–4.99 GNOT**.
  `deploy-onyx.py` sets max-deposit 8,000,000 ugnot for headroom.
- **Seed** — 3 × CreateToken ≈ 1.35 GNOT (0.45 each at the Onyx
  rate, incl. the 0.01 GNOT creation fee); seed trades put 3.5 GNOT
  into the pools as backing for deployer-held tokens (recoverable by
  selling) + ~0.09 GNOT gas/storage.
- **Total outlay ≈ 8–10 GNOT**, of which ~3.5 GNOT is pool backing
  for deployer-held tokens. **True sunk cost ≈ 4.5–6.5 GNOT.**
  Hunting wallet holds ~105.7 GNOT — comfortably covered.

## Frontend

Static site, Vercel-ready (`frontend/`): launches feed (token cards
with symbol tile, price, market cap, trades, SVG sparkline from
on-chain price history), token detail modal (price stats, SVG price
chart from on-chain history, buy/sell box with live QuoteBuy/
QuoteSell + 1% slippage minOut, your balance, claim creator fees),
Activity view (ranked by volume), launch form (0.01 GNOT), Adena
wallet connect, `?token=<id>` deep link, 30s refresh.

Design: Northbound Wealth reference — warm paper `#fcf9f4` / `#f7f1e7`,
ink `#141414`, teal accent `#5ecab7` (hover `#4fbca8`, ink `#1b6a5d`),
coral `#a8401f`, peach `#f5d3b5`; Instrument Serif display + Inter;
radii 18/28px + pill; hard `2px 2px 0 0 #141414` offset shadows.
**Logo is a real image file** (teal launch arrow rising from an
eraser block on warm cream, no text): `frontend/assets/logo.png`
512×512 in the header, `frontend/favicon.png` 64×64 as favicon,
`frontend/assets/logo-source-1600.png` 1600×1600 source.

Frontend rules reused from Tavern Market: helper is `getAdena()`
(never `adena` — it collides with `window.adena`); zero-fund calls
send `''` (never `"0ugnot"`); chain errors show one friendly line —
if the realm is not live yet: “Erase Launchpad is not live on-chain
yet — it is still in the testnet review queue. Launches appear
automatically once it is enabled.”

Verified visually against a seeded local gnodev (desktop 1440px +
mobile 390px + detail modal): real chain data loads, quotes update
live, no horizontal overflow. Screenshots in `docs/`.

## Deploy

```sh
# Onyx testnet (needs session confirmation before any signing/broadcast)
python3 deploy/deploy-onyx.py        # addpkg -> wait for gpao enable -> seed 3 tokens + trades -> verify
# Vercel (public site)
python3 deploy/deploy-vercel.py      # uploads files, creates deployment, turns SSO off, verifies 200
```

`deploy-onyx.py` is resume-safe (skips labels recorded with code 0 in
`deploy/deploy-log.json`) and includes the tx re-query fallback: if
`broadcast_tx_commit` returns an empty `tx_result`, it re-queries the
tx by hash at 3/10/30/60s, and if the account sequence advanced past
the tx's sequence it treats the tx as included rather than failing —
never fail on an unreadable result while the hash proves inclusion
(lesson from Tavern Market, 8 Dec 2026).

## Honest limits

- Tokens are internal-ledger only, **not GRC20** — no transfers, no
  Adena token view, no DEX listing. Graduation to a real DEX is v2.
- No trade-history feed (only aggregate stats + price history). v2.
- Price history is capped at 50 points per token.
- No anti-sniping / anti-rug controls beyond the curve itself.
- Creation fee and keeper are set at deploy; the keeper is the
  deployer (`g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r`).

## Files

```
realm/erase_launchpad/   erase_launchpad.gno, erase_launchpad_test.gno, gnomod.toml
frontend/                index.html, style.css, app.js, favicon.png,
                         assets/logo.png, assets/logo-source-1600.png
e2e/                     run-e2e.py (38/38), seed-and-shoot.py (docs screenshots)
deploy/                  deploy-onyx.py, deploy-vercel.py, txencode
docs/                    browse-desktop.png, browse-mobile.png, detail-desktop.png
README.md  SUBMISSION.md
```

## Live deployment (v2 — deployed 8 Dec 2026, ~06:03 WIB)

- **Realm v2 (current):** `gno.land/r/g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r/erase_launchpad_v2`
- gnoweb v2: https://latest.testnets.gno.land/r/g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r/erase_launchpad_v2 — HTTP 200, TokenCount 0, zero trades at deploy
- Website: https://erase-launchpad-xenon231techs-projects.vercel.app/ — HTTP 200 (deployment `dpl_92CKU4RqKJvt9D6L4UtcUPXhKNvs`, READY, SSO off; repointed to the v2 realm 8 Dec ~06:06 WIB)
- **v1 realm ABANDONED:** `.../erase_launchpad` (4 tokens incl. KNJ) stays on-chain but is no longer referenced anywhere in the frontend — the site shows no trace of it. The v1 addpkg tx was `nbactRfO7VvaTHMR5JiRwspR81G4xXA3g3F1V9M/EF4=`, height 1695390; v2 addpkg tx `TDZoADFjmoYLEPT3tSW6sYbGYoC0lQLbg7KQHjewEaY=`, height 1699323.
- v1 history (for the record): v1 deployed 8 Dec ~02:00 WIB, cost 7.02 GNOT outlay (105,664,356 → 98,648,760 ugnot); seed tokens #1 ERASE, #2 TACO, #3 PAPER with seed buys 1 + 0.5 GNOT, one sell of half the deployer's #1 balance, one more 2 GNOT buy — Stats after deploy: 3 tokens, 4 trades, volume 4,003,034 ugnot, fees 70,030 ugnot. First addpkg attempt failed on gas (39.78M used > 30M wanted) and cost only its 30,000 ugnot fee; gas-wanted was raised to 60M for the retry.
- **v2 frontend repoint (8 Dec ~06:06 WIB):** every realm reference now points at `erase_launchpad_v2` (same Vercel project/URL). CreateToken sends 4 args (name, symbol, description, imageURL). Launch form has an image upload (POST `/api/upload` → public Vercel Blob store `erase-launchpad-images`, `store_Wl2cKITeBsLL8mqa`, `BLOB_READ_WRITE_TOKEN` env var on the project; verified live with a test upload) with an image-URL text field as fallback; form validation mirrors the realm (https, ≤500 chars, image extension or Blob URL). Token images render on card/trending/modal tiles from GetToken field 15, with the gradient letter tile as fallback when empty or when the image fails to load. Activity is now a real trade feed from `RecentTrades()` (newest first: trader, token, side, GNOT, tokens, price, block; rows open the token modal). `?view=activity|launch|launches` deep-links added. Also fixed: `BalanceOf` qeval in the modal now quotes both args (was unquoted address — balance always read as "—"). Verified against a seeded local gnodev (screenshots in `docs/verify-*-v2.png`): empty state shows 0 tokens correctly, Activity shows 5 real trades, modal opens via `?token=1` with the image tile. Batch-3 items still NOT implemented.
- Visual rebuild (8 Dec ~22:44 WIB, frontend only, no realm changes): dark near-black theme (#030403, neon green #29B900, red-orange #CC4011, Space Grotesk + Inter, no serif) inspired by — not copied from — the Dribbble "Memecoin Launchpad UI Design" shot. Desktop sidebar layout (logo tile + nav: Launches / Activity / Launch a token / How it works; mobile collapses to a top bar with a scrollable second-row nav). Ticker strip (top tokens by volume, real data). "Trending Now" top 3 by volume, labelled as totals since launch. Token grid restyled with a pool-backing bar that visualizes a real ratio (poolGnot / marketCapUgnot — both ugnot-denominated; verified live: KNJ 10.3%, ERASE 9.3%, TACO 1.6%, PAPER 0.0%). Gradient avatars re-paletted for the dark theme. All prior functionality kept: live chain reads, buy/sell modal with chart, launch form, Activity, FAQ, How-it-works, deep links, copy-link, deployer-only platform-fee claim, OG tags. The interrupted batch-3 items (last-updated timestamp, top-gainer line, launch preview, share buttons, footer links row, Activity summary line) were NOT implemented in this rebuild.
- New dark-theme logo (8 Dec ~22:47 WIB, deployment `dpl_8EmLR9Qqob9G6m7TsHpCXV78aXNT`, READY): neon-green launch arrow rising from a dark eraser block on near-black, no text in the image, PNG with transparent corners. Files: `assets/logo.png` (512), `assets/logo-source-1600.png` (1600), `favicon.png` (64); brand-tile background changed from cream to transparent. Old cream logo preserved as `assets/logo-classic-cream.png` (local only, not deployed). Brand name unchanged everywhere: Erase Launchpad (title, wordmark, copy).
- Website completion pass batch 2 (8 Dec ~02:25 WIB, frontend only, no realm changes): OG/Twitter meta tags; FAQ section (5 Q&As); token deep links (`?token=<id>` opens the modal, URL stays in sync, "Copy token link" button in the modal); platform-fee claim UI in the footer, visible only to the deployer wallet (reads `PlatformFees()` getter, calls `ClaimPlatformFees`); per-token gradient avatars (deterministic hash → 6-palette teal/coral/peach/ink gradients on card + modal tiles). Batch 1 (mobile nav, false-empty-state fix, friendly RPC error, How-it-works strip) went live 8 Dec ~02:20 WIB.
- GitHub repo: TBD (user creates, suggested `xenon231tech/erase-launchpad`)
- Demo video: TBD (user uploads to YouTube)

Deploy notes (for the next deploy, not just this one): gnoweb returns HTTP 403 to the default Python-urllib User-Agent — deploy scripts must send a browser UA or the `wait_live` poll can never see a 200. The public RPC drops connections mid-broadcast; a re-sent identical tx returns "Tx already exists in cache" — verify inclusion via sequence advancement, never assume failure. `BalanceOf` qeval needs both args quoted: `BalanceOf("1", "g1...")`. The deploy log is dumped after every step so a later exit cannot lose recorded steps.
