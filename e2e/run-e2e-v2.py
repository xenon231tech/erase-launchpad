#!/usr/bin/env python3
"""Erase Launchpad v2 — local gnodev e2e.

Same flow as the v1 e2e, plus the v2 features: token images
(CreateToken imageURL, SetImage/ClearImage, creator-only) and
the RecentTrades history (buy/sell events, newest first).

Creates 3 tokens, buys and sells against the bonding curve (verifying
EXACT balances and the 1% fee split), claims creator fees, and checks
the final on-chain state. Also measures gas per call so the frontend
budgets are real, not guessed.

Usage:
  1. Keys must exist (once):
       printf 'test1234\\ntest1234\\n' | gnokey add mkt-e2e-seller \\
         --insecure-password-stdin --nobackup
       printf 'test1234\\ntest1234\\n' | gnokey add mkt-e2e-buyer \\
         --insecure-password-stdin --nobackup
  2. Run from ~/workspace/gnome-tavern-launchpad:
       python3 e2e/run-e2e.py
  It starts gnodev itself (premining both e2e keys with 1,000,000
  GNOT), runs the calls, prints PASS/FAIL per check, and stops
  gnodev at the end.
"""
import base64
import json
import re
import subprocess
import time
import urllib.parse
import urllib.request

WS = "/home/hatch/workspace/gnome-tavern-launchpad"
SELLER_KEY = "mkt-e2e-seller"
SELLER_ADDR = "g12flcwunuc2epwg6377esdamvj756wlgeu038nw"
BUYER_KEY = "mkt-e2e-buyer"
BUYER_ADDR = "g1vwsumkn0ztg2t7kuxhwu2vy38ce2k0fznn5xm3"
KEY_PASS = "test1234"
RPC = "http://127.0.0.1:26657"
BASE = "gno.land/r/g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r"
LAUNCH = f"{BASE}/erase_launchpad_v2"

TOKENS = [
    ("Erase Coin", "ERASE", "The first token on Erase Launchpad.",
     "https://example.com/erase.png"),
    ("Moon Taco", "TACO", "Tacos to the moon. No roadmap, just salsa.", ""),
    ("Paper Plane", "PAPER", "Folded with care, thrown at the market.", ""),
]


def qeval(expr):
    data = urllib.parse.quote(base64.b64encode(expr.encode()).decode())
    for _ in range(5):
        try:
            with urllib.request.urlopen(
                f"{RPC}/abci_query?path=vm/qeval&data={data}", timeout=30
            ) as r:
                j = json.load(r)
            resp = j["result"]["response"]
            if resp.get("ResponseBase", {}).get("Error"):
                return "ERR " + (resp["ResponseBase"].get("Log", "") or "")[:200]
            raw = resp["ResponseBase"]["Data"] if "ResponseBase" in resp else resp.get("Data")
            return base64.b64decode(raw).decode()
        except Exception:
            time.sleep(2)
    return "ERR rpc"


def bank_balance(addr):
    for _ in range(5):
        try:
            with urllib.request.urlopen(
                f"{RPC}/abci_query?path=bank/balances/{addr}", timeout=30
            ) as r:
                j = json.load(r)
            raw = j["result"]["response"]["ResponseBase"]["Data"]
            return base64.b64decode(raw).decode()
        except Exception:
            time.sleep(2)
    return "ERR rpc"


def ugnot_balance(addr):
    m = re.search(r"(\d+)ugnot", bank_balance(addr))
    return int(m.group(1)) if m else 0


def ints(s):
    return [int(m) for m in re.findall(r"(-?\d+) int64", s)]


def strs(s):
    return re.findall(r'"([^"]*)"', s)


def tx_gas_used(tx_hash_b64):
    h = urllib.parse.quote(tx_hash_b64, safe="")
    for _ in range(5):
        try:
            with urllib.request.urlopen(f"{RPC}/tx?hash={h}", timeout=30) as r:
                j = json.load(r)
            return int(j["result"]["tx_result"]["GasUsed"])
        except Exception:
            time.sleep(2)
    return None


def call(pkgpath, func, args, send="", key_addr=SELLER_ADDR,
         gas_wanted=15000000, gas_fee=15000):
    cmd = [
        "/home/hatch/go/bin/gnokey", "maketx", "call",
        "-pkgpath", pkgpath, "-func", func,
        "-gas-fee", f"{gas_fee}ugnot", "-gas-wanted", str(gas_wanted),
        "-send", send, "-chainid", "dev",
        "-remote", RPC, "-insecure-password-stdin", key_addr,
    ]
    for a in args:
        cmd += ["-args", a]
    p = subprocess.run(cmd, input=(KEY_PASS + "\n").encode(),
                       capture_output=True, timeout=120)
    out = (p.stdout + p.stderr).decode(errors="ignore")
    # maketx prints "GAS USED:   <n>" and "TOTAL TX COST:  <n>ugnot"
    # (the cost line is omitted when there is no storage fee, in
    # which case the total cost is just the gas fee).
    gas = None
    m = re.search(r"GAS USED:\s+(\d+)", out)
    if m:
        gas = int(m.group(1))
    cost = None
    m = re.search(r"TOTAL TX COST:\s+(\d+)ugnot", out)
    if m:
        cost = int(m.group(1))
    else:
        cost = gas_fee
    return p.returncode, out, gas, cost


def first_int(out):
    m = re.search(r"\((-?\d+) int64\)", out)
    return int(m.group(1)) if m else None


def first_str(out):
    # Return values print as ("1" string).
    m = re.search(r'\("([^"]*)" string\)', out)
    return m.group(1) if m else None


def unqeval(s):
    # qeval renders a returned string as ("..." string) with Go-style
    # escapes; strip the wrapper and unescape newlines.
    if s.startswith('("') and s.endswith('" string)'):
        s = s[2:-len('" string)')]
    return s.replace("\\n", "\n").replace('\\"', '"')


def check(name, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'} {name}: got {got}, want {want}")
    return ok


def main():
    print(f"seller {SELLER_ADDR}\nbuyer  {BUYER_ADDR}")
    gnodev = subprocess.Popen(
        ["/home/hatch/go/bin/gnodev", "./realm/erase_launchpad_v2",
         "-add-account", f"{SELLER_ADDR}=1000000000000ugnot",
         "-add-account", f"{BUYER_ADDR}=1000000000000ugnot"],
        cwd=WS, stdout=open("/tmp/e2e-lp-v2-gnodev.log", "w"),
        stderr=subprocess.STDOUT, env={
            "PATH": "/home/hatch/go/bin:/home/hatch/go1.25/bin:/usr/local/bin:/usr/bin:/bin",
            "HOME": "/home/hatch"})
    gas_used = {}
    try:
        for _ in range(30):
            try:
                with urllib.request.urlopen(f"{RPC}/status", timeout=5) as r:
                    if json.load(r)["result"]["sync_info"]["latest_block_height"] >= "1":
                        break
            except Exception:
                time.sleep(2)
        else:
            print("FAIL gnodev did not come up; see /tmp/e2e-lp-v2-gnodev.log")
            return 1
        print("gnodev up")
        ok = True

        # 0. Identities (deployer = gnodev's own account).
        print("== identities ==")
        print("   keeper:", strs(qeval(f"{LAUNCH}.Keeper()")))
        print("   token count:", ints(qeval(f"{LAUNCH}.TokenCount()")))
        ok &= check("token count starts at 0",
                    ints(qeval(f"{LAUNCH}.TokenCount()")), [0])

        # 1. Create 3 tokens as the seller (0.01 GNOT each).
        print("== create 3 ==")
        for i, (name, symbol, desc, image) in enumerate(TOKENS, 1):
            rc, out, gas, _cost = call(LAUNCH, "CreateToken",
                                [name, symbol, desc, image],
                                send="10000ugnot",
                                gas_wanted=30000000, gas_fee=30000)
            ok &= check(f"create #{i} rc", rc, 0)
            ok &= check(f"create #{i} token id", first_str(out), str(i))
            gas_used[f"create#{i}"] = gas
        ok &= check("token count", ints(qeval(f"{LAUNCH}.TokenCount()")), [3])
        ok &= check("token #1 initial price (30000 micro-ugnot)",
                    ints(qeval(f'{LAUNCH}.Price("1")')), [30000])
        ok &= check("token #1 initial market cap (30 GNOT)",
                    ints(qeval(f'{LAUNCH}.MarketCap("1")')), [30000000])
        ok &= check("platform fees after 3 creations (30,000)",
                    ints(qeval(f"{LAUNCH}.PlatformFees()")), [30000])

        # 1b. Token images (v2): field 15 of GetToken, creator-only
        # SetImage/ClearImage. (GetToken is qeval-wrapped, so unqeval
        # first — the raw wrapper would pollute the last field.)
        print("== token images ==")
        ok &= check("GetToken #1 image (field 15)",
                    unqeval(qeval(f'{LAUNCH}.GetToken("1")')).split("|")[15],
                    "https://example.com/erase.png")
        ok &= check("GetToken #2 image empty",
                    unqeval(qeval(f'{LAUNCH}.GetToken("2")')).split("|")[15], "")
        rc, out, gas, _cost = call(LAUNCH, "SetImage", ["1", "https://cdn.example.com/erase.webp"],
                       gas_wanted=15000000, gas_fee=15000)
        ok &= check("SetImage by creator rc", rc, 0)
        ok &= check("GetToken #1 image after SetImage",
                    unqeval(qeval(f'{LAUNCH}.GetToken("1")')).split("|")[15],
                    "https://cdn.example.com/erase.webp")
        rc, out, gas, _cost = call(LAUNCH, "SetImage", ["1", "https://example.com/evil.png"],
                       key_addr=BUYER_ADDR, gas_wanted=15000000, gas_fee=15000)
        ok &= check("SetImage by non-creator fails", rc != 0, True)
        ok &= check("GetToken #1 image unchanged after failed SetImage",
                    unqeval(qeval(f'{LAUNCH}.GetToken("1")')).split("|")[15],
                    "https://cdn.example.com/erase.webp")
        rc, out, gas, _cost = call(LAUNCH, "ClearImage", ["1"],
                       gas_wanted=15000000, gas_fee=15000)
        ok &= check("ClearImage by creator rc", rc, 0)
        ok &= check("GetToken #1 image empty after ClearImage",
                    unqeval(qeval(f'{LAUNCH}.GetToken("1")')).split("|")[15], "")

        # 2. Buyer buys 1 GNOT of #1 and 0.5 GNOT of #2.
        print("== buys ==")
        rc, out, gas, _cost = call(LAUNCH, "Buy", ["1", "0"], send="1000000ugnot",
                       key_addr=BUYER_ADDR, gas_wanted=30000000, gas_fee=30000)
        ok &= check("buy #1 rc", rc, 0)
        ok &= check("buy #1 tokens out", first_int(out), 31945788)
        gas_used["buy"] = gas
        rc, out, gas, _cost = call(LAUNCH, "Buy", ["2", "0"], send="500000ugnot",
                       key_addr=BUYER_ADDR, gas_wanted=30000000, gas_fee=30000)
        ok &= check("buy #2 rc", rc, 0)
        ok &= check("buy #2 tokens out", first_int(out), 16232169)
        ok &= check("buyer balance #1",
                    ints(qeval(f'{LAUNCH}.BalanceOf("1", "{BUYER_ADDR}")')), [31945788])
        ok &= check("buyer balance #2",
                    ints(qeval(f'{LAUNCH}.BalanceOf("2", "{BUYER_ADDR}")')), [16232169])
        ok &= check("token #1 price after buy",
                    ints(qeval(f'{LAUNCH}.Price("1")')), [32012])
        ok &= check("token #1 creator fees after buy (5,000)",
                    ints(qeval(f'{LAUNCH}.CreatorFees("1")')), [5000])

        # 3. Buyer sells half of #1 (exact: gross 503,034, fee 5,030,
        #    net 498,004).
        print("== sell half of #1 ==")
        seller_before = ugnot_balance(SELLER_ADDR)
        buyer_before = ugnot_balance(BUYER_ADDR)
        rc, out, gas, _cost = call(LAUNCH, "Sell", ["1", "15972894", "0"],
                       key_addr=BUYER_ADDR, gas_wanted=30000000, gas_fee=30000)
        ok &= check("sell rc", rc, 0)
        ok &= check("sell net out", first_int(out), 498004)
        gas_used["sell"] = gas
        ok &= check("buyer balance #1 after sell",
                    ints(qeval(f'{LAUNCH}.BalanceOf("1", "{BUYER_ADDR}")')), [15972894])
        ok &= check("token #1 creator fees after sell (7,515)",
                    ints(qeval(f'{LAUNCH}.CreatorFees("1")')), [7515])

        # 4. Seller (creator of #1) claims creator fees: exactly 7,515.
        #    The seller's balance moves by (claim - total tx cost),
        #    because the claim tx itself costs gas + storage.
        print("== claim creator fees #1 ==")
        creator_before = ugnot_balance(SELLER_ADDR)
        rc, out, gas, claim_cost = call(LAUNCH, "ClaimCreatorFees", ["1"],
                       gas_wanted=15000000, gas_fee=15000)
        ok &= check("claim rc", rc, 0)
        ok &= check("claim amount", first_int(out), 7515)
        ok &= check("seller delta (+7,515 - tx cost)",
                    ugnot_balance(SELLER_ADDR) - creator_before, 7515 - claim_cost)
        ok &= check("creator fees #1 now 0",
                    ints(qeval(f'{LAUNCH}.CreatorFees("1")')), [0])
        gas_used["claim"] = gas

        # 5. Quotes match the real trades.
        print("== quotes ==")
        q = ints(qeval(f'{LAUNCH}.QuoteBuy("1", 1000000)'))
        ok &= check("QuoteBuy #1 1 GNOT tokens", q[0], 30949197)
        ok &= check("QuoteBuy #1 1 GNOT fee", q[1], 10000)
        q = ints(qeval(f'{LAUNCH}.QuoteSell("1", 1000)'))
        ok &= check("QuoteSell #1 1000 tokens gross", q[0], 30)
        ok &= check("QuoteSell #1 1000 tokens net", q[2], 30)

        # 6. Final state.
        print("== final state ==")
        ok &= check("stats (tokens, trades, volume, fees)",
                    ints(qeval(f"{LAUNCH}.Stats()")), [3, 3, 2003034, 50030])
        lines = unqeval(qeval(f"{LAUNCH}.ListTokens()")).strip().split("\n")
        ok &= check("ListTokens lines", len(lines), 3)
        ok &= check("ListTokens newest first (#3)",
                    lines[0].split("|")[0], "3")
        ok &= check("GetToken #2 symbol",
                    qeval(f'{LAUNCH}.GetToken("2")').split("|")[2], "TACO")
        ok &= check("token #1 price history points",
                    len(qeval(f'{LAUNCH}.GetToken("1")').split("|")[14].split(",")), 3)

        # RecentTrades (v2): 3 events, newest first — sell #1, buy #2,
        # buy #1. Fields: trader|tokenID|side|gnotAmount|tokenAmount|
        # priceMicro|height.
        print("== recent trades ==")
        rt = unqeval(qeval(f"{LAUNCH}.RecentTrades()")).strip().split("\n")
        ok &= check("RecentTrades lines", len(rt), 3)
        ok &= check("RecentTrades[0] is the sell",
                    rt[0].split("|")[1:6],
                    ["1", "sell", "503034", "15972894", "30981"])
        ok &= check("RecentTrades[1] is buy #2",
                    rt[1].split("|")[1:6],
                    ["2", "buy", "500000", "16232169", "30998"])
        ok &= check("RecentTrades[2] is buy #1",
                    rt[2].split("|")[1:6],
                    ["1", "buy", "1000000", "31945788", "32012"])
        ok &= check("RecentTrades[0] trader is buyer",
                    rt[0].split("|")[0], BUYER_ADDR)

        print("== gas used ==")
        for k, v in gas_used.items():
            print(f"  {k}: {v}")
        print("ALL PASS" if ok else "SOME CHECKS FAILED")
        return 0 if ok else 1
    finally:
        gnodev.terminate()
        try:
            gnodev.wait(timeout=10)
        except Exception:
            gnodev.kill()


if __name__ == "__main__":
    raise SystemExit(main())
