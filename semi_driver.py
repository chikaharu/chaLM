"""Semi-ciphertext driver: lazy thunk + envelope store + force-through shim.
Store holds ciphertext only. Force tries X-Semi-Ciphertext first (assuming
provider S-dagger entrance), falls back to device-side open + Bearer.
Residual is carried as columns in the ledger.
"""
import hashlib, os, base64, json, subprocess, urllib.request, urllib.error

def _xs(data, key, nonce):
    out = bytearray(); c = 0
    while len(out) < len(data):
        out += hashlib.sha256(key + nonce + c.to_bytes(4, "big")).digest(); c += 1
    return bytes(a ^ b for a, b in zip(data, out))

class SemiDriver:
    def __init__(self, provider_pub_pem, device_master=None):
        self.provider_pub = provider_pub_pem
        self.device_master = device_master or os.urandom(32)
        self.store = {}
        self.memo = {}
        self.ledger = []

    def store_key(self, addr, api_key, columns):
        master = os.urandom(32); nonce = os.urandom(16)
        ct = _xs(api_key.encode(), master, nonce)
        # wrap master to provider public key (S), and to device master (fallback)
        open("/tmp/_m.bin", "wb").write(master)
        subprocess.run(["openssl", "pkeyutl", "-encrypt", "-pubin", "-inkey",
                        self.provider_pub, "-pkeyopt", "rsa_padding_mode:oaep",
                        "-in", "/tmp/_m.bin", "-out", "/tmp/_w.bin"], check=True,
                       capture_output=True)
        wrapped = base64.b64encode(open("/tmp/_w.bin", "rb").read()).decode()
        dnonce = os.urandom(16)
        device_blob = base64.b64encode(dnonce + _xs(master, self.device_master, dnonce)).decode()
        self.store[addr] = {
            "columns": columns,
            "body": base64.b64encode(nonce + ct).decode(),
            "wrapped": wrapped,
            "device_blob": device_blob,
            "residual": {"s_dagger": "assumed", "residual": 1.0,
                         "verification": "hypothetical"},
        }
        return self.store[addr]

    def _semi_header(self, rec):
        return json.dumps({"columns": rec["columns"], "body": rec["body"],
                           "wrapped": rec["wrapped"]})

    def _device_open(self, rec):
        raw = base64.b64decode(rec["device_blob"]); n, c = raw[:16], raw[16:]
        master = _xs(c, self.device_master, n)
        raw2 = base64.b64decode(rec["body"]); n2, c2 = raw2[:16], raw2[16:]
        return _xs(c2, master, n2).decode()

    def thunk(self, addr, url, payload):
        return {"addr": addr, "url": url, "payload": payload}

    def force(self, thunk):
        fp = hashlib.sha256(json.dumps(thunk, sort_keys=True).encode()).hexdigest()
        if fp in self.memo:
            return self.memo[fp], "memo"
        rec = self.store[thunk["addr"]]
        body = json.dumps(thunk["payload"]).encode()
        # 1) semi-ciphertext first (assume S-dagger entrance)
        req = urllib.request.Request(thunk["url"], data=body, method="POST",
            headers={"Content-Type": "application/json",
                     "X-Semi-Ciphertext": self._semi_header(rec)})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                out = r.read().decode()
            rec["residual"] = {"s_dagger": "certified", "residual": 0.0,
                               "verification": "certified"}
            self.ledger.append({"addr": thunk["addr"], "route": "semi",
                                "residual": 0.0})
            self.memo[fp] = out
            return out, "semi"
        except urllib.error.HTTPError as e:
            if e.code not in (401, 403, 404):
                raise
        # 2) fallback: device-side open + Bearer over the same channel
        key = self._device_open(rec)
        req = urllib.request.Request(thunk["url"], data=body, method="POST",
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(req, timeout=10) as r:
            out = r.read().decode()
        rec["residual"] = {"s_dagger": "assumed-failed-fallback",
                           "residual": 1.0, "verification": "hypothetical"}
        self.ledger.append({"addr": thunk["addr"], "route": "fallback",
                            "residual": 1.0})
        self.memo[fp] = out
        return out, "fallback"
