# app/api.py
# FastAPI layer for the thesis prototype:
# upload (encrypt+store+register) → grant/revoke → download (verify+decrypt) → audit
from __future__ import annotations
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import Response
from typing import Dict, Tuple, Optional, List
from pathlib import Path
import time, json

# --- Local modules ---
from .consortium_chain import ConsortiumChain
from .encryption import (
    aes_generate_key, aes_encrypt, aes_decrypt,
    rsa_generate_keypair, rsa_wrap_key, rsa_unwrap_key,
    save_keypair, load_keys, sha256_hex
)
from .storage import store_bytes, load_bytes
from . import indexer  # <-- NEW: SQLite-backed index

app = FastAPI(title="Hybrid Health Data Prototype API")

# --- In-memory state ---
cc = ConsortiumChain()
KEYS_DIR = Path(__file__).resolve().parent.parent / "keys"
ACTORS = ["hospital", "lab", "insurance", "patient"]

# wrapped AES key per (doc_id, actor)
WRAPPED_KEYS: Dict[Tuple[str, str], str] = {}   # {(doc_id, actor): wrapped_key_b64}
ENVELOPES_PATH = KEYS_DIR / "wrapped_keys.json"  # persistence

# --- Key utilities ---
def ensure_keys():
    KEYS_DIR.mkdir(exist_ok=True)
    for name in ACTORS:
        priv_path = KEYS_DIR / f"{name}_private.pem"
        pub_path = KEYS_DIR / f"{name}_public.pem"
        if not (priv_path.exists() and pub_path.exists()):
            priv, pub = rsa_generate_keypair()
            save_keypair(KEYS_DIR, name, priv, pub)

def get_actor_keys(name: str) -> Tuple[bytes, bytes]:
    if name not in ACTORS:
        raise HTTPException(status_code=400, detail=f"unknown actor '{name}'")
    return load_keys(KEYS_DIR, name)  # (private_pem, public_pem)

def _save_wrapped():
    # serialize tuple keys as "doc_id::actor"
    serial = {f"{d}::{a}": k for (d, a), k in WRAPPED_KEYS.items()}
    ENVELOPES_PATH.parent.mkdir(parents=True, exist_ok=True)
    ENVELOPES_PATH.write_text(json.dumps(serial), encoding="utf-8")

def _load_wrapped():
    global WRAPPED_KEYS
    if ENVELOPES_PATH.exists():
        data = json.loads(ENVELOPES_PATH.read_text(encoding="utf-8"))
        WRAPPED_KEYS.update({tuple(k.split("::")): v for k, v in data.items()})

@app.on_event("startup")
def _startup():
    ensure_keys()
    _load_wrapped()
    indexer.init()  # <-- NEW: ensure index tables exist

@app.get("/keys")
def list_keys():
    ensure_keys()
    return {"actors": ACTORS, "keys_dir": str(KEYS_DIR)}

# ---------- Upload ----------
@app.post("/upload")
async def upload(
    owner: str = Form(...),           # e.g., "hospital"
    initial_grantee: str = Form(...), # e.g., "lab"
    doc_id: str = Form(...),
    scope: str = Form("read"),
    content: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),

    # ---- NEW: optional metadata for index ----
    age: Optional[int] = Form(None),
    sex: Optional[str] = Form(None),          # "M"/"F"/"O" or free text
    dtype: Optional[str] = Form(None),        # e.g., "cbc", "diabetes"
    tags: Optional[str] = Form(None),         # comma-separated OR JSON list
):
    """
    Owner uploads a document:
    - Encrypts with a fresh AES key
    - Stores encrypted blob off-chain (file:// URI)
    - Registers (doc_id, owner, uri, sha256) in consortium chain
    - Stores wrapped AES key for owner and initial_grantee
    - Indexes optional attributes (age/sex/dtype/tags)
    """
    ensure_keys()

    # 1) Read plaintext
    if file is not None:
        plaintext = await file.read()
    elif content is not None:
        plaintext = content.encode("utf-8")
    else:
        raise HTTPException(400, "Provide either 'content' (text) or 'file'.")

    # 2) Prepare keys
    owner_priv, owner_pub = get_actor_keys(owner)
    _, grantee_pub = get_actor_keys(initial_grantee)

    # 3) Hybrid encryption manually so we can wrap to multiple actors
    aes_key = aes_generate_key()
    cipher_b64 = aes_encrypt(plaintext, aes_key)

    # Integrity hash BOUND TO doc_id to prevent cross-ID swaps
    cipher_b = cipher_b64.encode("utf-8")
    sha = sha256_hex(cipher_b + b"|" + doc_id.encode("utf-8"))

    # 4) Off-chain store (save base64 text bytes)
    uri = store_bytes(cipher_b, suffix=".b64")

    # 5) Register in consortium chain
    cc.add_doc(doc_id=doc_id, owner=owner, uri=uri, sha256=sha)

    # 6) Wrap AES key for owner (always) and initial grantee
    WRAPPED_KEYS[(doc_id, owner)] = rsa_wrap_key(aes_key, owner_pub)
    WRAPPED_KEYS[(doc_id, initial_grantee)] = rsa_wrap_key(aes_key, grantee_pub)
    _save_wrapped()

    # 7) Grant policy to initial grantee (default 1 hour)
    expiry = time.time() + 3600
    cc.grant_access(actor=owner, doc_id=doc_id, grantee=initial_grantee, scope=scope, expiry=expiry)

    # 8) Index optional attributes (NEW)
    idx_tags: List[str] = []
    if tags:
        # accept JSON list or comma-separated
        try:
            parsed = json.loads(tags)
            if isinstance(parsed, list):
                idx_tags = [str(x) for x in parsed]
            else:
                idx_tags = [str(parsed)]
        except Exception:
            idx_tags = [t.strip() for t in tags.split(",") if t.strip()]
    indexer.add(doc_id, owner, age=age, sex=sex, dtype=dtype, tags=idx_tags)

    return {
        "status": "ok",
        "doc": {"doc_id": doc_id, "owner": owner, "uri": uri, "sha256": sha},
        "granted_to": initial_grantee,
        "expiry": expiry,
        "indexed": {"age": age, "sex": sex, "dtype": dtype, "tags": idx_tags},  # NEW: echo index fields
    }

# ---------- Grant ----------
@app.post("/grant")
def grant(owner: str, doc_id: str, grantee: str, hours: float = 1.0, scope: str = "read"):
    """
    Owner grants access; also wraps AES key for the new grantee.
    We unwrap AES using owner's wrapped key, then re-wrap to grantee.
    """
    ensure_keys()

    # Check doc exists
    doc = cc.get_doc(doc_id)
    if not doc:
        raise HTTPException(404, "doc not found")
    if doc.owner != owner:
        raise HTTPException(403, "only owner can grant")

    # Owner must have a wrapped key stored
    owner_wrapped = WRAPPED_KEYS.get((doc_id, owner))
    if not owner_wrapped:
        raise HTTPException(500, "owner's wrapped key missing")

    # Recover AES via owner's private key
    owner_priv, _ = get_actor_keys(owner)
    aes_key = rsa_unwrap_key(owner_wrapped, owner_priv)

    # Wrap to new grantee
    _, grantee_pub = get_actor_keys(grantee)
    WRAPPED_KEYS[(doc_id, grantee)] = rsa_wrap_key(aes_key, grantee_pub)
    _save_wrapped()

    expiry = time.time() + int(hours * 3600)
    cc.grant_access(actor=owner, doc_id=doc_id, grantee=grantee, scope=scope, expiry=expiry)
    return {"status": "ok", "doc_id": doc_id, "grantee": grantee, "expiry": expiry}

# ---------- Revoke ----------
@app.post("/revoke")
def revoke(owner: str, doc_id: str, grantee: str):
    ensure_keys()

    doc = cc.get_doc(doc_id)
    if not doc:
        raise HTTPException(404, "doc not found")
    if doc.owner != owner:
        raise HTTPException(403, "only owner can revoke")

    cc.revoke_access(actor=owner, doc_id=doc_id, grantee=grantee)

    # Optional: also remove wrapped key for grantee (hard revoke)
    WRAPPED_KEYS.pop((doc_id, grantee), None)
    _save_wrapped()
    return {"status": "ok", "doc_id": doc_id, "revoked": grantee}

# ---------- Download (access) ----------
@app.get("/download")
def download(actor: str, doc_id: str, purpose: str = "read"):
    """
    Actor requests access:
    - policy check (purpose-aware)
    - load encrypted blob, integrity check (bound to doc_id)
    - decrypt using actor's wrapped key
    """
    ensure_keys()

    doc = cc.get_doc(doc_id)
    if not doc:
        raise HTTPException(404, "doc not found")

    allowed = cc.is_allowed(doc_id, actor, purpose=purpose)
    cc.log_access(actor=actor, doc_id=doc_id, allowed=allowed, note=f"download:{purpose}")
    if not allowed:
        raise HTTPException(403, "access denied by policy")

    # Load and verify integrity (ciphertext bound to doc_id)
    cipher_b = load_bytes(doc.uri)  # bytes
    if sha256_hex(cipher_b + b"|" + doc_id.encode("utf-8")) != doc.sha256:
        raise HTTPException(409, "integrity check failed")

    # Get actor's wrapped AES key
    wrapped = WRAPPED_KEYS.get((doc_id, actor))
    if not wrapped:
        raise HTTPException(403, "no wrapped key for actor")

    # Decrypt
    actor_priv, _ = get_actor_keys(actor)
    aes_key = rsa_unwrap_key(wrapped, actor_priv)
    plaintext = aes_decrypt(cipher_b.decode("utf-8"), aes_key)

    return Response(content=plaintext, media_type="application/octet-stream")

# ---------- Verify (quick integrity probe) ----------
@app.get("/verify/{doc_id}")
def verify(doc_id: str):
    doc = cc.get_doc(doc_id)
    if not doc:
        raise HTTPException(404, "doc not found")
    data = load_bytes(doc.uri)  # bytes
    ok = sha256_hex(data + b"|" + doc_id.encode("utf-8")) == doc.sha256
    return {"doc_id": doc_id, "integrity": ok}

# ---------- Key rotation (strong revoke + re-encrypt) ----------
@app.post("/rotate_key")
def rotate_key(owner: str, doc_id: str):
    ensure_keys()
    doc = cc.get_doc(doc_id)
    if not doc:
        raise HTTPException(404, "doc not found")
    if doc.owner != owner:
        raise HTTPException(403, "only owner can rotate")

    owner_wrapped = WRAPPED_KEYS.get((doc_id, owner))
    if not owner_wrapped:
        raise HTTPException(500, "owner's wrapped key missing")

    owner_priv, owner_pub = get_actor_keys(owner)
    old_key = rsa_unwrap_key(owner_wrapped, owner_priv)

    # decrypt old blob
    old_b64 = load_bytes(doc.uri).decode("utf-8")
    plaintext = aes_decrypt(old_b64, old_key)

    # re-encrypt with NEW key
    new_key = aes_generate_key()
    new_b64 = aes_encrypt(plaintext, new_key)
    new_bytes = new_b64.encode("utf-8")
    new_sha = sha256_hex(new_bytes + b"|" + doc_id.encode("utf-8"))
    new_uri = store_bytes(new_bytes, suffix=".b64")

    # update on chain (requires update_doc in ConsortiumChain)
    if hasattr(cc, "update_doc"):
        cc.update_doc(doc_id=doc_id, uri=new_uri, sha256=new_sha)
    else:
        cc.add_doc(doc_id=doc_id, owner=owner, uri=new_uri, sha256=new_sha)

    # re-wrap to owner and all current granted grantees
    WRAPPED_KEYS[(doc_id, owner)] = rsa_wrap_key(new_key, owner_pub)
    seen = set()
    for p in cc.policies:
        if p.doc_id == doc_id and p.status == "granted":
            g = p.grantee
            if g in seen:
                continue
            seen.add(g)
            try:
                _, gpub = get_actor_keys(g)
                WRAPPED_KEYS[(doc_id, g)] = rsa_wrap_key(new_key, gpub)
            except HTTPException:
                WRAPPED_KEYS.pop((doc_id, g), None)

    _save_wrapped()
    return {"status": "ok", "doc_id": doc_id, "rotated": True, "uri": new_uri}

# ---------- Audit ----------
@app.get("/audit")
def audit():
    return cc.list_audit()

# ---------- Index helpers (NEW) ----------
@app.get("/index/meta/{doc_id}")
def index_meta(doc_id: str):
    """Fetch indexed attributes for a document."""
    meta = indexer.get(doc_id)
    if not meta:
        raise HTTPException(404, "no indexed metadata for this doc_id")
    return meta

@app.get("/index/search")
def index_search(dtype: Optional[str] = None,
                 sex: Optional[str] = None,
                 age_min: Optional[int] = None,
                 age_max: Optional[int] = None,
                 owner: Optional[str] = None,
                 tag: Optional[str] = None,
                 limit: int = 200):
    """
    Search index; returns a list of candidate doc_ids by attributes.
    Use chain policies to authorize access after discovery.
    """
    hits = indexer.search(dtype=dtype, sex=sex, age_min=age_min, age_max=age_max,
                          owner=owner, tag=tag, limit=limit)
    return {"count": len(hits), "doc_ids": hits}
