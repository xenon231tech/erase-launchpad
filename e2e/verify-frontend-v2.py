#!/usr/bin/env python3
"""Verify the repointed Erase Launchpad v2 frontend against a local gnodev.

Steps:
  1. Fresh gnodev (v2 realm, 0 tokens) + local HTTP server for frontend.
  2. Screenshot the EMPTY state (desktop + mobile) — the site must show
     "No tokens launched yet", 0 stats, no ticker/trending, no KNJ trace.
  3. Seed 3 tokens + real trades. Token #1 gets a real image served from
     a local self-signed HTTPS server (the realm requires https image
     URLs, and headless Chrome cannot reach the public internet, so the
     image is served locally with --ignore-certificate-errors).
  4. Screenshot browse (desktop + mobile), Activity (?view=activity),
     launch form (?view=launch), and the token modal (?token=1, desktop
     + mobile). Dump the detail DOM and confirm the <img> tile is present.
  5. Stop everything.

No live-chain transactions: everything runs against local gnodev.
Usage (from ~/workspace/gnome-tavern-launchpad):
    python3 e2e/verify-frontend-v2.py
Screenshots land in docs/verify-*-v2.png.
"""
import json
import os
import shutil
import ssl
import subprocess
import sys
import time
import urllib.request

WS = "/home/hatch/workspace/gnome-tavern-launchpad"
SELLER = "g12flcwunuc2epwg6377esdamvj756wlgeu038nw"
BUYER = "g1vwsumkn0ztg2t7kuxhwu2vy38ce2k0fznn5xm3"
RPC = "http://127.0.0.1:26657"
LAUNCH = "gno.land/r/g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r/erase_launchpad_v2"
CHROME = "/home/hatch/.cache/ms-playwright/chromium_headless_shell-1255/chrome-headless-shell-linux64/chrome-headless-shell"
HTTP_PORT = "8903"
IMG_PORT = "8443"
IMG_URL = f"https://127.0.0.1:{IMG_PORT}/logo.png"
CERT_DIR = "/tmp/lp-v2-verify-cert"
DOCS = f"{WS}/docs"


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
                        "--ignore-certificate-errors",
                        f"--window-size={width},{height}",
                        "--virtual-time-budget=15000",
                        f"--screenshot={out}", url],
                       capture_output=True, timeout=120)
    print(f"shot {out} ({width}x{height}) rc={p.returncode}")


def dump_dom(url):
    p = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu",
                        "--ignore-certificate-errors",
                        "--virtual-time-budget=12000",
                        "--dump-dom", url],
                       capture_output=True, timeout=120)
    return p.stdout.decode(errors="ignore")


def main():
    env = {"PATH": "/home/hatch/go/bin:/home/hatch/go1.25/bin:/usr/local/bin:/usr/bin:/bin",
           "HOME": "/home/hatch"}
    os.makedirs(CERT_DIR, exist_ok=True)
    # Self-signed cert for the local image server (CN + SAN for 127.0.0.1).
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048",
                    "-keyout", f"{CERT_DIR}/key.pem", "-out", f"{CERT_DIR}/cert.pem",
                    "-days", "1", "-nodes", "-subj", "/CN=127.0.0.1",
                    "-addext", "subjectAltName=IP:127.0.0.1"],
                   capture_output=True, timeout=60, check=True)
    www = f"{CERT_DIR}/www"
    os.makedirs(www, exist_ok=True)
    shutil.copy(f"{WS}/frontend/assets/logo.png", f"{www}/logo.png")

    # HTTPS image server (serves the token image for token #1).
    # NOTE: ssl.wrap_socket was removed in Python 3.12 — use SSLContext.
    img_server = subprocess.Popen(
        [sys.executable, "-c",
         "import http.server, ssl, functools, sys;"
         "h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=sys.argv[1]);"
         "s = http.server.HTTPServer(('127.0.0.1', int(sys.argv[2])), h);"
         "ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);"
         "ctx.load_cert_chain(sys.argv[3], sys.argv[4]);"
         "s.socket = ctx.wrap_socket(s.socket, server_side=True);"
         "s.serve_forever()",
         www, IMG_PORT, f"{CERT_DIR}/cert.pem", f"{CERT_DIR}/key.pem"],
        stdout=open("/tmp/lp-v2-verify-img.log", "w"), stderr=subprocess.STDOUT, env=env)

    gnodev = subprocess.Popen(
        ["/home/hatch/go/bin/gnodev", "./realm/erase_launchpad_v2",
         "-add-account", f"{SELLER}=1000000000000ugnot",
         "-add-account", f"{BUYER}=1000000000000ugnot"],
        cwd=WS, stdout=open("/tmp/lp-v2-verify-gnodev.log", "w"),
        stderr=subprocess.STDOUT, env=env)
    http = subprocess.Popen(
        ["python3", "-m", "http.server", HTTP_PORT, "--directory", f"{WS}/frontend"],
        stdout=open("/tmp/lp-v2-verify-http.log", "w"), stderr=subprocess.STDOUT, env=env)
    try:
        for _ in range(30):
            try:
                with urllib.request.urlopen(f"{RPC}/status", timeout=5) as r:
                    if json.load(r)["result"]["sync_info"]["latest_block_height"] >= "1":
                        break
            except Exception:
                time.sleep(2)
        else:
            print("FAIL gnodev did not come up; see /tmp/lp-v2-verify-gnodev.log")
            return 1
        base = f"http://127.0.0.1:{HTTP_PORT}/?rpc={RPC}"

        print("== empty state (0 tokens) ==")
        shoot(base, f"{DOCS}/verify-empty-desktop-v2.png", 1440, 900)
        shoot(base, f"{DOCS}/verify-empty-mobile-v2.png", 390, 844)

        print("seeding 3 tokens + trades (token #1 has a real image)...")
        call("CreateToken", ["Erase Coin", "ERASE", "The first token on Erase Launchpad.", IMG_URL], send="10000ugnot")
        call("CreateToken", ["Moon Taco", "TACO", "Tacos to the moon. No roadmap, just salsa.", ""], send="10000ugnot")
        call("CreateToken", ["Paper Plane", "PAPER", "Folded with care, thrown at the market.", ""], send="10000ugnot")
        call("Buy", ["1", "0"], send="1000000ugnot", key_addr=BUYER)
        call("Buy", ["2", "0"], send="500000ugnot", key_addr=BUYER)
        call("Sell", ["1", "15972894", "0"], key_addr=BUYER)
        call("Buy", ["1", "0"], send="2000000ugnot", key_addr=BUYER)
        call("Buy", ["3", "0"], send="250000ugnot", key_addr=BUYER)
        print("seeded")

        print("== seeded state ==")
        shoot(base, f"{DOCS}/verify-browse-desktop-v2.png", 1440, 900)
        shoot(base, f"{DOCS}/verify-browse-mobile-v2.png", 390, 844)
        shoot(base + "&view=activity", f"{DOCS}/verify-activity-desktop-v2.png", 1440, 900)
        shoot(base + "&view=launch", f"{DOCS}/verify-launch-desktop-v2.png", 1440, 900)
        shoot(base + "&token=1", f"{DOCS}/verify-detail-desktop-v2.png", 1440, 900)
        shoot(base + "&token=1", f"{DOCS}/verify-detail-mobile-v2.png", 390, 844)

        dom = dump_dom(base + "&token=1")
        has_img = IMG_URL in dom
        has_tile = "symbol-tile" in dom
        has_gradient = "linear-gradient" in dom
        print(f"detail DOM: image <img> src present: {has_img} | symbol-tile present: {has_tile} | gradient fallback present: {has_gradient}")
        if not has_img:
            print("WARN: image URL not found in detail DOM — the tile may have fallen back to gradient")
        print("screenshots done")
        return 0
    finally:
        gnodev.terminate()
        http.terminate()
        img_server.terminate()


if __name__ == "__main__":
    raise SystemExit(main())
