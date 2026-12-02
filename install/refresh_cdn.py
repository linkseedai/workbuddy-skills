#!/usr/bin/env python3
"""刷新阿里云 CDN 缓存。凭证复用 ~/.ossutilconfig，不打印密钥。

用法：python3 refresh_cdn.py <url1> [url2 ...]
"""
import base64
import configparser
import hashlib
import hmac
import json
import os
import sys
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone


def load_credentials():
    path = os.path.expanduser("~/.ossutilconfig")
    cfg = configparser.ConfigParser()
    cfg.read(path)
    section = cfg["default"] if cfg.has_section("default") else cfg[cfg.sections()[0]]
    return section["accessKeyId"], section["accessKeySecret"]


def percent_encode(value):
    return urllib.parse.quote(str(value), safe="~")


def sign(params, secret):
    canonical = "&".join(
        f"{percent_encode(k)}={percent_encode(params[k])}" for k in sorted(params)
    )
    string_to_sign = "GET&%2F&" + percent_encode(canonical)
    digest = hmac.new(
        (secret + "&").encode("utf-8"), string_to_sign.encode("utf-8"), hashlib.sha1
    ).digest()
    return base64.b64encode(digest).decode("utf-8")


def refresh(url, key_id, key_secret):
    params = {
        "AccessKeyId": key_id,
        "Action": "RefreshObjectCaches",
        "Format": "JSON",
        "ObjectPath": url,
        "ObjectType": "File",
        "SignatureMethod": "HMAC-SHA1",
        "SignatureNonce": str(uuid.uuid4()),
        "SignatureVersion": "1.0",
        "Timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "Version": "2018-05-10",
    }
    params["Signature"] = sign(params, key_secret)
    query = "&".join(f"{percent_encode(k)}={percent_encode(v)}" for k, v in params.items())
    request = urllib.request.Request(f"https://cdn.aliyuncs.com/?{query}")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def main():
    if len(sys.argv) < 2:
        print("用法：python3 refresh_cdn.py <url> [url ...]", file=sys.stderr)
        return 2

    key_id, key_secret = load_credentials()
    failed = 0
    for url in sys.argv[1:]:
        try:
            result = refresh(url, key_id, key_secret)
            task_id = result.get("RefreshTaskId", "")
            print(f"  √ {url}  task={task_id}")
        except Exception as exc:
            body = ""
            if hasattr(exc, "read"):
                body = exc.read().decode("utf-8", "replace")[:200]
            print(f"  × {url}  {exc} {body}", file=sys.stderr)
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
