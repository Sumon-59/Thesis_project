# app/consortium_chain.py
# Consortium chain simulator: registry + policy + audit (with purpose-aware checks + update_doc)

from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional
import time

@dataclass
class DocMeta:
    doc_id: str
    owner: str           # e.g., "hospital"
    uri: str             # file:// path to off-chain blob
    sha256: str          # integrity hash of the encrypted blob
    created_at: float

@dataclass
class Policy:
    doc_id: str
    grantee: str         # e.g., "lab"
    scope: str           # e.g., "read" / "*" / "compute"
    expiry: Optional[float]  # epoch seconds or None
    status: str          # "granted" | "revoked"
    updated_at: float

@dataclass
class AuditEvent:
    actor: str
    action: str          # "ADD" | "UPDATE" | "GRANT" | "ACCESS" | "REVOKE" | "DENY"
    doc_id: str
    detail: str
    timestamp: float

class ConsortiumChain:
    def __init__(self) -> None:
        self.registry: Dict[str, DocMeta] = {}
        self.policies: List[Policy] = []
        self.audit: List[AuditEvent] = []

    # -------- Registry --------
    def add_doc(self, doc_id: str, owner: str, uri: str, sha256: str) -> None:
        self.registry[doc_id] = DocMeta(
            doc_id=doc_id, owner=owner, uri=uri, sha256=sha256, created_at=time.time()
        )
        self._log(owner, "ADD", doc_id, f"uri={uri} sha256={sha256}")

    def update_doc(self, doc_id: str, uri: str, sha256: str) -> None:
        """Update existing doc pointer/hash (e.g., after key rotation)."""
        meta = self.registry.get(doc_id)
        if not meta:
            return
        meta.uri = uri
        meta.sha256 = sha256
        self._log(meta.owner, "UPDATE", doc_id, f"uri={uri} sha256={sha256}")

    def get_doc(self, doc_id: str) -> Optional[DocMeta]:
        return self.registry.get(doc_id)

    # -------- Policy --------
    def grant_access(self, actor: str, doc_id: str, grantee: str, scope: str, expiry: Optional[float]) -> None:
        pol = Policy(doc_id=doc_id, grantee=grantee, scope=scope, expiry=expiry, status="granted", updated_at=time.time())
        self.policies.append(pol)
        self._log(actor, "GRANT", doc_id, f"to={grantee} scope={scope} expiry={expiry}")

    def revoke_access(self, actor: str, doc_id: str, grantee: str) -> None:
        changed = False
        for p in reversed(self.policies):
            if p.doc_id == doc_id and p.grantee == grantee and p.status == "granted":
                p.status = "revoked"
                p.updated_at = time.time()
                changed = True
                break
        self._log(actor, "REVOKE", doc_id, f"grantee={grantee} changed={changed}")

    def is_allowed(self, doc_id: str, grantee: str, purpose: str = "read", now: Optional[float] = None) -> bool:
        """
        Latest policy wins. Allowed iff:
          - latest status == 'granted'
          - not expired
          - scope matches purpose (exact) or scope == '*'
        """
        now = now or time.time()
        for p in reversed(self.policies):
            if p.doc_id == doc_id and p.grantee == grantee:
                if p.status != "granted":
                    return False
                if p.expiry is not None and now > p.expiry:
                    return False
                if p.scope not in ("*", purpose):
                    return False
                return True
        return False

    # -------- Audit --------
    def _log(self, actor: str, action: str, doc_id: str, detail: str) -> None:
        self.audit.append(AuditEvent(actor=actor, action=action, doc_id=doc_id, detail=detail, timestamp=time.time()))

    def log_access(self, actor: str, doc_id: str, allowed: bool, note: str = "") -> None:
        self._log(actor, "ACCESS" if allowed else "DENY", doc_id, note)

    def list_audit(self) -> List[dict]:
        return [asdict(e) for e in self.audit]

# ------------- Self-test -------------
if __name__ == "__main__":
    from .encryption import rsa_generate_keypair, hybrid_encrypt, hybrid_decrypt, sha256_hex
    from .storage import store_bytes, load_bytes

    cc = ConsortiumChain()

    # Actors
    HOSPITAL = "hospital"
    LAB = "lab"

    # Generate keys (in-memory for test)
    lab_priv, lab_pub = rsa_generate_keypair()

    # 1) Hospital prepares an encrypted doc for LAB
    plaintext = b"Test CBC report for P001"
    pkt = hybrid_encrypt(plaintext, lab_pub)  # cipher_b64, wrapped_key_b64, cipher_sha256

    # 2) Store encrypted blob off-chain
    uri = store_bytes(data=(pkt["cipher_b64"]).encode("utf-8"))
    sha = sha256_hex((pkt["cipher_b64"]).encode("utf-8"))

    # 3) Register in consortium chain
    doc_id = "doc-0001"
    cc.add_doc(doc_id, owner=HOSPITAL, uri=uri, sha256=sha)

    # 4) Grant policy to LAB
    in_one_hour = time.time() + 3600
    cc.grant_access(actor=HOSPITAL, doc_id=doc_id, grantee=LAB, scope="read", expiry=in_one_hour)

    # 5) LAB requests access
    allowed = cc.is_allowed(doc_id, LAB)  # default purpose='read'
    cc.log_access(actor=LAB, doc_id=doc_id, allowed=allowed, note="initial check")
    assert allowed, "LAB should be allowed right after grant"

    # 6) LAB loads & decrypts (only if allowed)
    cipher_b64_loaded = load_bytes(uri).decode("utf-8")
    assert sha256_hex(cipher_b64_loaded.encode("utf-8")) == sha, "Hash mismatch!"
    clear = hybrid_decrypt(cipher_b64_loaded, pkt["wrapped_key_b64"], lab_priv)
    assert clear == plaintext

    # 7) Revoke and check denial
    cc.revoke_access(actor=HOSPITAL, doc_id=doc_id, grantee=LAB)
    allowed2 = cc.is_allowed(doc_id, LAB)
    cc.log_access(actor=LAB, doc_id=doc_id, allowed=allowed2, note="after revoke")
    assert not allowed2, "LAB should NOT be allowed after revoke"

    # 8) Print small audit summary
    print("consortium self-test OK")
    for e in cc.list_audit():
        print(f"[{e['action']}] actor={e['actor']} doc={e['doc_id']} detail={e['detail']}")
