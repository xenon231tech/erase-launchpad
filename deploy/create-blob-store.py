#!/usr/bin/env python3
"""Create a public Vercel Blob store for Erase Launchpad token-image uploads
and connect it to the erase-launchpad project (materializes
BLOB_READ_WRITE_TOKEN as a production env var for the /api/upload
serverless function).

Same pattern as the Tavern Market store (deploy/create-blob-store.py
in gnome-tavern-market). Uses the same custom.vercel connection as
deploy-vercel.py.
"""
import json
import sys
import urllib.error
import urllib.request

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request, read_json_response

BASE = "https://api.vercel.com"
TEAM_ID = "team_tyAYJqnkNlm1Wn8MES9wYfHU"
PROJECT_ID = "prj_Cw5Do91XEFEc3qzQRFz9lVOQF1KS"
STORE_NAME = "erase-launchpad-images"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def req_json(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method)
    r.add_header("Accept", "application/json")
    if data is not None:
        r.add_header("Content-Type", "application/json")
    add_surrogate_to_request(r, "custom.vercel", allowed_hosts=["api.vercel.com"])
    try:
        with urllib.request.build_opener(NoRedirect()).open(r, timeout=120) as resp:
            return resp.status, read_json_response(resp)
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, "on", method, path)
        print(e.read().decode()[:2000])
        raise


# 1. List existing stores first (idempotent: reuse if the store already exists).
status, stores = req_json("GET", f"/v1/storage/stores?teamId={TEAM_ID}")
print("list stores: HTTP", status)
existing = None
for s in stores.get("stores", []):
    if s.get("name") == STORE_NAME:
        existing = s
        break
if existing:
    store_id = existing["id"]
    print("store already exists:", store_id)
else:
    status, store = req_json(
        "POST",
        f"/v1/storage/stores/blob?teamId={TEAM_ID}",
        {"name": STORE_NAME, "region": "iad1", "access": "public"},
    )
    print("create store: HTTP", status)
    print(json.dumps(store, indent=2)[:1500])
    store_id = store.get("store", store).get("id")
    if not store_id:
        print("NO STORE ID — aborting")
        sys.exit(1)

# 2. Connect the store to the project (writes BLOB_READ_WRITE_TOKEN env var).
status, conn = req_json(
    "POST",
    f"/v1/storage/stores/{store_id}/connections?teamId={TEAM_ID}",
    {"projectId": PROJECT_ID, "environment": "production"},
)
print("connect store: HTTP", status)
print(json.dumps(conn, indent=2)[:2000])
print("STORE_ID:", store_id)
