#!/usr/bin/env python3
"""Open pull requests on shrincsnet/shrincs.review for branches queued in the fork.

Runs on the operator's own machine with their existing `gh` login. It reads
queue/*.json on the `pr-queue` branch of the fork; each file is
{"head": "<branch in the fork>", "title": "...", "body": "..."}.
For each entry with no pull request yet, it opens one from OWNER:<head> into
UPSTREAM main. It does nothing else: no pushes, no merges, no other repository.
Queue files are read as data only; nothing in them is executed.

Usage:  python3 open_prs.py          (checks every 60 s until stopped with Ctrl-C)
        python3 open_prs.py --once   (one pass, then exit)
"""
import base64, json, os, re, subprocess, sys, tempfile, time
from urllib.parse import quote

UPSTREAM = "shrincsnet/shrincs.review"
OWNER = "jstreanor"
FORK = OWNER + "/shrincs.review"
INTERVAL = int(os.environ.get("INTERVAL", "60"))
HEAD_OK = re.compile(r"^[A-Za-z0-9._/-]{1,120}$")
NAME_OK = re.compile(r"^[A-Za-z0-9._-]{1,120}\.json$")


def gh(*args):
    r = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def once():
    rc, out, err = gh("api", f"repos/{FORK}/contents/queue?ref=pr-queue")
    if rc:
        print("cannot read the queue:", err[:200])
        return
    for item in json.loads(out):
        name = item.get("name", "")
        if not NAME_OK.match(name):
            continue
        rc, out, err = gh("api", f"repos/{FORK}/contents/queue/{name}?ref=pr-queue")
        if rc:
            print("cannot read", name, err[:200])
            continue
        try:
            d = json.loads(base64.b64decode(json.loads(out)["content"]).decode("utf-8"))
            head, title, body = d["head"], d["title"], d["body"]
        except Exception as e:
            print("skipped (bad entry):", name, e)
            continue
        if not (isinstance(head, str) and HEAD_OK.match(head) and isinstance(title, str)
                and 0 < len(title) <= 200 and isinstance(body, str) and len(body) <= 60000):
            print("skipped (bad fields):", name)
            continue
        rc, out, err = gh("api", f"repos/{UPSTREAM}/pulls?state=all&head={quote(OWNER + ':' + head, safe='')}")
        if rc:
            print("cannot check for an existing pull request:", head, err[:200])
            continue
        if json.loads(out or "[]"):
            continue  # already opened
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
            f.write(body)
            path = f.name
        try:
            rc, out, err = gh("api", "-X", "POST", f"repos/{UPSTREAM}/pulls",
                              "-f", "title=" + title, "-f", f"head={OWNER}:{head}",
                              "-f", "base=main", "-F", "body=@" + path)
        finally:
            os.unlink(path)
        stamp = time.strftime("%H:%M:%S")
        if rc == 0:
            pr = json.loads(out)
            print(stamp, "opened", "#%s" % pr.get("number"), head, pr.get("html_url"))
        else:
            print(stamp, "FAILED", head, (out or err)[:400])


if __name__ == "__main__":
    if "--once" in sys.argv:
        once()
        sys.exit(0)
    print(f"Watching {FORK} (branch pr-queue) every {INTERVAL}s. Ctrl-C to stop.")
    while True:
        try:
            once()
        except Exception as e:  # keep running through network hiccups
            print("error:", e)
        time.sleep(INTERVAL)
