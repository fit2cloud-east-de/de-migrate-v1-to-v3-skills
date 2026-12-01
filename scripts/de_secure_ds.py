"""DataEase v3 加密配置接口客户端（数据源 save/update/validate 等）

为什么需要它：
  v3 对「涉及连接凭据」的接口做了额外加密，直接发明文会返回
    {"code":0,"data":"加密配置请求无效或已过期，请重试"}

加密机制（源码核验：core-backend/.../config/ConfigurationTransport.java）
------------------------------------------------------------------
1) 签发（2 分钟有效，绑定 用户 + path）
   GET /de2api/configurationKey?path=/datasource/save
   -> {"version":1, "requestId":"<uuid>", "publicKey":"<RSA 公钥 X.509 Base64>"}

2) 构造信封
   - 随机 32 字节 AES key，12 字节 IV
   - encryptedKey = RSA/ECB/OAEPPadding(SHA-256, MGF1-SHA256) 加密 AES key
   - ciphertext   = AES/GCM/NoPadding(明文 body, key, iv)
   - AAD 必须严格等于： "dataease:configuration:v1\n" + path + "\n" + requestId
     （path 形如 /datasource/save，不含 /de2api 前缀）

3) POST 信封到目标接口
   {"version":1,"requestId":...,"encryptedKey":...,"iv":...,"ciphertext":...}

注意：
  - 每个请求都要重新 issue 一次票；票只能用一次（consume=true 的接口）
  - 票绑定 uid:oid，换用户/换组织即失效
  - AES key 必须 32 字节（AES-256），IV 必须 12 字节

受保护路径（源码 ConfigurationTransport.PATHS）：
  /sensitive/reveal
  /datasource/{checkRepeat,save,update,validate,getSchema,checkApiDatasource,
               loadRemoteFile,multidimensionalTables}
  /engine/{save,validate}
  /sync/datasource/{save,update,validate,getSchema,fields}
  /sync/task/{add,update,target/keyPolicy}
"""
from __future__ import annotations

import base64
import json
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from de_apikey import build_headers  # noqa: E402

try:
    from Crypto.Cipher import AES, PKCS1_OAEP
    from Crypto.Hash import SHA256
    from Crypto.PublicKey import RSA
    from Crypto.Signature import pkcs1_15  # noqa: F401
except ImportError:  # pragma: no cover
    raise SystemExit("需要 pycryptodome: pip install pycryptodome")

# 默认值故意为空；调用方必须显式传入 ak/sk/base（或从 config 读取）
AK = ""
SK = ""
V3 = ""

AAD_PREFIX = "dataease:configuration:v1\n"


def _issue(path: str, ak: str, sk: str, base: str) -> dict:
    """向服务端申请一次加密票。"""
    url = f"{base.rstrip('/')}/de2api/configurationKey?path={path}"
    req = urllib.request.Request(url, headers=build_headers(ak, sk), method="GET")
    with urllib.request.urlopen(req, timeout=30) as r:
        resp = json.loads(r.read().decode())
    # 服务端包了一层 {code,msg,data}
    return resp.get("data") or resp


def _encrypt(payload: dict, path: str, ticket: dict) -> dict:
    """按服务端要求构造信封。"""
    pub = RSA.import_key(base64.b64decode(ticket["publicKey"]))
    aes_key = os.urandom(32)
    iv = os.urandom(12)

    # 1) RSA-OAEP(SHA-256) 包裹 AES key
    cipher_rsa = PKCS1_OAEP.new(pub, hashAlgo=SHA256)
    encrypted_key = cipher_rsa.encrypt(aes_key)

    # 2) AES-GCM 加密 body，带 AAD
    cipher_aes = AES.new(aes_key, AES.MODE_GCM, nonce=iv)
    cipher_aes.update((AAD_PREFIX + path + "\n" + ticket["requestId"]).encode("utf-8"))
    ciphertext, _ = cipher_aes.encrypt_and_digest(
        json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return {
        "version": 1,
        "requestId": ticket["requestId"],
        "encryptedKey": b64(encrypted_key),
        "iv": b64(iv),
        "ciphertext": b64(ciphertext),
    }


def secure_call(path: str, payload: dict, ak: str = AK, sk: str = SK,
                base: str = V3, timeout: int = 40):
    """调一个受保护接口：先 issue 票，再加密，再 POST。

    path 用不含 /de2api 的短路径，如 "/datasource/save"。
    """
    ticket = _issue(path, ak, sk, base)
    if ticket.get("version") != 1:
        raise RuntimeError(f"issue 失败: {ticket}")
    envelope = _encrypt(payload, path, ticket)
    req = urllib.request.Request(
        f"{base.rstrip('/')}/de2api{path}",
        data=json.dumps(envelope).encode(),
        headers=build_headers(ak, sk),
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except Exception:
            return e.code, {}


# ---------- 便捷封装 ----------

def validate_datasource(configuration: dict, ak: str = AK, sk: str = SK,
                        base: str = V3):
    """校验连接（不改库）。configuration 见 references/15 第 1.2 节。"""
    body = {"name": "tmp-validate", "type": configuration.get("type", "mysql"),
            "configuration": json.dumps(configuration, ensure_ascii=False)}
    return secure_call("/datasource/validate", body, ak, sk, base)


def save_datasource(name: str, configuration: dict, ak: str = AK, sk: str = SK,
                    base: str = V3):
    """新建数据源。"""
    body = {"name": name, "type": configuration.get("type", "mysql"),
            "configuration": json.dumps(configuration, ensure_ascii=False)}
    return secure_call("/datasource/save", body, ak, sk, base)


def update_datasource(ds_id, name: str, configuration: dict, ak: str = AK,
                      sk: str = SK, base: str = V3):
    """更新数据源。"""
    body = {"id": str(ds_id), "name": name, "type": configuration.get("type", "mysql"),
            "configuration": json.dumps(configuration, ensure_ascii=False)}
    return secure_call("/datasource/update", body, ak, sk, base)


if __name__ == "__main__":
    # 自测：从 --config 与可选 --ds-json 读取（勿在源码写死主机/密码）
    import argparse

    ap = argparse.ArgumentParser(description="加密数据源 validate 自测")
    ap.add_argument("--config", required=True, help="工作区 env/config.json")
    ap.add_argument("--ds-json", required=True, help="MySQL configuration JSON 文件")
    args = ap.parse_args()
    conf = json.loads(Path(args.config).read_text(encoding="utf-8"))
    v3 = conf["v3"]
    ds_cfg = json.loads(Path(args.ds_json).read_text(encoding="utf-8"))
    s, r = validate_datasource(ds_cfg, ak=v3["access_key"], sk=v3["secret_key"], base=v3["base"])
    print(f"validate -> {s} | {json.dumps(r, ensure_ascii=False)[:300]}")
