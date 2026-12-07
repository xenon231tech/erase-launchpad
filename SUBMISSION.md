# Erase Launchpad — DoraHacks submission draft

**Status: DEPLOYED (v2) — not submitted yet.** v2 Onyx deploy + Vercel deploy done 8 Dec 2026. Still needed: demo video (record against the live site), GitHub repo (user creates), then the user submits the form (deadline 18 Dec 2026 08:00 WIB). Note: v1 (`erase_launchpad`, 3 seed tokens + KNJ) was replaced by a fresh v2 (`erase_launchpad_v2`, 0 tokens) at the user's request — the v1 realm still exists on-chain but is abandoned and is not referenced anywhere in the live site.

## Form values

- **Name:** Erase Launchpad
- **Brief:** A bonding-curve token launcher on Gno.land (Onyx testnet). Launch a token for 0.01 GNOT and trade it instantly on a constant-product curve — no liquidity pool to seed, no counterparty needed. Every trade costs 1%, split 50/50 between the token creator and the platform. Testnet play money only.
- **Website:** `https://erase-launchpad-xenon231techs-projects.vercel.app/` — LIVE, HTTP 200 (v2 deployment `dpl_92CKU4RqKJvt9D6L4UtcUPXhKNvs`)
- **GitHub:** TBD — user creates the repo (suggested: `https://github.com/xenon231tech/erase-launchpad`)
- **Video:** TBD — user uploads the demo video to YouTube
- **Logo:** `frontend/assets/logo.png` (neon-green launch arrow on near-black, no text)
- **Tags:** main Crypto / Web3, sub-category DeFi, L1 Gno.land, L2/Appchains/Other empty
- **Team Info:** Solo builder — Mohamad Ikhsan (Xann). Built the Gno realm (bonding-curve launcher with internal multi-token ledger, token images, on-chain trade history), frontend, and demo video.
- **Contact Info:** user's DoraHacks email (unknown — do not guess)

## Long description (paste into the form)

```markdown
# Erase Launchpad — launch a token in one click

Erase Launchpad is a bonding-curve token launcher on Gno.land (Onyx
testnet), in the spirit of pump.fun. Pick a name, pay 0.01 GNOT, and
your token is tradable from the first block — priced by a
constant-product bonding curve with virtual reserves (30 GNOT +
1,000,000,000 tokens), so there is no liquidity pool to seed and no
counterparty needed. Every buy pushes the price up; every sell pulls
it down. The price history is recorded on-chain and drawn as a chart.

## How it works

- **Launch** — `CreateToken(name, symbol, description, imageURL)`
  costs exactly 0.01 GNOT. Every token starts at the same launch
  price (0.03 ugnot) and the same initial market cap (30 GNOT).
  Creators can attach an image (upload or URL), changeable later by
  the creator only.
- **Trade** — `Buy(tokenID, minOut)` and `Sell(tokenID, amountIn,
  minOut)` price every trade on the curve, with a 1% slippage guard
  (`minOut`) shown live in the buy/sell box.
- **Fees** — 1% on every trade, split 50/50: half to the token creator
  (claimable per token), half to the platform keeper. The fee is taken
  off the top, so a full round trip returns the input minus exactly
  the two 1% fees.
- **Discover** — a launches feed with price, market cap, trades, token
  images, and a sparkline from on-chain price history; an Activity
  view showing the real on-chain trade feed (`RecentTrades`, newest
  first); token detail with price stats, a price chart, and your
  balance.

## What is real

- One Gno realm holds every token as an internal ledger (Gno cannot
  deploy realms dynamically, so there is no per-token realm).
- `gno test` 15/15 pass; local e2e all pass against a local gnodev
  with exact balances and fees (buy 1 GNOT → 31,945,788 tokens; sell
  half → net 498,004; round trip net 980,100), plus creator-only image
  changes and exact trade-feed amounts.
- The frontend reads the chain directly (qeval) and writes through
  Adena — no mock data anywhere. Token images upload to a public
  Vercel Blob store and are stored on-chain per token.

## Honest limits

- Tokens are internal-ledger only, not GRC20 — no transfers, no DEX
  listing yet (future: graduation to a real DEX).
- Trade history is capped at the last 100 trades per realm; price
  history is capped at 50 points per token.
- Testnet play money only.
```

## Organizer fields

- **Deployment link:** `https://latest.testnets.gno.land/r/g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r/erase_launchpad_v2` — LIVE, HTTP 200; addpkg `TDZoADFjmoYLEPT3tSW6sYbGYoC0lQLbg7KQHjewEaY=` height 1699323; 0 tokens (fresh launch, no seeding)
- **Realm path:** `gno.land/r/g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r/erase_launchpad_v2`
- **Is this a new project?** This is a new project, built entirely during Gnome Tavern.
- **Payout wallet:** `g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r`
- **How did you hear about this hackathon?** DoraHacks
- **Country:** Indonesia
- **Contact:** `@moneygoldbitcoin`
- **KYC:** Yes
- **Teammates:** No

## Deployment checklist (before submitting)

- [x] Onyx deploy v2: `python3 deploy/deploy-onyx-v2.py` — addpkg success + gnoweb 200 + TokenCount 0 (8 Dec 2026)
- [x] Record addpkg tx hash / height in README.md live-deployment section
- [x] Vercel deploy v2: `python3 deploy/deploy-vercel.py` — production URL 200, SSO off
- [ ] Demo video: record against the live site with real listings, user uploads to YouTube
- [ ] GitHub repo created by user; text files pushed (one batched push); repo description/website/topics set
- [ ] README.md + this file updated with real links (no TBD left)
