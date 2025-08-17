# main_demo.py
# One-click end-to-end demo (no server needed):
# Hospital -> encrypt & store -> register -> grant -> Lab access -> revoke -> deny -> Insurance access
from app.encryption import rsa_generate_keypair, hybrid_encrypt, hybrid_decrypt, sha256_hex
from app.storage import store_bytes, load_bytes, delete_file
from app.consortium_chain import ConsortiumChain
from app.private_chain import PrivateChain

import time

def line(title):
    print("\n" + "="*12, title, "="*12)

def main():
    cc = ConsortiumChain()
    pc = PrivateChain()

    HOSPITAL = "hospital"
    LAB = "lab"
    INS = "insurance"
    DOC_ID = "doc-demo-001"

    # --- Keypairs (in-memory for demo) ---
    lab_priv, lab_pub = rsa_generate_keypair()
    hosp_priv, hosp_pub = rsa_generate_keypair()
    ins_priv, ins_pub = rsa_generate_keypair()

    # --- 1) Hospital creates a report & encrypts for LAB ---
    line("Encrypt for LAB")
    plaintext = b"Demo Report: P001 - HbA1c 8.1%"
    pkt = hybrid_encrypt(plaintext, lab_pub)  # cipher_b64, wrapped_key_b64, cipher_sha256
    print("cipher_sha256:", pkt["cipher_sha256"])

    # --- 2) Off-chain store (save base64 text bytes) ---
    uri = store_bytes(pkt["cipher_b64"].encode("utf-8"), suffix=".b64")
    print("stored at:", uri)

    # --- 3) Register (and also mirror to private chain as a metadata block) ---
    sha = sha256_hex(pkt["cipher_b64"].encode("utf-8"))
    cc.add_doc(doc_id=DOC_ID, owner=HOSPITAL, uri=uri, sha256=sha)
    pc.add_block({"doc_id": DOC_ID, "owner": HOSPITAL, "uri": uri, "sha256": sha})
    assert pc.is_valid(), "private chain should be valid"
    print("registry OK; private chain valid")

    # --- 4) Grant LAB for 1 hour ---
    expiry = time.time() + 3600
    cc.grant_access(actor=HOSPITAL, doc_id=DOC_ID, grantee=LAB, scope="read", expiry=expiry)
    print("granted LAB until", expiry)

    # --- 5) LAB downloads & decrypts (policy check + integrity check) ---
    line("LAB access")
    allowed = cc.is_allowed(DOC_ID, LAB)
    cc.log_access(actor=LAB, doc_id=DOC_ID, allowed=allowed, note="download")
    assert allowed, "LAB should be allowed"
    blob_b64 = load_bytes(cc.get_doc(DOC_ID).uri).decode("utf-8")
    assert sha256_hex(blob_b64.encode("utf-8")) == sha, "integrity mismatch"
    clear = hybrid_decrypt(blob_b64, pkt["wrapped_key_b64"], lab_priv)
    print("LAB plaintext:", clear.decode())

    # --- 6) Revoke LAB ---
    line("Revoke LAB")
    cc.revoke_access(actor=HOSPITAL, doc_id=DOC_ID, grantee=LAB)
    print("revoked LAB")

    # --- 7) LAB tries again (should be denied) ---
    allowed2 = cc.is_allowed(DOC_ID, LAB)
    cc.log_access(actor=LAB, doc_id=DOC_ID, allowed=allowed2, note="after revoke")
    print("LAB allowed after revoke?", allowed2)

    # --- 8) Grant Insurance and access ---
    line("Grant Insurance")
    expiry2 = time.time() + 7200
    cc.grant_access(actor=HOSPITAL, doc_id=DOC_ID, grantee=INS, scope="read", expiry=expiry2)
    allowed3 = cc.is_allowed(DOC_ID, INS)
    cc.log_access(actor=INS, doc_id=DOC_ID, allowed=allowed3, note="download")
    assert allowed3, "Insurance should be allowed"
    # For demo, re-encrypting for insurance (normally you'd wrap the same AES key to INS)
    pkt_ins = hybrid_encrypt(plaintext, ins_pub)
    uri_ins = store_bytes(pkt_ins["cipher_b64"].encode("utf-8"), suffix=".b64")
    _ = uri_ins  # not used further; just showing second blob path
    clear_ins = hybrid_decrypt(pkt_ins["cipher_b64"], pkt_ins["wrapped_key_b64"], ins_priv)
    print("INS plaintext:", clear_ins.decode())

    # --- 9) Print concise audit log ---
    line("Audit")
    for e in cc.list_audit():
        print(f"[{e['action']}] actor={e['actor']} doc={e['doc_id']} detail={e['detail']}")

    # --- 10) Cleanup demo artifacts ---
    delete_file(uri)
    print("\nDemo complete.")

if __name__ == "__main__":
    main()
