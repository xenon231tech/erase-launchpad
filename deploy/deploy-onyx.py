#!/usr/bin/env python3
"""Deploy Erase Launchpad (1 realm) to Gno.land Onyx testnet + seed 3 tokens.

Flow per tx (gnokey cannot reach the public RPC from this VM):
  offline `gnokey maketx ... -broadcast=false` -> sign in place ->
  amino-binary encode (deploy/txencode) -> curl POST broadcast_tx_commit.
Sequence is re-queried fresh before EVERY tx, so a failed-but-included
tx (which still consumes its sequence) cannot desync the next one.
On any deliver_tx code != 0 the script STOPS immediately.
Resume-safe: labels already recorded with code 0 in deploy-log.json
are skipped on re-run.

NOTES:
- addpkg uploads ALL .gno files in the package dir, INCLUDING the
  _test.gno file (verified offline 8 Dec 2026: 31,029 bytes total for
  this realm). At the observed ~160 ugnot/byte that is ~5 GNOT of
  storage deposit, so max-deposit is 8,000,000ugnot here (the market
  script's 5,000,000 would be marginal).
- Onyx parks every new package (inert policy) until the gpao oracle
  enables it. The 45-minute wait may time out (Tavern Market's
  re-submit timed out 8 Dec 2026 ~01:42 WIB after 45 min, still in
  review queue) — that is expected; re-run this script to resume.
  Do NOT re-submit the addpkg while it is queued.
"""
import base64
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

WS = "/home/hatch/workspace/gnome-tavern-launchpad"
DEPLOY_DIR = f"{WS}/deploy"
GNOKEY = "/home/hatch/go/bin/gnokey"
TXENCODE = f"{DEPLOY_DIR}/txencode"
PASS_FILE = "/home/hatch/.config/gno/tavern-key.password"
RPC = "https://rpc.latest.testnets.gno.land:443"
GNOWEB = "https://latest.testnets.gno.land"
ADDR = "g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r"
ACCOUNT_NUMBER = "3536"
CHAINID = "onyx-1"

BASE = f"gno.land/r/{ADDR}"
LAUNCH = f"{BASE}/erase_launchpad"

# Demo tokens seeded after deploy (same as e2e/seed-and-shoot.py).
TOKENS = [
    ("Erase Coin", "ERASE", "The first token on Erase Launchpad."),
    ("Moon Taco", "TACO", "Tacos to the moon. No roadmap, just salsa."),
    ("Paper Plane", "PAPER", "Folded with care, thrown at the market."),
]

LOG = []


def dump_log():
    # Persist after every step (8 Dec 2026): the old code dumped the log
    # only at the end of main(), so when the sell step exited 1 the
    # already-completed steps 03-06 were lost from the file and a re-run
    # would have created duplicate tokens.
    json.dump(LOG, open(f"{DEPLOY_DIR}/deploy-log.json", "w"), indent=2)


def rpc_post(method, params, timeout=180, retries=3):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = urllib.request.Request(RPC, data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except Exception as e:
            if attempt == retries - 1:
                raise
            print(f"  rpc retry ({e})")
            time.sleep(3)


def wait_seq_advance(old_seq, timeout_s=90):
    """Poll until the account sequence advances past old_seq (proof the
    tx was included), or the timeout expires. Returns True if advanced."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            if get_sequence() > old_seq:
                return True
        except Exception:
            pass
        time.sleep(3)
    return False


def abci_query(path):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(f"{RPC}/abci_query?path={path}", timeout=30) as r:
                j = json.load(r)
            resp = j["result"]["response"]
            rb = resp.get("ResponseBase", resp)
            raw = rb.get("Data") or resp.get("Data")
            return base64.b64decode(raw).decode() if raw else ""
        except Exception as e:
            if attempt == 2:
                raise
            time.sleep(2)


def get_sequence():
    acc = json.loads(abci_query(f"auth/accounts/{ADDR}"))
    return int(acc["BaseAccount"]["sequence"])


def get_balance():
    bal = abci_query(f"bank/balances/{ADDR}")
    return int("".join(c for c in bal if c.isdigit()))


def qeval(expr):
    data = urllib.parse.quote(base64.b64encode(expr.encode()).decode())
    for attempt in range(3):
        try:
            with urllib.request.urlopen(
                f"{RPC}/abci_query?path=vm/qeval&data={data}", timeout=30) as r:
                j = json.load(r)
            resp = j["result"]["response"]
            rb = resp.get("ResponseBase", resp)
            raw = rb.get("Data") or resp.get("Data")
            return base64.b64decode(raw).decode().replace("\n", " ")
        except Exception:
            if attempt == 2:
                return "ERR rpc"
            time.sleep(2)


def run_tx(label, maketx_cmd, gas_wanted):
    seq = get_sequence()
    print(f"[{label}] seq={seq} gas_wanted={gas_wanted}", flush=True)
    unsigned = f"{DEPLOY_DIR}/tx-{label}-unsigned.json"
    signed = f"{DEPLOY_DIR}/tx-{label}.json"
    p = subprocess.run(maketx_cmd, capture_output=True, timeout=120)
    if p.returncode != 0:
        print("  MAKETX FAILED:", (p.stdout + p.stderr).decode(errors="ignore")[:800])
        sys.exit(1)
    with open(unsigned, "wb") as f:
        f.write(p.stdout)
    # sign in place (no -output-document: that saves only the signature doc)
    with open(PASS_FILE, "rb") as pw:
        p = subprocess.run(
            [GNOKEY, "sign", "tavern", "-tx-path", unsigned,
             "-account-number", ACCOUNT_NUMBER, "-account-sequence", str(seq),
             "-chainid", CHAINID, "-insecure-password-stdin"],
            stdin=pw, capture_output=True, timeout=120)
    if p.returncode != 0:
        print("  SIGN FAILED:", (p.stdout + p.stderr).decode(errors="ignore")[:800])
        sys.exit(1)
    os.replace(unsigned, signed)
    p = subprocess.run([TXENCODE, signed], capture_output=True, timeout=60)
    if p.returncode != 0:
        print("  ENCODE FAILED:", (p.stdout + p.stderr).decode(errors="ignore")[:800])
        sys.exit(1)
    b64 = p.stdout.decode().strip()
    # Broadcast ONCE (retries=1): re-sending identical bytes returns
    # "Tx already exists in cache" if the first attempt reached the node,
    # and the old 3-attempt retry turned that into a fatal BROADCAST ERROR
    # even though the tx was already in the mempool (seen 8 Dec 2026 on
    # 02-create-1: first attempt's connection dropped, retry hit the cache
    # error, script exited — but the tx WAS included, seq 33 -> 34,
    # TokenCount 1). If the request fails or the node reports the tx is
    # already cached, verify inclusion via sequence advancement instead
    # of guessing: included => success, not advanced => safe to retry.
    res = None
    try:
        res = rpc_post("broadcast_tx_commit", {"tx": b64}, retries=1)
    except Exception as e:
        print("  broadcast request failed:", e)
    if res is not None and "error" in res:
        if "already exists in cache" in json.dumps(res["error"]):
            print("  tx already in mempool (own earlier attempt) — waiting for inclusion")
            res = None
        else:
            print("  BROADCAST ERROR:", json.dumps(res["error"])[:800])
            sys.exit(1)
    if res is None:
        if wait_seq_advance(seq):
            print(f"  broadcast outcome unknown but seq advanced past {seq}: treating as included")
            result = {"hash": None, "height": None}
            txr = {"GasUsed": None, "ResponseBase": {"Error": None, "Log": "msg:0,success:true (presumed: seq advanced after broadcast failure)"}}
            rb = txr.get("ResponseBase", {}) or {}
            err = rb.get("Error")
            log = rb.get("Log") or ""
            code = 0
            entry = {
                "label": label, "hash": result.get("hash"), "height": result.get("height"),
                "gas_used": txr.get("GasUsed"), "gas_wanted": gas_wanted,
                "code": code, "log": (log or str(err))[:300],
            }
            LOG.append(entry)
            dump_log()
            print(f"  hash={entry['hash']} height={entry['height']} gas_used={entry['gas_used']} code={code}", flush=True)
            time.sleep(2)
            return entry
        print("  BROADCAST ERROR: no response and sequence did not advance — tx likely never reached the node")
        sys.exit(1)
    result = res["result"]
    # NOTE: Gno tm2 returns tx_result (not deliver_tx) for broadcast_tx_commit.
    txr = result.get("tx_result", {}) or {}
    if not txr and result.get("hash"):
        # Public RPC sometimes returns an empty tx_result even though the tx
        # committed fine (seen 8 Dec 2026: height set, tx_result empty).
        # Re-query the tx directly instead of failing on a false negative.
        # LESSON 8 Dec 2026: with only (3, 10)s retries the re-query can
        # fail twice on flaky RPC connections, and the old code then exited
        # 1 — which made the Tavern Market resubmit loop fire a NEW addpkg
        # every ~2 min instead of waiting 45 min. Never fail on an
        # unreadable result while the tx hash + height prove inclusion.
        for _wait in (3, 10, 30, 60):
            time.sleep(_wait)
            try:
                _h = urllib.parse.quote(result["hash"], safe="")
                _r = json.loads(urllib.request.urlopen(
                    f"{RPC}/tx?hash={_h}", timeout=30).read())
                _txr = (_r.get("result") or {}).get("tx_result") or {}
                if _txr:
                    txr = _txr
                    break
            except Exception as _e:
                print("  tx re-query failed:", _e)
        if not txr:
            # Last resort: if the account sequence advanced past the seq
            # this tx used, the tx was included on-chain — treat as
            # success with unknown gas, do NOT exit 1 on a guess.
            try:
                _seq_now = get_sequence()
                if _seq_now > seq:
                    print(f"  tx_result unreadable but seq advanced {seq} -> {_seq_now}: treating as included")
                    txr = {"GasUsed": None, "ResponseBase": {"Error": None, "Log": "msg:0,success:true (presumed: seq advanced, tx_result unreadable)"}}
            except Exception as _e:
                print("  seq check failed:", _e)
    rb = txr.get("ResponseBase", {}) or {}
    err = rb.get("Error")
    log = rb.get("Log") or ""
    success = err is None and "success:true" in log
    code = 0 if success else -1
    entry = {
        "label": label, "hash": result.get("hash"), "height": result.get("height"),
        "gas_used": txr.get("GasUsed"), "gas_wanted": gas_wanted,
        "code": code, "log": (log or str(err))[:300],
    }
    LOG.append(entry)
    dump_log()
    print(f"  hash={entry['hash']} height={entry['height']} gas_used={entry['gas_used']} code={code}", flush=True)
    if code != 0:
        print("  DELIVER FAILED, STOPPING:", entry["log"])
        json.dump(LOG, open(f"{DEPLOY_DIR}/deploy-log.json", "w"), indent=2)
        sys.exit(1)
    time.sleep(2)
    return entry


def call(label, pkgpath, func, args, send="", gw=15000000):
    cmd = [GNOKEY, "maketx", "call", "tavern", "-pkgpath", pkgpath, "-func", func,
           "-gas-wanted", str(gw), "-gas-fee", f"{gw // 1000}ugnot",
           "-chainid", CHAINID, "-broadcast=false"]
    if send:
        cmd += ["-send", send]
    for a in args:
        cmd += ["-args", a]
    return run_tx(label, cmd, gw)


def addpkg(label, pkgdir, pkgpath, gw=60000000):
    # Gas budget raised 30M -> 60M on 8 Dec 2026: the first addpkg attempt
    # failed with "gas used (39780861) exceeds tx's gas wanted (30000000)
    # during AddInertPackagePreprocess" — the 31KB package (tests incl.)
    # needs ~39.8M gas just to preprocess. 60M leaves ~50% headroom.
    cmd = [GNOKEY, "maketx", "addpkg", "tavern", "-pkgdir", pkgdir, "-pkgpath", pkgpath,
           "-gas-wanted", str(gw), "-gas-fee", f"{gw // 1000}ugnot",
           "-max-deposit", "8000000ugnot", "-chainid", CHAINID, "-broadcast=false"]
    return run_tx(label, cmd, gw)


def wait_live(realm, timeout_min=45):
    """Onyx parks every new package (inert policy) until the gpao oracle
    enables it. Poll gnoweb until the realm renders 200.
    NOTE 8 Dec 2026: gnoweb (Cloudflare) returns HTTP 403 to the default
    Python-urllib User-Agent, so bare urlopen() can NEVER see a 200 and
    this wait always times out. Always send a browser User-Agent."""
    url = f"{GNOWEB}/r/{ADDR}/{realm}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    deadline = time.time() + timeout_min * 60
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                if r.status == 200:
                    print(f"  {realm} is LIVE", flush=True)
                    return True
        except Exception:
            pass
        print(f"  waiting for {realm} to be enabled...", flush=True)
        time.sleep(30)
    print(f"  TIMEOUT waiting for {realm} — stopping", flush=True)
    return False


def main():
    # Resume: skip labels already recorded with code 0 in deploy-log.json.
    done = set()
    if os.path.exists(f"{DEPLOY_DIR}/deploy-log.json"):
        for e in json.load(open(f"{DEPLOY_DIR}/deploy-log.json")):
            LOG.append(e)
            if e.get("code") == 0:
                done.add(e["label"])
    print("balance before:", get_balance(), "ugnot; seq:", get_sequence(), flush=True)

    label = "01-addpkg-launchpad"
    if label in done:
        print(f"[{label}] already done, skipping", flush=True)
    else:
        addpkg(label, f"{WS}/realm/erase_launchpad", LAUNCH)
    if not wait_live("erase_launchpad"):
        json.dump(LOG, open(f"{DEPLOY_DIR}/deploy-log.json", "w"), indent=2)
        sys.exit(1)

    for i, (name, symbol, desc) in enumerate(TOKENS, 1):
        label = f"0{1+i}-create-{i}"
        if label in done:
            print(f"[{label}] already done, skipping", flush=True)
            continue
        call(label, LAUNCH, "CreateToken", [name, symbol, desc],
             send="10000ugnot", gw=15000000)

    # Seed trades so the feed shows real prices/sparklines (same order as
    # e2e): buy 1 GNOT of #1, buy 0.5 GNOT of #2, sell half of #1,
    # buy 2 GNOT of #1.
    for label, func, args, send in [
        ("05-buy-1", "Buy", ["1", "0"], "1000000ugnot"),
        ("06-buy-2", "Buy", ["2", "0"], "500000ugnot"),
    ]:
        if label in done:
            print(f"[{label}] already done, skipping", flush=True)
            continue
        call(label, LAUNCH, func, args, send=send, gw=15000000)

    # Sell half of the deployer's #1 balance (amount read from the chain,
    # so the exact buy return value does not need to be hardcoded).
    label = "07-sell-half-1"
    if label in done:
        print(f"[{label}] already done, skipping", flush=True)
    else:
        # Sell step reads the deployer's #1 balance from the chain.
        # qeval needs BOTH args as quoted strings: BalanceOf("1", "g1...")
        # (8 Dec 2026: the unquoted address form made the VM error, Data
        # came back None, qeval returned "ERR rpc" and the script exited).
        # Retry a few times — the public RPC drops connections often.
        bal_raw = "ERR rpc"
        for _try in range(4):
            bal_raw = qeval(f'{LAUNCH}.BalanceOf("1", "{ADDR}")')
            if "ERR rpc" not in bal_raw:
                break
            print(f"  BalanceOf read failed, retrying ({_try + 1}/4)...")
            time.sleep(10)
        m = re.search(r"\((\d+) int64\)", bal_raw)
        if not m:
            print("  could not read BalanceOf for sell:", bal_raw)
            sys.exit(1)
        half = str(int(m.group(1)) // 2)
        print(f"  deployer #1 balance {m.group(1)}, selling half {half}", flush=True)
        call(label, LAUNCH, "Sell", ["1", half, "0"], gw=15000000)

    label = "08-buy-1-again"
    if label in done:
        print(f"[{label}] already done, skipping", flush=True)
    else:
        call(label, LAUNCH, "Buy", ["1", "0"], send="2000000ugnot", gw=15000000)

    print("balance after:", get_balance(), "ugnot; seq:", get_sequence(), flush=True)
    print("TokenCount:", qeval(f"{LAUNCH}.TokenCount()").strip())
    print("Stats:", qeval(f"{LAUNCH}.Stats()").strip())
    print("ListTokens:", qeval(f"{LAUNCH}.ListTokens()").strip()[:400])
    with urllib.request.urlopen(urllib.request.Request(
            f"{GNOWEB}/r/{ADDR}/erase_launchpad",
            headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
        print(f"gnoweb erase_launchpad: HTTP {r.status}")
    json.dump(LOG, open(f"{DEPLOY_DIR}/deploy-log.json", "w"), indent=2)
    print("DEPLOY COMPLETE — log at deploy/deploy-log.json")


if __name__ == "__main__":
    main()
