#!/usr/bin/env python3
"""Push the santa-2026-elf-calculator repo to GitHub via the REST API.

Same surrogate auth as ~/workspace/tools/gh-full.py (no raw credentials
on disk). Creates the repo if missing, then uploads every file with the
"create or update file contents" endpoint.
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.request

for _dc in ("/opt/muse/skills/custom-connector-setup/bin",
            "/opt/hatch/workflow-skills/custom-connector-setup/bin"):
    if os.path.isdir(_dc):
        sys.path.insert(0, _dc)
import dynamic_credentials as dc

BASE = "https://api.github.com"
REPO_DIR = os.path.expanduser("~/bounty/asta/santa")
REPO = "santa-2026-elf-calculator"
SKIP_DIRS = {"__pycache__", ".git", ".venv"}
SKIP_FILES = {".DS_Store"}


def api(method, path, data=None):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Accept": "application/vnd.github+json",
                 "User-Agent": "muse-github-skill/1.0",
                 "X-GitHub-Api-Version": "2022-11-28"},
        method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    dc.add_surrogate_to_request(req, "custom.github", allowed_hosts=["api.github.com"])
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, dc.read_json_response(r)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"message": raw[:300]}


def collect_files():
    out = []
    for root, dirs, files in os.walk(REPO_DIR):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if f in SKIP_FILES:
                continue
            full = os.path.join(root, f)
            rel = os.path.relpath(full, REPO_DIR)
            out.append((rel, full))
    return sorted(out)


def main():
    status, me = api("GET", "/user")
    assert status == 200, f"GET /user failed: {status} {me}"
    login = me["login"]
    print(f"authenticated as: {login}")

    status, repo = api("GET", f"/repos/{login}/{REPO}")
    if status == 404:
        status, repo = api("POST", "/user/repos", {
            "name": REPO,
            "description": "Elf Calculator solver for Kaggle Santa 2026: shortest arithmetic programs (+,-,*,/) for 1,000 puzzles — beam search + factorisation + independent referee.",
            "private": False,
            "has_issues": True,
            "has_wiki": False,
            "auto_init": False,
        })
        assert status in (200, 201), f"create repo failed: {status} {repo}"
        print(f"created repo: {repo['html_url']}")
    else:
        assert status == 200, f"GET repo failed: {status} {repo}"
        print(f"repo exists: {repo['html_url']}")

    for rel, full in collect_files():
        with open(full, "rb") as fh:
            content = base64.b64encode(fh.read()).decode()
        status, cur = api("GET", f"/repos/{login}/{REPO}/contents/{rel}")
        sha = cur.get("sha") if status == 200 else None
        data = {"message": f"Add {rel}", "content": content, "branch": "main"}
        if sha:
            data["sha"] = sha
            data["message"] = f"Update {rel}"
        status, resp = api("PUT", f"/repos/{login}/{REPO}/contents/{rel}", data)
        assert status in (200, 201), f"PUT {rel} failed: {status} {resp}"
        print(f"uploaded {rel} ({status})")
    print(f"done: https://github.com/{login}/{REPO}")


if __name__ == "__main__":
    main()
