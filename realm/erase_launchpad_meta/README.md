# Erase Launchpad — Token Image Registry

Token-image registry for Erase Launchpad (Gnome Tavern Hackathon,
Onyx testnet only — play money, no value).

## Why a separate realm

The live launchpad realm
(`gno.land/r/g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r/erase_launchpad`)
is immutable and its `CreateToken` has no image field, so token
images cannot be added to it. This realm maps a launchpad token ID to
an image URL instead. The website reads `GetImage` per token and falls
back to a generated gradient tile while this realm is not yet enabled
or a token has no image.

## Functions

- `SetImage(tokenID, imageURL)` — set a token's image. Only the
  token's creator can call it (enforced on-chain, see below).
- `ClearImage(tokenID)` — remove a token's image. Creator only.
- `GetImage(tokenID) string` — the image URL, or `""` if none is set.
  Panics `token not found` for unknown token IDs.
- `ImageCount() int64` — number of tokens with an image set.
- `Render(path)` — counts + token IDs only, never user-supplied text
  (no URLs in Render, same rule as the launchpad realm).

## Creator enforcement (on-chain, via import)

`SetImage`/`ClearImage` import the live launchpad realm and call its
`GetToken(tokenID)`, which returns a pipe-delimited line whose field 4
is the creator's bech32 address. The caller must match that creator.
This is airtight: the frontend never decides who may set an image.

The alternative considered was first-setter-wins (the first caller to
set an image becomes its owner). It was rejected: anyone could squat
an unset token's image before its creator, and the creator could never
override it. The import approach has no such hole.

## Image URL rules

- `https://` only, at most 500 characters, no whitespace.
- Either a Vercel Blob host (`*.blob.vercel-storage.com`, any
  extension) or an image extension: `.png` / `.jpg` / `.jpeg` /
  `.webp` / `.gif` (case-insensitive; query strings and fragments
  allowed). SVG is deliberately rejected (it can carry scripts).

## Local testing prerequisite (module-cache seed)

`gno test` resolves the cross-realm import by downloading the
launchpad package from the chain via the mainnet RPC — which does not
have this Onyx-testnet realm, and is unreachable from this VM anyway.
So the import is resolved locally from the module cache instead. The
cache + marker are seeded once with:

```sh
bash ~/workspace/gnome-tavern-launchpad/deploy/seed-launchpad-modcache.sh
```

That copies the local launchpad source into
`~/.config/gno/pkg/mod/gno.land/r/g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r/erase_launchpad/`
and creates the marker file (named by
`bech32("g", sha256("pkgPath:" + importPath)[:20])`, the same scheme
`gno` itself uses in `pkg/mod/.markers/`). Re-run it after `gno
clean`, a VM rebuild, or any change to the launchpad realm source.
On-chain deployment does NOT need this step — the chain resolves the
import against the deployed launchpad realm.

Verified on this VM: `gno fmt` clean, `gno lint` 0, `gno test` 7/7
pass (set by creator, set by non-creator fails, clear, invalid URLs,
GetImage unset, unknown token, Render). The tests create real tokens
in the imported launchpad package (via `launchpad.CreateToken`) and
exercise the creator check end to end.

## Deploy (later — NOT done yet)

Onyx testnet, same flow as the launchpad deploy (see
`../deploy/deploy-onyx.py` for the offline-sign + broadcast pattern).
Package: 13,176 bytes total (source + tests + gnomod). Budget
gas-wanted 60000000 (the launchpad's 31 KB addpkg needed ~39.8M gas
in preprocessing, so 60M leaves headroom) and max-deposit
8000000ugnot:

```sh
export PATH=$HOME/go1.25/go/bin:$HOME/go/bin:$PATH
gnokey maketx addpkg tavern \
  -pkgdir ~/workspace/gnome-tavern-launchpad/realm/erase_launchpad_meta \
  -pkgpath gno.land/r/g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r/erase_launchpad_meta \
  -gas-wanted 60000000 -gas-fee 60000ugnot \
  -max-deposit 8000000ugnot -chainid onyx-1 -broadcast=false
# then sign + broadcast with the established offline flow, and wait
# for the gpao oracle to enable it (inert policy): poll gnoweb with a
# browser User-Agent until it returns 200.
```

Gnoweb once live:
`https://latest.testnets.gno.land/r/g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r/erase_launchpad_meta`

## Frontend integration note

- After `ListTokens`, call `GetImage("<id>")` once per token ID via
  qeval (same `vm/qeval` path the site already uses, e.g.
  `GetImage("1")`). Cache the results for the page load.
- `""` means no image: show the gradient tile.
- If the qeval errors (realm not enabled yet / RPC hiccup), treat
  ALL tokens as imageless and keep the gradient tiles — never show a
  broken image or an error banner for this. Retry on the next 30s
  refresh.
- Offer "set image" only to the token's creator: compare the
  connected Adena address with the creator field of `GetToken`. The
  realm re-checks on-chain, so a wrong UI offer fails safely.
- `SetImage` is a `doContract` call with no send. Suggested budget:
  gas-wanted 10000000, gas-fee 10000ugnot (the call is small: one
  `GetToken` parse + one map store).
- Image hosting: the site needs an upload endpoint first. The Tavern
  Market project already has the pattern (`frontend/api/upload.js`
  storing to a public Vercel Blob store and returning `{url}`) — reuse
  it here; Blob URLs pass this realm's validation.
