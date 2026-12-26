"""Minimal Kaggle kernels client for running local-model measurements on Kaggle GPUs.

Talks to the RPC endpoints under https://www.kaggle.com/api/v1/<service>/<method>. It sends no credential itself: in the
research container the network proxy adds it. The account name is read from the API at run time and never written to
the repository.

    python -m bench.optimizer_lab.kaggle_client push SLUG TITLE SCRIPT [--gpu] [--internet]
    python -m bench.optimizer_lab.kaggle_client status SLUG
    python -m bench.optimizer_lab.kaggle_client log SLUG
    python -m bench.optimizer_lab.kaggle_client fetch SLUG DEST
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

BASE = "https://www.kaggle.com/api/v1"
SERVICE = "kernels.KernelsApiService"


def call(method, body, service=SERVICE):
    req = urllib.request.Request(f"{BASE}/{service}/{method}", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        raw = resp.read()
    return json.loads(raw) if raw.strip() else {}


def username():
    kernels = call("ListKernels", {"group": "PROFILE", "pageSize": 20}).get("kernels", [])
    names = {k["ref"].split("/")[0] for k in kernels if "/" in k.get("ref", "")}
    if len(names) != 1:
        raise SystemExit("cannot determine the Kaggle account name from its own kernels")
    return names.pop()


def push(slug, title, script, gpu=True, internet=True, timeout_s=None, shape="NvidiaTeslaT4"):
    body = {"slug": f"{username()}/{slug}", "newTitle": title, "text": Path(script).read_text(), "language": "python",
            "kernelType": "script", "isPrivate": True, "enableGpu": gpu, "enableTpu": False, "enableInternet": internet,
            "datasetDataSources": [], "competitionDataSources": [], "kernelDataSources": [], "modelDataSources": [],
            "categoryIds": []}
    if gpu:
        body["machineShape"] = shape  # the server decides the real accelerator (NvidiaTeslaT4 has given one T4)
    if timeout_s:
        body["sessionTimeoutSeconds"] = int(timeout_s)
    return call("SaveKernel", body)


def status(slug):
    out = call("GetKernelSessionStatus", {"userName": username(), "kernelSlug": slug})
    return out if out.get("status") else {**out, "status": "QUEUED"}   # QUEUED is enum 0, omitted from the JSON


def outputs(slug):
    files, token = [], None
    while True:
        body = {"userName": username(), "kernelSlug": slug, "pageSize": 200}
        if token:
            body["pageToken"] = token
        page = call("ListKernelSessionOutput", body)
        files += page.get("files", [])
        token = page.get("nextPageToken")
        if not token:
            return page.get("log", ""), files


def fetch(slug, dest):
    log, files = outputs(slug)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "kernel.log").write_text(log if isinstance(log, str) else json.dumps(log))
    for f in files:
        target = dest / f["fileName"]
        target.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(f["url"], timeout=300) as resp:
            target.write_bytes(resp.read())
    return [f["fileName"] for f in files]


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("push")
    p.add_argument("slug"), p.add_argument("title"), p.add_argument("script")
    p.add_argument("--no-gpu", action="store_true"), p.add_argument("--no-internet", action="store_true")
    p.add_argument("--timeout", type=int)
    p.add_argument("--shape", default="NvidiaTeslaT4", help="accelerator id, e.g. NvidiaTeslaT4, NvidiaL4, NvidiaL4X1")
    for name in ("status", "log"):
        sub.add_parser(name).add_argument("slug")
    f = sub.add_parser("fetch")
    f.add_argument("slug"), f.add_argument("dest")
    args = parser.parse_args()
    if args.cmd == "push":
        out = push(args.slug, args.title, args.script, gpu=not args.no_gpu, internet=not args.no_internet, timeout_s=args.timeout,
                   shape=args.shape)
        print(json.dumps({k: out.get(k) for k in ("versionNumber", "error", "invalidTags", "invalidDatasetSources")}))
    elif args.cmd == "status":
        print(json.dumps(status(args.slug)))
    elif args.cmd == "log":
        log, _ = outputs(args.slug)
        sys.stdout.write(log if isinstance(log, str) else json.dumps(log))
    else:
        print(json.dumps(fetch(args.slug, args.dest)))


if __name__ == "__main__":
    main()
