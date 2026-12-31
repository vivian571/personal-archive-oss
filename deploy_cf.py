#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deploy site/ to a Cloudflare Pages project via direct upload.

Protocol follows wrangler 4.x deploy-helpers:
  hash = first 32 hex chars of blake3(base64(content) + extension)
  upload-token (JWT) -> check-missing -> assets/upload (JSON, base64)
  -> upsert-hashes -> create deployment (multipart: manifest + branch)

Required environment variables (never hard-code these):
  CF_ACCOUNT_ID   your Cloudflare account id
  CF_API_TOKEN    API token with Pages edit permission
  CF_PAGES_PROJECT  Pages project name (default: personal-archive)
Optional:
  SITE_DIR        directory to deploy (default: ./site next to this script)
Requires the `blake3` package: pip install blake3
"""
import base64
import json
import mimetypes
import os
import sys
import time
import urllib.request
import uuid

try:
    from blake3 import blake3
except ImportError:
    sys.exit("Missing dependency: pip install blake3")

ACCOUNT = os.environ.get("CF_ACCOUNT_ID", "")
TOKEN = os.environ.get("CF_API_TOKEN", "")
PROJECT = os.environ.get("CF_PAGES_PROJECT", "personal-archive")
API = "https://api.cloudflare.com/client/v4"
HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.environ.get("SITE_DIR", os.path.join(HERE, "site"))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused")


def api_call(method, path, payload=None, jwt=None, raw_body=None, content_type=None):
    data = raw_body
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    if content_type:
        headers["Content-Type"] = content_type
    headers["Authorization"] = f"Bearer {jwt or TOKEN}"
    req = urllib.request.Request(API + path, data=data, method=method, headers=headers)
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=120) as resp:
        out = json.loads(resp.read().decode())
    return out.get("result", out)


def main():
    if not ACCOUNT or not TOKEN:
        sys.exit("Set CF_ACCOUNT_ID and CF_API_TOKEN environment variables first.")
    files = []
    for root, _, names in os.walk(SITE):
        for n in sorted(names):
            full = os.path.join(root, n)
            rel = "/" + os.path.relpath(full, SITE).replace(os.sep, "/")
            raw = open(full, "rb").read()
            ext = os.path.splitext(n)[1][1:]
            h = blake3((base64.b64encode(raw).decode() + ext).encode()).hexdigest()[:32]
            files.append({"path": rel, "size": len(raw), "hash": h, "raw": raw,
                          "ctype": mimetypes.guess_type(n)[0] or "application/octet-stream"})
    print(f"{len(files)} files, {sum(f['size'] for f in files)/1e6:.1f} MB total")

    jwt = api_call("GET", f"/accounts/{ACCOUNT}/pages/projects/{PROJECT}/upload-token")["jwt"]
    missing = set(api_call("POST", "/pages/assets/check-missing",
                           {"hashes": [f["hash"] for f in files]}, jwt=jwt))
    todo = [f for f in files if f["hash"] in missing]
    print(f"{len(todo)} file(s) to upload (rest already in cloud)")

    buckets, bucket, bsize = [], [], 0
    for f in todo:
        b64len = 4 * ((f["size"] + 2) // 3)
        if bucket and (len(bucket) >= 80 or bsize + b64len > 18_000_000):
            buckets.append(bucket)
            bucket, bsize = [], 0
        bucket.append(f)
        bsize += b64len
    if bucket:
        buckets.append(bucket)
    for i, b in enumerate(buckets):
        payload = [{"key": f["hash"], "value": base64.b64encode(f["raw"]).decode(),
                    "metadata": {"contentType": f["ctype"]}, "base64": True} for f in b]
        for attempt in range(3):
            try:
                api_call("POST", "/pages/assets/upload", payload, jwt=jwt)
                break
            except Exception as e:
                if attempt == 2:
                    raise
                print(f"  bucket {i+1} attempt {attempt+1} failed ({e}), retrying")
                time.sleep(2 ** attempt)
        print(f"  bucket {i+1}/{len(buckets)} done ({len(b)} files)")

    api_call("POST", "/pages/assets/upsert-hashes",
             {"hashes": [f["hash"] for f in files]}, jwt=jwt)
    manifest = {f["path"]: f["hash"] for f in files}  # Pages format: bare hash strings

    boundary = "----cf" + uuid.uuid4().hex
    parts = []
    for name, value in [("manifest", json.dumps(manifest)), ("branch", "main")]:
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                     f'name="{name}"\r\n\r\n{value}\r\n')
    body = ("".join(parts) + f"--{boundary}--\r\n").encode()
    dep = api_call("POST", f"/accounts/{ACCOUNT}/pages/projects/{PROJECT}/deployments",
                   raw_body=body,
                   content_type=f"multipart/form-data; boundary={boundary}")
    print("Deployment created:", dep["id"], dep.get("url"))


if __name__ == "__main__":
    main()
