"""DataEase API Key 认证（v2/v3 通用，实测 v3 3.x 可用）

算法来自官方文档 https://kb.fit2cloud.com/?p=90307bd3-9dd5-4626-b808-e7efa4159508

  signature = Base64( AES-CBC-PKCS5( "<accessKey>|<uuid>|<毫秒时间戳>", secretKey, iv=accessKey ) )
  token     = JWT.HS256( {"accessKey": ak, "signature": signature}, secretKey )

  请求头：accessKey / signature / x-de-ask-token

注意三点（都踩过）：
  1. AES 的 key 是 secretKey（32 字节 → AES-256），iv 是 accessKey（16 字节）
  2. JWT 用 secretKey 当 HMAC 密钥，claim 只有 accessKey + signature 两个
  3. **每次请求都要重新生成**（signature 里含时间戳和 uuid，复用会失效）
"""

from __future__ import annotations

import base64
import json
import time
import urllib.request
import uuid

import jwt
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad


def build_headers(access_key: str, secret_key: str) -> dict:
    """生成一次性的认证头。每次请求都应重新调用。"""
    raw = f"{access_key}|{uuid.uuid4()}|{int(time.time() * 1000)}"
    cipher = AES.new(secret_key.encode()[:32], AES.MODE_CBC, access_key.encode()[:16])
    signature = base64.b64encode(cipher.encrypt(pad(raw.encode(), 16))).decode()
    token = jwt.encode({"accessKey": access_key, "signature": signature},
                       secret_key, algorithm="HS256")
    if isinstance(token, bytes):
        token = token.decode()
    return {
        "accessKey": access_key,
        "signature": signature,
        "x-de-ask-token": token,
        "Content-Type": "application/json",
        "Accept": "application/json;charset=UTF-8",
    }


def call(base_url: str, access_key: str, secret_key: str, path: str,
         body=None, method: str = "POST", timeout: int = 30):
    """调一个接口。返回 (status, dict)。"""
    data = json.dumps(body or {}).encode() if method == "POST" else None
    req = urllib.request.Request(
        base_url.rstrip("/") + path, data=data,
        headers=build_headers(access_key, secret_key), method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except Exception:
            return e.code, {}


if __name__ == "__main__":
    # 自测：从 --config 读取凭据（勿在源码写死环境信息）
    import argparse
    from pathlib import Path

    ap = argparse.ArgumentParser(description="API Key 连通自测")
    ap.add_argument("--config", required=True, help="工作区 env/config.json 路径")
    args = ap.parse_args()
    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    v3 = cfg["v3"]
    AK, SK, V3 = v3["access_key"], v3["secret_key"], v3["base"]
    for path, m in (("/de2api/user/info", "GET"), ("/de2api/datasetTree/tree", "POST")):
        s, r = call(V3, AK, SK, path, {} if m == "POST" else None, m)
        print(f"{m:4s} {path:32s} -> {s} | code={r.get('code')}")
