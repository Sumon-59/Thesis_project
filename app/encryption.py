# app/encryption.py
# Hybrid crypto utilities for the thesis prototype
# AES-256 (EAX) for data; RSA-OAEP (SHA-256) for key wrapping; SHA-256 for hashing

from Crypto.Cipher import AES, PKCS1_OAEP
from Crypto.PublicKey import RSA
from Crypto.Random import get_random_bytes
from Crypto.Hash import SHA256  # <-- added
import base64
import hashlib
from pathlib import Path
from typing import Tuple, Dict

# -------------- Hash ----------
def sha256_hex(data: bytes) -> str:
    """Return SHA-256 hex digest of bytes."""
    return hashlib.sha256(data).hexdigest()

# ------------- AES (EAX) ----------------
def aes_generate_key() -> bytes:
    """Generate 256-bit AES key (32 bytes)."""
    return get_random_bytes(32)

def aes_encrypt(plaintext: bytes, key: bytes) -> str:
    """
    Encrypt bytes with AES-EAX.
    Return base64 string of nonce|tag|ciphertext.
    """
    cipher = AES.new(key, AES.MODE_EAX)
    ct, tag = cipher.encrypt_and_digest(plaintext)
    blob = cipher.nonce + tag + ct
    return base64.b64encode(blob).decode("utf-8")

def aes_decrypt(blob_b64: str, key: bytes) -> bytes:
    """
    Decrypt base64(nonce|tag|ciphertext) with AES-EAX.
    Verifies integrity; raises ValueError on failure.
    """
    raw = base64.b64decode(blob_b64.encode("utf-8"))
    nonce, tag, ct = raw[:16], raw[16:32], raw[32:]
    cipher = AES.new(key, AES.MODE_EAX, nonce=nonce)
    return cipher.decrypt_and_verify(ct, tag)

# --------------- RSA (OAEP) key wrap -------------
def rsa_generate_keypair(bits: int = 2048) -> Tuple[bytes, bytes]:
    """Generate RSA keypair; returns (private_pem, public_pem)."""
    key = RSA.generate(bits)
    private_pem = key.export_key()
    public_pem = key.publickey().export_key()
    return private_pem, public_pem

def rsa_wrap_key(aes_key: bytes, recipient_public_pem: bytes) -> str:
    """
    Wrap (encrypt) AES key with recipient RSA public key using OAEP (SHA-256).
    Returns base64 string.
    """
    pub = RSA.import_key(recipient_public_pem)
    cipher_rsa = PKCS1_OAEP.new(pub, hashAlgo=SHA256)  # <-- SHA-256
    wrapped = cipher_rsa.encrypt(aes_key)
    return base64.b64encode(wrapped).decode("utf-8")

def rsa_unwrap_key(wrapped_b64: str, recipient_private_pem: bytes) -> bytes:
    """
    Unwrap AES key with recipient RSA private key (OAEP, SHA-256).
    Returns raw AES key bytes.
    """
    priv = RSA.import_key(recipient_private_pem)
    cipher_rsa = PKCS1_OAEP.new(priv, hashAlgo=SHA256)  # <-- SHA-256
    return cipher_rsa.decrypt(base64.b64decode(wrapped_b64))

# -------------------- Filesystem helpers for demo ----------------------
def save_keypair(directory: Path, name: str, private_pem: bytes, public_pem: bytes) -> None:
    """
    Save keys to directory / f"{name}_private.pem" and "{name}_public.pem".
    """
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{name}_private.pem").write_bytes(private_pem)
    (directory / f"{name}_public.pem").write_bytes(public_pem)

def load_keys(directory: Path, name: str) -> Tuple[bytes, bytes]:
    """Load (private_pem, public_pem) for name from directory."""
    priv = (directory / f"{name}_private.pem").read_bytes()
    pub  = (directory / f"{name}_public.pem").read_bytes()
    return priv, pub

# ---------- Hybrid convenience ----------
def hybrid_encrypt(plaintext: bytes, recipient_public_pem: bytes) -> Dict[str, str]:
    """
    Encrypt data with a fresh AES key; wrap the AES key with recipient RSA public key.
    Returns dict with 'cipher_b64', 'wrapped_key_b64', 'cipher_sha256'.
    """
    aes_key = aes_generate_key()
    cipher_b64 = aes_encrypt(plaintext, aes_key)
    wrapped_key_b64 = rsa_wrap_key(aes_key, recipient_public_pem)
    # integrity/reference hash of ciphertext (used later against registry metadata)
    cipher_sha256 = sha256_hex(cipher_b64.encode("utf-8"))
    return {
        "cipher_b64": cipher_b64,
        "wrapped_key_b64": wrapped_key_b64,
        "cipher_sha256": cipher_sha256,
    }

def hybrid_decrypt(cipher_b64: str, wrapped_key_b64: str, recipient_private_pem: bytes) -> bytes:
    """
    Recover AES key via RSA unwrap and decrypt ciphertext.
    """
    aes_key = rsa_unwrap_key(wrapped_key_b64, recipient_private_pem)
    return aes_decrypt(cipher_b64, aes_key)

# ---------- Self-test ----------
if __name__ == "__main__":
    base = Path(__file__).resolve().parent.parent / "keys"
    base.mkdir(exist_ok=True)

    # Generate demo keypairs for 'hospital' and 'lab'
    hosp_priv, hosp_pub = rsa_generate_keypair()
    lab_priv, lab_pub   = rsa_generate_keypair()
    save_keypair(base, "hospital", hosp_priv, hosp_pub)
    save_keypair(base, "lab", lab_priv, lab_pub)

    # Demo plaintext
    message = b"Patient: P001; Diagnosis: Diabetes; HbA1c: 8.1%"
    pkt = hybrid_encrypt(message, lab_pub)  # encrypt for LAB

    # Verify integrity hash (hash the base64 text)
    assert pkt["cipher_sha256"] == sha256_hex(pkt["cipher_b64"].encode("utf-8"))

    # LAB decrypts
    clear = hybrid_decrypt(pkt["cipher_b64"], pkt["wrapped_key_b64"], lab_priv)
    assert clear == message

    print("encryption self-test OK")
