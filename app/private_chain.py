# app/private_chain.py
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import List, Dict, Any
import time, json, hashlib

def _sha256_hex(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()

@dataclass
class Block:
    index: int
    timestamp: float
    prev_hash: str
    payload: Dict[str, Any]
    hash: str

class PrivateChain:
    def __init__(self) -> None:
        self.chain: List[Block] = [self._genesis()]

    def _genesis(self) -> Block:
        ts = time.time()
        payload = {"genesis": True}
        raw = json.dumps({"ts": ts, "payload": payload}, sort_keys=True).encode()
        h = _sha256_hex(b"0" + raw)
        return Block(index=0, timestamp=ts, prev_hash="0", payload=payload, hash=h)

    def add_block(self, payload: Dict[str, Any]) -> Block:
        prev = self.chain[-1]
        ts = time.time()
        raw = json.dumps({"ts": ts, "payload": payload}, sort_keys=True).encode()
        h = _sha256_hex(prev.hash.encode() + raw)
        blk = Block(index=len(self.chain), timestamp=ts, prev_hash=prev.hash, payload=payload, hash=h)
        self.chain.append(blk)
        return blk

    def is_valid(self) -> bool:
        for i in range(1, len(self.chain)):
            cur = self.chain[i]
            prev = self.chain[i-1]
            raw = json.dumps({"ts": cur.timestamp, "payload": cur.payload}, sort_keys=True).encode()
            expected = _sha256_hex(prev.hash.encode() + raw)
            if cur.prev_hash != prev.hash or cur.hash != expected:
                return False
        return True

    def to_dict(self) -> List[Dict[str, Any]]:
        return [asdict(b) for b in self.chain]

# -------- Self-test --------
if __name__ == "__main__":
    pc = PrivateChain()
    meta1 = {"doc_id": "doc-0001", "owner": "hospital",
             "uri": "file://dummy/path/1.bin", "sha256": "abc123"}
    meta2 = {"doc_id": "doc-0002", "owner": "hospital",
             "uri": "file://dummy/path/2.bin", "sha256": "def456"}

    pc.add_block(meta1)
    pc.add_block(meta2)
    assert pc.is_valid(), "Chain should be valid after honest adds"

    # Tamper test
    pc.chain[1].payload["uri"] = "file://evil/modified.bin"
    assert not pc.is_valid(), "Chain must be invalid after tamper"

    print("private_chain self-test OK (tamper detected)")
