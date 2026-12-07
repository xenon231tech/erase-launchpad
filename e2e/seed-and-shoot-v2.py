#!/usr/bin/env python3
"""Seed a local gnodev with 3 Erase Launchpad v2 tokens (with real trades)
and take docs/ screenshots of the frontend against that live state.

Usage (from ~/workspace/gnome-tavern-launchpad):
    python3 e2e/seed-and-shoot-v2.py [--once]
Without --once it leaves gnodev + the HTTP server running until Ctrl-C.
"""
import subprocess
import sys
import time
import urllib.request
import json

WS = "/home/hatch/workspace/gnome-tavern-launchpad"
SELLER = "g12flcwunuc2epwg6377esdamvj756wlgeu038nw"
BUYER = "g1vwsumkn0ztg2t7kuxhwu2vy38ce2k0fznn5xm3"
RPC = "http://127.0.0.1:26657"
LAUNCH = "gno.land/r/g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r/erase_launchpad_v2"
CHROME = "/home/hatch/.cache/ms-playwright/chromium_headless_shell-1255/chrome-headless-shell-linux64/chrome-headless-shell"
HTTP_PORT = "8902"


def call(func, args, send="", key_addr=SELLER, gw=30000000):
    cmd = [
        "/home/hatch/go/bin/gnokey", "maketx", "call",
        "-pkgpath", LAUNCH, "-func", func,
        "-gas-fee", f"{gw // 1000}ugnot", "-gas-wanted", str(gw),
        "-send", send, "-chainid", "dev",
        "-remote", RPC, "-insecure-password-stdin", key_addr,
    ]
    for a in args:
        cmd += ["-args", a]
    p = subprocess.run(cmd, input=b"test1234\n", capture_output=True, timeout=120)
    if p.returncode != 0:
        print(f"CALL FAILED {func}:", (p.stdout + p.stderr).decode(errors="ignore")[:500])
        sys.exit(1)


def shoot(url, out, width, height):
    p = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu",
                        f"--window-size={width},{height}",
                        "--virtual-time-budget=15000",
                        f"--screenshot={out}", url],
                       capture_output=True, timeout=120)
    print(f"shot {out} ({width}x{height}) rc={p.returncode}")


def main():
    once = "--once" in sys.argv
    env = {"PATH": "/home/hatch/go/bin:/home/hatch/go1.25/bin:/usr/local/bin:/usr/bin:/bin",
           "HOME": "/home/hatch"}
    gnodev = subprocess.Popen(
        ["/home/hatch/go/bin/gnodev", "./realm/erase_launchpad_v2",
         "-add-account", f"{SELLER}=1000000000000ugnot",
         "-add-account", f"{BUYER}=1000000000000ugnot"],
        cwd=WS, stdout=open("/tmp/lp-v2-shoot-gnodev.log", "w"),
        stderr=subprocess.STDOUT, env=env)
    http = subprocess.Popen(
        ["python3", "-m", "http.server", HTTP_PORT, "--directory", f"{WS}/frontend"],
        stdout=open("/tmp/lp-v2-shoot-http.log", "w"), stderr=subprocess.STDOUT, env=env)
    try:
        for _ in range(30):
            try:
                with urllib.request.urlopen(f"{RPC}/status", timeout=5) as r:
                    if json.load(r)["result"]["sync_info"]["latest_block_height"] >= "1":
                        break
            except Exception:
                time.sleep(2)
        else:
            print("FAIL gnodev did not come up; see /tmp/lp-v2-shoot-gnodev.log")
            return 1
        print("seeding 3 tokens + trades...")
        call("CreateToken", ["Erase Coin", "ERASE", "The first token on Erase Launchpad.", "https://example.com/erase.png"], send="10000ugnot")
        call("CreateToken", ["Moon Taco", "TACO", "Tacos to the moon. No roadmap, just salsa.", ""], send="10000ugnot")
        call("CreateToken", ["Paper Plane", "PAPER", "Folded with care, thrown at the market.", ""], send="10000ugnot")
        call("Buy", ["1", "0"], send="1000000ugnot", key_addr=BUYER)
        call("Buy", ["2", "0"], send="500000ugnot", key_addr=BUYER)
        call("Sell", ["1", "15972894", "0"], key_addr=BUYER)
        call("Buy", ["1", "0"], send="2000000ugnot", key_addr=BUYER)
        call("Buy", ["3", "0"], send="250000ugnot", key_addr=BUYER)
        print("seeded")
        base = f"http://127.0.0.1:{HTTP_PORT}/?rpc={RPC}"
        shoot(base, f"{WS}/docs/browse-desktop-v2.png", 1440, 900)
        shoot(base, f"{WS}/docs/browse-mobile-v2.png", 390, 844)
        shoot(base + "&token=1", f"{WS}/docs/detail-desktop-v2.png", 1440, 900)
        print("screenshots done")
        if once:
            return 0
        print("servers left running (Ctrl-C to stop)")
        while True:
            time.sleep(60)
    finally:
        if once:
            gnodev.terminate()
            http.terminate()


if __name__ == "__main__":
    raise SystemExit(main())
