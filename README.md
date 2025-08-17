# Hybrid Blockchain Health Data Prototype (Thesis)

## 1. Setup

cd C:\Users\USER\thesis_project
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

### Project Structure
thesis_project/
  app/
    api.py
    encryption.py
    storage.py
    consortium_chain.py
    private_chain.py
  offchain_storage/
  tests/
    conftest.py
    test_crypto_storage.py
  main_demo.py
  requirements.txt
  README.md

## 2. Run Demo Script
.\.venv\Scripts\Activate.ps1
python main_demo.py

Example Output:
============ Encrypt for LAB ============
cipher_sha256: 31449b8598685473f93636798a1269580c557c00e342d821032b971c7d080530
stored at: file://C:\Users\USER\thesis_project\offchain_storage\2f7a8e65-ae5d-4133-bc07-49b421d78085.b64
registry OK; private chain valid
granted LAB until 1755270656.7810094

============ LAB access ============
LAB plaintext: Demo Report: P001 - HbA1c 8.1%

============ Revoke LAB ============
revoked LAB
LAB allowed after revoke? False

============ Grant Insurance ============
INS plaintext: Demo Report: P001 - HbA1c 8.1%

============ Audit ============
[ADD] actor=hospital doc=doc-demo-001 detail=uri=file://C:\Users\USER\thesis_project\offchain_storage\2f7a8e65-ae5d-4133-bc07-49b421d78085.b64 sha256=332257d80d3ec1da46a22bc75d38f7e76656ead15d0320ca11b005de84a00f51
[GRANT] actor=hospital doc=doc-demo-001 detail=to=lab scope=read expiry=1755270656.7810094
[ACCESS] actor=lab doc=doc-demo-001 detail=download
[REVOKE] actor=hospital doc=doc-demo-001 detail=grantee=lab changed=True
[DENY] actor=lab doc=doc-demo-001 detail=after revoke
[GRANT] actor=hospital doc=doc-demo-001 detail=to=insurance scope=read expiry=1755274256.818151
[ACCESS] actor=insurance doc=doc-demo-001 detail=download

Demo complete.

## 3. Run FastAPI Server
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.api:app --host 0.0.0.0 --port 8000 --reload

## 4. API Usage Examples

### Upload (hospital → lab)
curl.exe -X POST "http://127.0.0.1:8000/upload" -F "owner=hospital" -F "initial_grantee=lab" -F "doc_id=doc-1001" -F "content=Patient P001 CBC: Hb=12.9 g/dL"

Output:
{"status":"ok","doc":{"doc_id":"doc-1001","owner":"hospital","uri":"file://C:\\Users\\USER\\thesis_project\\offchain_storage\\03089e06-cad2-4c4f-a79d-039c58d21336.b64","sha256":"bfe982499fda628522f73d817f6fdcce7102a672c427c4d8640972104c9b6654"},"granted_to":"lab","expiry":1755270169.0644283}

### Download as lab (allowed)
curl.exe "http://127.0.0.1:8000/download?actor=lab&doc_id=doc-1001"

Output:
Patient P001 CBC: Hb=12.9 g/dL

### Revoke lab
curl.exe -X POST "http://127.0.0.1:8000/revoke?owner=hospital&doc_id=doc-1001&grantee=lab"

Output:
{"status":"ok","doc_id":"doc-1001","revoked":"lab"}

### Download as lab (403 expected)
curl.exe "http://127.0.0.1:8000/download?actor=lab&doc_id=doc-1001"

Output:
{"detail":"access denied by policy"}

### Grant insurance (2 hours)
curl.exe -X POST "http://127.0.0.1:8000/grant?owner=hospital&doc_id=doc-1001&grantee=insurance&hours=2"

Output:
{"status":"ok","doc_id":"doc-1001","grantee":"insurance","expiry":1755273952.0507216}

### Download as insurance (allowed)
curl.exe "http://127.0.0.1:8000/download?actor=insurance&doc_id=doc-1001"

Output:
Patient P001 CBC: Hb=12.9 g/dL

### Audit log
curl.exe "http://127.0.0.1:8000/audit"

Output:
[{"actor":"hospital","action":"ADD","doc_id":"doc-1001","detail":"uri=file://C:\\Users\\USER\\thesis_project\\offchain_storage\\03089e06-cad2-4c4f-a79d-039c58d21336.b64 sha256=bfe982499fda628522f73d817f6fdcce7102a672c427c4d8640972104c9b6654","timestamp":1755266568.976489},{"actor":"hospital","action":"GRANT","doc_id":"doc-1001","detail":"to=lab scope=read expiry=1755270169.0644283","timestamp":1755266569.0644403},{"actor":"lab","action":"ACCESS","doc_id":"doc-1001","detail":"download","timestamp":1755266636.9402828},{"actor":"hospital","action":"REVOKE","doc_id":"doc-1001","detail":"grantee=lab changed=True","timestamp":1755266679.30038},{"actor":"lab","action":"DENY","doc_id":"doc-1001","detail":"download","timestamp":1755266713.3779292},{"actor":"hospital","action":"GRANT","doc_id":"doc-1001","detail":"to=insurance scope=read expiry=1755273952.0507216","timestamp":1755266752.0507336},{"actor":"insurance","action":"ACCESS","doc_id":"doc-1001","detail":"download","timestamp":1755266778.120771}]

## 5. Run Tests
pytest -q

Example Output:
.                                                                                                [100%]
1 passed in 1.31s
