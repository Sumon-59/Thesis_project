# app/storage.py
# Off-chain file storage for thesis prototype
from pathlib import Path
from typing import Union
import uuid

STORAGE_DIR = Path(__file__).resolve().parent.parent/"offchain_storage"
STORAGE_DIR.mkdir(exist_ok=True)


def store_bytes(data: bytes,suffix: str = ".bin")->str:
    """
    Store raw bytes in offchain_storage/ with a random UUID filename.
    Returns a file:// URI.
    """
    file_id = f"{uuid.uuid4()}{suffix}"
    file_path = STORAGE_DIR / file_id
    file_path.write_bytes(data)
    return f"file://{file_path}"

def load_bytes(uri: str) -> bytes:
    """
    Load bytes from a file:// URI.
    """
    if not uri.startswith("file://"):
        raise ValueError("Only file://URIs are supported.")
    path = Path (uri[7:])
    return path.read_bytes()

def delete_file(uri: str) ->None:
    """
    Delete a file given its file:// URI.
    """
    if not uri.startswith("file://"):
        raise ValueError("Only file:// URIs are supported.")
    path = Path(uri[7:])
    if path.exists():
        path.unlink()

#---------------Self-test------------------

if __name__=="__main__":
    print("[Self-test] storage.py")
    sample_data = b"hello storage"
    uri = store_bytes(sample_data)
    print("Stored at:",uri)

    loaded = load_bytes(uri)
    assert loaded ==sample_data

    delete_file(uri)
    print("storage.py self-test OK")