"""SHA-256 hash chain. Store head() outside the database, or a full rewrite goes unnoticed."""
import hashlib, json

GENESIS = "0" * 64

def _digest(prev, record):
    body = json.dumps(record, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256((prev + body).encode()).hexdigest()

def append(chain, record):
    prev = chain[-1]["hash"] if chain else GENESIS
    chain.append({"record": record, "prev": prev, "hash": _digest(prev, record)})

def head(chain):
    return len(chain), chain[-1]["hash"] if chain else GENESIS

def verify(chain, anchor=None):
    prev = GENESIS
    for i, row in enumerate(chain):
        if row["prev"] != prev or row["hash"] != _digest(prev, row["record"]):
            return False, f"chain broken at entry {i}"
        prev = row["hash"]
    if anchor:
        n, h = anchor
        if len(chain) < n or (n and chain[n - 1]["hash"] != h):
            return False, "chain does not match external anchor (rewritten or truncated)"
    return True, "intact"
