import argparse
import csv
import json
import math
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path


def percentile_95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, math.ceil(0.95 * len(ordered)) - 1)
    return round(ordered[idx], 2)


def send_one(url: str, group_code: str, submission_key: str, timeout: float = 5.0) -> dict:
    payload = json.dumps({"group_code": group_code, "submission_key": submission_key}).encode("utf-8")
    req = urllib.request.Request(
        url=f"{url.rstrip('/')}/submissions",
        data=payload,
        headers={"Content-Type": "application/json", "X-Request-ID": str(uuid.uuid4())},
        method="POST",
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            body = json.loads(resp.read().decode("utf-8"))
            return {
                "status": resp.status,
                "elapsed_ms": round(elapsed_ms, 2),
                "no_response": False,
                "submission_id": body.get("id"),
            }
    except urllib.error.HTTPError as exc:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        sub_id = None
        try:
            body = json.loads(exc.read().decode("utf-8"))
            sub_id = body.get("id")
        except Exception:
            pass
        return {
            "status": exc.code,
            "elapsed_ms": round(elapsed_ms, 2),
            "no_response": False,
            "submission_id": sub_id,
        }
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return {
            "status": None,
            "elapsed_ms": round(elapsed_ms, 2),
            "no_response": True,
            "submission_id": None,
            "error": str(exc),
        }


def run_series(run_name: str, v1_url: str, v2_url: str, total: int, v2_every: int, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    run_tag = f"{run_name}-{uuid.uuid4().hex[:6]}"
    rows = []

    for i in range(1, total + 1):
        use_v2 = (v2_every > 0) and (i % v2_every == 0)
        target_ver = "v2" if use_v2 else "v1"
        target_url = v2_url if use_v2 else v1_url
        key = f"{run_tag}-{i:03d}"

        res = send_one(target_url, group_code="SE-01", submission_key=key)
        rows.append(
            {
                "index": i,
                "run": run_name,
                "target_version": target_ver,
                "submission_key": key,
                "status": res["status"],
                "no_response": res["no_response"],
                "elapsed_ms": res["elapsed_ms"],
                "submission_id": res["submission_id"],
            }
        )

    csv_path = out_dir / f"{run_name}_results.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "index",
                "run",
                "target_version",
                "submission_key",
                "status",
                "no_response",
                "elapsed_ms",
                "submission_id",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)

    sli_good = sum(
        1 for r in rows if (not r["no_response"]) and r["status"] == 201 and r["elapsed_ms"] <= 1000.0
    )
    sli_pct = round((sli_good / len(rows)) * 100.0, 2) if rows else 0.0

    print(f"=== Run: {run_name} | Total: {len(rows)} | SLI (201 & <=1000ms): {sli_pct}% (SLO >= 99%) ===")
    for ver in ("v1", "v2"):
        sub = [r for r in rows if r["target_version"] == ver]
        if not sub:
            continue
        count_5xx = sum(
            1 for r in sub if (not r["no_response"]) and isinstance(r["status"], int) and 500 <= r["status"] < 600
        )
        count_no_resp = sum(1 for r in sub if r["no_response"])
        err_rate = round(((count_5xx + count_no_resp) / len(sub)) * 100.0, 2)
        responded_times = [r["elapsed_ms"] for r in sub if not r["no_response"]]
        p95 = percentile_95(responded_times)
        print(
            f"  {ver}: attempts={len(sub)}, 5xx={count_5xx}, no_response={count_no_resp}, "
            f"error_rate={err_rate}%, p95={p95}ms"
        )
    print(f"Saved CSV: {csv_path}\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-name", required=True)
    parser.add_argument("--v1-url", default="http://127.0.0.1:8081")
    parser.add_argument("--v2-url", default="http://127.0.0.1:8082")
    parser.add_argument("--total", type=int, default=200)
    parser.add_argument("--v2-every", type=int, default=10, help="Send every Nth request to v2 (0 = none to v2)")
    parser.add_argument("--out-dir", default="reports")
    args = parser.parse_args()
    run_series(args.run_name, args.v1_url, args.v2_url, args.total, args.v2_every, Path(args.out_dir))


if __name__ == "__main__":
    main()