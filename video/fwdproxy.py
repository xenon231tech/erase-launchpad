#!/usr/bin/env python3
"""Local forward proxy for headless Chromium (127.0.0.1:8899).

Chromium's CONNECT to the VM egress proxy fails directly, while curl works.
This proxy accepts Chromium's unauthenticated CONNECT, re-issues it to the
egress proxy with Basic auth, then relays bytes both ways. Also forwards
plain absolute-URI HTTP requests. No logging of bodies; only host:port.
"""
import base64
import os
import socket
import threading
import urllib.parse

LISTEN = ("127.0.0.1", 8899)

_up = urllib.parse.urlparse(os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or "")
EGRESS_HOST = _up.hostname or "hatch-egress-proxy"
EGRESS_PORT = _up.port or 3128
_auth = ""
if _up.username:
    _auth = "Basic " + base64.b64encode(
        f"{urllib.parse.unquote(_up.username)}:{urllib.parse.unquote(_up.password or '')}".encode()
    ).decode()


def relay(a, b):
    try:
        while True:
            data = a.recv(65536)
            if not data:
                break
            b.sendall(data)
    except OSError:
        pass
    finally:
        try:
            b.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def handle(client):
    try:
        req = b""
        while b"\r\n\r\n" not in req:
            chunk = client.recv(4096)
            if not chunk:
                return
            req += chunk
            if len(req) > 65536:
                return
        head, _, rest = req.partition(b"\r\n\r\n")
        lines = head.decode("iso-8859-1").split("\r\n")
        method, target, _ver = lines[0].split(" ", 2)
        if method.upper() == "CONNECT":
            host, _, port = target.rpartition(":")
            port = int(port or 443)
            upstream = socket.create_connection((EGRESS_HOST, EGRESS_PORT), timeout=30)
            upstream.sendall(
                f"CONNECT {host}:{port} HTTP/1.1\r\n"
                f"Host: {host}:{port}\r\n"
                f"Proxy-Authorization: {_auth}\r\n"
                "Proxy-Connection: keep-alive\r\n\r\n".encode()
            )
            resp = b""
            while b"\r\n\r\n" not in resp:
                chunk = upstream.recv(4096)
                if not chunk:
                    client.close()
                    upstream.close()
                    return
                resp += chunk
            if b" 200 " not in resp.split(b"\r\n", 1)[0]:
                client.sendall(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
                client.close()
                upstream.close()
                return
            client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            if rest:
                upstream.sendall(rest)
            t1 = threading.Thread(target=relay, args=(client, upstream), daemon=True)
            t2 = threading.Thread(target=relay, args=(upstream, client), daemon=True)
            t1.start()
            t2.start()
            t1.join()
            t2.join()
        else:
            # Absolute-URI HTTP request: forward as-is to the egress proxy.
            upstream = socket.create_connection((EGRESS_HOST, EGRESS_PORT), timeout=30)
            out = lines[0] + "\r\n"
            for ln in lines[1:]:
                if ln.lower().startswith("proxy-authorization:"):
                    continue
                out += ln + "\r\n"
            out += f"Proxy-Authorization: {_auth}\r\n\r\n"
            upstream.sendall(out.encode("iso-8859-1") + rest)
            t1 = threading.Thread(target=relay, args=(upstream, client), daemon=True)
            t1.start()
            t1.join()
    except Exception:
        pass
    finally:
        try:
            client.close()
        except OSError:
            pass


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(LISTEN)
    srv.listen(50)
    print(f"forward proxy on {LISTEN[0]}:{LISTEN[1]} -> {EGRESS_HOST}:{EGRESS_PORT}", flush=True)
    while True:
        client, _ = srv.accept()
        threading.Thread(target=handle, args=(client,), daemon=True).start()


if __name__ == "__main__":
    main()
