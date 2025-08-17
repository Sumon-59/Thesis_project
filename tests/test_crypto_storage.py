# tests/test_crypto_storage.py
from app.encryption import rsa_generate_keypair, hybrid_encrypt, hybrid_decrypt, sha256_hex
from app.storage import store_bytes, load_bytes, delete_file

def test_encrypt_store_load_decrypt_roundtrip():
    # keys for recipient (lab)
    lab_priv, lab_pub = rsa_generate_keypair()

    # plaintext
    msg = b"Roundtrip OK"

    # encrypt (AES + RSA wrap)
    pkt = hybrid_encrypt(msg, lab_pub)  # cipher_b64, wrapped_key_b64, cipher_sha256

    # store encrypted blob off-chain (as base64 text)
    uri = store_bytes(pkt["cipher_b64"].encode("utf-8"), suffix=".b64")

    try:
        # integrity check vs registry-style sha
        loaded_b64 = load_bytes(uri).decode("utf-8")
        assert sha256_hex(loaded_b64.encode("utf-8")) == pkt["cipher_sha256"]

        # decrypt
        clear = hybrid_decrypt(loaded_b64, pkt["wrapped_key_b64"], lab_priv)
        assert clear == msg
    finally:
        delete_file(uri)
