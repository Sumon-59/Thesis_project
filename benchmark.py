# benchmark.py (verbose)
from __future__ import annotations
import argparse, csv, json, os, time, uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict, Any, Tuple

RESULTS_DIR = Path("results")
RESULTS_DIR.mkdir(exist_ok=True)

SIZES = [64 * 1024, 256 * 1024, 1 * 1024 * 1024]
CONCURRENCY = [1, 5, 10, 25]
REPEATS = 5

OWNER = "hospital"
GRANTEE = "lab"
SCOPE = "read"

def now_ts() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")

def make_bytes(n: int) -> bytes:
    return os.urandom(n)

def write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    if not rows:
        return
    # Union of all keys across rows (handles mixed schemas like value/value_ms)
    all_keys = set()
    for r in rows:
        all_keys.update(r.keys())
    fieldnames = sorted(all_keys)

    new_file = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        if new_file:
            w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fieldnames})


def bench_crypto_ops(repeats: int = 100, size: int = 1 * 1024 * 1024) -> List[Dict[str, Any]]:
    print("[1/3] Crypto microbench…")
    from app.encryption import (
        aes_generate_key, aes_encrypt, aes_decrypt,
        rsa_generate_keypair, rsa_wrap_key, rsa_unwrap_key
    )
    rows: List[Dict[str, Any]] = []
    key = aes_generate_key()
    payload = make_bytes(size)

    t0 = time.perf_counter()
    for _ in range(repeats):
        b64 = aes_encrypt(payload, key)
    t1 = time.perf_counter()
    rows.append(dict(ts=now_ts(), op="aes_encrypt", size=size, repeats=repeats,
                     lat_ms=1000*(t1-t0)/repeats, status="ok"))

    t0 = time.perf_counter()
    for _ in range(repeats):
        _ = aes_decrypt(b64, key)
    t1 = time.perf_counter()
    rows.append(dict(ts=now_ts(), op="aes_decrypt", size=size, repeats=repeats,
                     lat_ms=1000*(t1-t0)/repeats, status="ok"))

    priv, pub = rsa_generate_keypair()
    t0 = time.perf_counter()
    for _ in range(repeats):
        wrapped = rsa_wrap_key(key, pub)
    t1 = time.perf_counter()
    rows.append(dict(ts=now_ts(), op="rsa_wrap", size=32, repeats=repeats,
                     lat_ms=1000*(t1-t0)/repeats, status="ok"))

    t0 = time.perf_counter()
    for _ in range(repeats):
        _ = rsa_unwrap_key(wrapped, priv)
    t1 = time.perf_counter()
    rows.append(dict(ts=now_ts(), op="rsa_unwrap", size=32, repeats=repeats,
                     lat_ms=1000*(t1-t0)/repeats, status="ok"))
    print("    Crypto rows:", len(rows))
    return rows

def run_inprocess() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    print("[2/3] Endpoint latency (in-process)…")
    from fastapi.testclient import TestClient
    from app.api import app
    from app import indexer

    # Ensure the index tables exist even if startup hook didn't run yet
    indexer.init()

    rows: List[Dict[str, Any]] = []
    agg: List[Dict[str, Any]] = []

    # Using context manager guarantees FastAPI startup/shutdown events fire
    with TestClient(app) as client:
        for size in SIZES:
            for rep in range(REPEATS):
                doc_id = f"doc-{uuid.uuid4().hex[:12]}"
                data = make_bytes(size)

                # Upload
                t0 = time.perf_counter()
                r = client.post(
                    "/upload",
                    data=dict(owner=OWNER, initial_grantee=GRANTEE, doc_id=doc_id, scope=SCOPE),
                    files={"file": ("data.bin", data, "application/octet-stream")},
                )
                t1 = time.perf_counter()
                rows.append(dict(ts=now_ts(), op="upload", size=size, conc=1,
                                 lat_ms=1000*(t1-t0), status="ok" if r.status_code==200 else f"err_{r.status_code}",
                                 doc_id=doc_id))
                if r.status_code != 200:
                    continue

                # Grant (simulate contract execution time)
                t0 = time.perf_counter()
                g = client.post("/grant", params=dict(owner=OWNER, doc_id=doc_id, grantee="insurance",
                                                      hours=1.0, scope=SCOPE))
                t1 = time.perf_counter()
                rows.append(dict(ts=now_ts(), op="grant", size=size, conc=1,
                                 lat_ms=1000*(t1-t0), status="ok" if g.status_code==200 else f"err_{g.status_code}",
                                 doc_id=doc_id))

                # Download
                t0 = time.perf_counter()
                d = client.get("/download", params=dict(actor=GRANTEE, doc_id=doc_id, purpose="read"))
                t1 = time.perf_counter()
                rows.append(dict(ts=now_ts(), op="download", size=size, conc=1,
                                 lat_ms=1000*(t1-t0), status="ok" if d.status_code==200 else f"err_{d.status_code}",
                                 doc_id=doc_id))

                # Total sharing time
                total_ms = rows[-3]["lat_ms"] + rows[-1]["lat_ms"]
                agg.append(dict(ts=now_ts(), op="total_share_time", size=size, conc=1,
                                value_ms=total_ms, doc_id=doc_id))

                # Revoke
                t0 = time.perf_counter()
                rv = client.post("/revoke", params=dict(owner=OWNER, doc_id=doc_id, grantee="insurance"))
                t1 = time.perf_counter()
                rows.append(dict(ts=now_ts(), op="revoke", size=size, conc=1,
                                 lat_ms=1000*(t1-t0), status="ok" if rv.status_code==200 else f"err_{rv.status_code}",
                                 doc_id=doc_id))

                # Throughput (concurrent downloads)
                for conc in CONCURRENCY:
                    start = time.perf_counter()
                    succ = 0
                    def task():
                        rr = client.get("/download", params=dict(actor=GRANTEE, doc_id=doc_id, purpose="read"))
                        return rr.status_code == 200
                    from concurrent.futures import ThreadPoolExecutor, as_completed
                    with ThreadPoolExecutor(max_workers=conc) as ex:
                        futs = [ex.submit(task) for _ in range(max(1, conc*3))]
                        for fut in as_completed(futs):
                            succ += 1 if fut.result() else 0
                    elapsed = max(1e-9, time.perf_counter()-start)
                    agg.append(dict(ts=now_ts(), op="throughput_download_qps", size=size, conc=conc,
                                    value=succ/elapsed, doc_id=doc_id))

    print("    Latency rows:", len(rows), "| Aggregate rows:", len(agg))
    return rows, agg

def run_http(base_url: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    print("[2/3] Endpoint latency (HTTP)…")
    import requests
    s = requests.Session()
    rows: List[Dict[str, Any]] = []
    agg: List[Dict[str, Any]] = []

    for size in SIZES:
        for rep in range(REPEATS):
            doc_id = f"doc-{uuid.uuid4().hex[:12]}"
            data = make_bytes(size)

            t0 = time.perf_counter()
            r = s.post(f"{base_url}/upload",
                       data=dict(owner=OWNER, initial_grantee=GRANTEE, doc_id=doc_id, scope=SCOPE),
                       files={"file": ("data.bin", data, "application/octet-stream")}, timeout=120)
            t1 = time.perf_counter()
            rows.append(dict(ts=now_ts(), op="upload", size=size, conc=1,
                             lat_ms=1000*(t1-t0), status="ok" if r.ok else f"err_{r.status_code}", doc_id=doc_id))
            if not r.ok: continue

            t0 = time.perf_counter()
            g = s.post(f"{base_url}/grant", params=dict(owner=OWNER, doc_id=doc_id, grantee="insurance", hours=1.0, scope=SCOPE), timeout=60)
            t1 = time.perf_counter()
            rows.append(dict(ts=now_ts(), op="grant", size=size, conc=1,
                             lat_ms=1000*(t1-t0), status="ok" if g.ok else f"err_{g.status_code}", doc_id=doc_id))

            t0 = time.perf_counter()
            d = s.get(f"{base_url}/download", params=dict(actor=GRANTEE, doc_id=doc_id, purpose="read"), timeout=120)
            t1 = time.perf_counter()
            rows.append(dict(ts=now_ts(), op="download", size=size, conc=1,
                             lat_ms=1000*(t1-t0), status="ok" if d.ok else f"err_{d.status_code}", doc_id=doc_id))

            total_ms = rows[-3]["lat_ms"] + rows[-1]["lat_ms"]
            agg.append(dict(ts=now_ts(), op="total_share_time", size=size, conc=1, value_ms=total_ms, doc_id=doc_id))

            t0 = time.perf_counter()
            rv = s.post(f"{base_url}/revoke", params=dict(owner=OWNER, doc_id=doc_id, grantee="insurance"), timeout=60)
            t1 = time.perf_counter()
            rows.append(dict(ts=now_ts(), op="revoke", size=size, conc=1,
                             lat_ms=1000*(t1-t0), status="ok" if rv.ok else f"err_{rv.status_code}", doc_id=doc_id))

            for conc in CONCURRENCY:
                start = time.perf_counter()
                succ = 0
                def task():
                    try:
                        rr = s.get(f"{base_url}/download", params=dict(actor=GRANTEE, doc_id=doc_id, purpose="read"), timeout=120)
                        return rr.ok
                    except Exception:
                        return False
                with ThreadPoolExecutor(max_workers=conc) as ex:
                    futs = [ex.submit(task) for _ in range(max(1, conc*3))]
                    for fut in as_completed(futs):
                        succ += 1 if fut.result() else 0
                elapsed = max(1e-9, time.perf_counter()-start)
                agg.append(dict(ts=now_ts(), op="throughput_download_qps", size=size, conc=conc, value=succ/elapsed, doc_id=doc_id))

    print("    Latency rows:", len(rows), "| Aggregate rows:", len(agg))
    return rows, agg

def try_make_plots(latency_rows: List[Dict[str, Any]], agg_rows: List[Dict[str, Any]]):
    try:
        import matplotlib.pyplot as plt
    except Exception:
        print("[3/3] matplotlib not installed; skipping charts.")
        return

    print("[3/3] Generating charts…")
    upl = [r for r in latency_rows if r["op"] == "upload" and r["conc"] == 1]
    dnl = [r for r in latency_rows if r["op"] == "download" and r["conc"] == 1]

    def avg_by_size(rows):
        out = []
        for sz in SIZES:
            vals = [x["lat_ms"] for x in rows if x["size"] == sz]
            if vals: out.append((sz, sum(vals)/len(vals)))
        return out

    u = avg_by_size(upl)
    d = avg_by_size(dnl)

    if u:
        plt.figure(); plt.title("Upload latency vs size (ms)")
        plt.xlabel("size (bytes)"); plt.ylabel("latency (ms)")
        plt.plot([x[0] for x in u], [x[1] for x in u], marker="o")
        plt.savefig(RESULTS_DIR / "latency_upload_vs_size.png", dpi=160); plt.close()

    if d:
        plt.figure(); plt.title("Download latency vs size (ms)")
        plt.xlabel("size (bytes)"); plt.ylabel("latency (ms)")
        plt.plot([x[0] for x in d], [x[1] for x in d], marker="o")
        plt.savefig(RESULTS_DIR / "latency_download_vs_size.png", dpi=160); plt.close()

    max_size = max(SIZES)
    thr = [r for r in agg_rows if r["op"] == "throughput_download_qps" and r["size"] == max_size]
    if thr:
        xs, ys = [], []
        for c in CONCURRENCY:
            vals = [x["value"] for x in thr if x["conc"] == c]
            if vals: xs.append(c); ys.append(sum(vals)/len(vals))
        if xs:
            plt.figure(); plt.title(f"Throughput vs concurrency (size={max_size} bytes)")
            plt.xlabel("concurrency"); plt.ylabel("downloads per second")
            plt.plot(xs, ys, marker="o")
            plt.savefig(RESULTS_DIR / "throughput_vs_concurrency.png", dpi=160); plt.close()

    tot = [r for r in agg_rows if r["op"] == "total_share_time"]
    if tot:
        xs, ys = [], []
        for sz in SIZES:
            vals = [x["value_ms"] for x in tot if x["size"] == sz]
            if vals: xs.append(sz); ys.append(sum(vals)/len(vals))
        if xs:
            plt.figure(); plt.title("Total sharing time vs size (ms)")
            plt.xlabel("size (bytes)"); plt.ylabel("time (ms)")
            plt.plot(xs, ys, marker="o")
            plt.savefig(RESULTS_DIR / "total_sharing_time_vs_size.png", dpi=160); plt.close()

def main():
    global REPEATS, SIZES, CONCURRENCY
    print("== HSHB benchmark starting ==")

    import argparse
    parser = argparse.ArgumentParser(description="Benchmark HSHB prototype")
    parser.add_argument("--mode", choices=["inprocess", "http"], default="inprocess")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--repeats", type=int, default=REPEATS)
    parser.add_argument("--sizes", type=str, default=",".join(str(s) for s in SIZES))
    parser.add_argument("--concurrency", type=str, default=",".join(str(c) for c in CONCURRENCY))
    args = parser.parse_args()

    REPEATS = args.repeats
    SIZES = [int(x) for x in args.sizes.split(",") if x.strip()]
    CONCURRENCY = [int(x) for x in args.concurrency.split(",") if x.strip()]
    print(f"Mode={args.mode} sizes={SIZES} conc={CONCURRENCY} repeats={REPEATS}")

    # 1) crypto
    crypto_rows = bench_crypto_ops(repeats=100, size=max(SIZES))
    write_csv(RESULTS_DIR / "crypto_ops.csv", crypto_rows)

    # 2) endpoints
    try:
        if args.mode == "inprocess":
            latency_rows, agg_rows = run_inprocess()
        else:
            latency_rows, agg_rows = run_http(args.base_url)
    except Exception as e:
        print("[ERROR] Endpoint run failed:", repr(e))
        latency_rows, agg_rows = [], []

    write_csv(RESULTS_DIR / "endpoint_latency.csv", latency_rows)
    write_csv(RESULTS_DIR / "aggregate_metrics.csv", agg_rows)

    # 3) plots (optional)
    try_make_plots(latency_rows, agg_rows)

    print("== Done ==")
    print(f"Crypto ops:         {RESULTS_DIR/'crypto_ops.csv'}")
    print(f"Endpoint latency:   {RESULTS_DIR/'endpoint_latency.csv'}")
    print(f"Aggregate metrics:  {RESULTS_DIR/'aggregate_metrics.csv'}")

if __name__ == "__main__":
    main()
