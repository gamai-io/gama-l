#!/usr/bin/env python3
"""Live status page: real HTTP checks, written to static files, no uptime service.

The previous /status proxied to an Uptime Kuma instance on a machine that has been offline for 38 days,
so the page was a 502 with a broken redirect. This replaces it with the only kind of status page we can
honestly serve: a list of things we actually check, each with the code and the time we saw it. When a
check fails the line says FAILED; it never averages failures away.
"""
from __future__ import annotations

import json
import os
import re
import socket
import ssl
import time
import urllib.error
import urllib.request

WEB = "/opt/gamai/web/status"
UA = "gama-status/1 (+https://gamai.io/status)"
TIMEOUT = 8

CHECKS = [
    ("Website", "https://gamai.io/", "the front page"),
    ("Agent page", "https://gamai.io/agent", "pip install gama-l"),
    ("Bundle verifier", "https://gamai.io/gama-l-verify.html", "verify a .gamab or a .ots anchor in the browser"),
    ("security.txt", "https://gamai.io/.well-known/security.txt", "how to report a vulnerability"),
    ("PyPI metadata", "https://pypi.org/pypi/gama-l/json", "latest published version"),
    ("Sigstore Rekor", "https://rekor.sigstore.dev/api/v1/log", "public transparency log"),
]

STATED = re.compile(r"gama-l\s+(\d+\.\d+\.\d+)")


def stated_version(html: str) -> str:
    """The version the site claims, so a page that has drifted is a failing line and not a surprise."""
    found = STATED.search(html)
    return found.group(1) if found else ""



def probe(url: str) -> dict:
    started = time.time()
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            body = response.read(200000)
            code = response.status
    except urllib.error.HTTPError as exc:
        return {"ok": False, "code": exc.code, "ms": round((time.time() - started) * 1000), "note": str(exc.reason)[:80]}
    except (urllib.error.URLError, socket.timeout, ssl.SSLError, OSError) as exc:
        return {"ok": False, "code": 0, "ms": round((time.time() - started) * 1000), "note": str(exc)[:80]}
    return {"ok": 200 <= code < 400, "code": code, "ms": round((time.time() - started) * 1000),
            "body": body}


def latest_version() -> tuple[str, int]:
    """The version PyPI reports, and the provenance code for that exact wheel."""
    try:
        with urllib.request.urlopen(urllib.request.Request(
                "https://pypi.org/pypi/gama-l/json", headers={"User-Agent": UA}), timeout=TIMEOUT) as response:
            data = json.load(response)
        version = data["info"]["version"]
        wheel = "gama_l-%s-py3-none-any.whl" % version.replace("-", "_")
        url = "https://pypi.org/integrity/gama-l/%s/%s/provenance" % (version, wheel)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}),
                                        timeout=TIMEOUT) as response:
                return version, response.status
        except urllib.error.HTTPError as exc:
            return version, exc.code
    except Exception:
        return "", 0


def render(rows: list[dict], version: str, provenance: int, now: float) -> str:
    failed = [row for row in rows if not row["ok"]]
    state = "all green" if not failed and provenance == 200 else "degraded"
    colour = "#1a7f37" if state == "all green" else "#b54708"
    lines = []
    for row in rows:
        badge = "ok" if row["ok"] else "FAILED"
        lines.append(
            "<tr><td>%s</td><td class=\"%s\">%s</td><td>%s</td><td>%s ms</td><td><code>%s</code></td></tr>"
            % (row["label"], "ok" if row["ok"] else "bad", badge, row["what"],
               row["ms"], row["code"] or row.get("note", "")))
    provenance_row = (
        "<tr><td>PEP 740 provenance</td><td class=\"%s\">%s</td><td>signed statement for %s</td>"
        "<td>—</td><td><code>%s</code></td></tr>"
        % ("ok" if provenance == 200 else "bad", "ok" if provenance == 200 else "MISSING", version or "unknown",
           provenance))
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>GAMA status</title>
<style>
:root{color-scheme:light dark}
body{font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;max-width:860px;margin:40px auto;padding:0 20px}
h1{font-size:22px;margin:0 0 6px}
.state{display:inline-block;padding:3px 10px;border-radius:999px;color:#fff;background:%s;font-size:13px}
table{width:100%%;border-collapse:collapse;margin-top:22px}
th,td{text-align:left;padding:9px 8px;border-bottom:1px solid rgba(128,128,128,.25);vertical-align:top}
th{font-size:12px;text-transform:uppercase;letter-spacing:.05em;opacity:.65}
td.ok{color:#1a7f37;font-weight:600}
td.bad{color:#b42318;font-weight:600}
code{font-size:12px;opacity:.8}
footer{margin-top:26px;font-size:13px;opacity:.7}
a{color:inherit}
</style></head><body>
<h1>GAMA status</h1>
<p><span class="state">%s</span> &nbsp;checked %s UTC — these are real requests, not a dashboard average.
If a line says FAILED it is failing now.</p>
<table>
<thead><tr><th>Component</th><th>State</th><th>What it is</th><th>Latency</th><th>Code</th></tr></thead>
<tbody>
%s
%s
</tbody></table>
<footer>
Machine-readable: <a href="status.json">status.json</a> · checked every 15 minutes by a systemd timer on the
web host · CI history lives in <a href="https://github.com/gamai-io/gama-l/actions">GitHub Actions</a>.
</footer>
</body></html>
""" % (colour, state, time.strftime("%Y-%m-%d %H:%M", time.gmtime(now)), "\n".join(lines), provenance_row)


def main() -> int:
    now = time.time()
    rows = []
    for label, url, what in CHECKS:
        result = probe(url)
        rows.append({"label": label, "url": url, "what": what, "ok": result["ok"],
                     "code": result["code"], "ms": result["ms"], "note": result.get("note", "")})
    version, provenance = latest_version()
    # A page that still advertises an older release is a false claim, so it is checked, not remembered.
    page = probe("https://gamai.io/agent")
    claimed = stated_version(page["body"].decode("utf-8", "replace")) if page.get("body") else ""
    if page["ok"]:
        rows.append({"label": "Site version", "url": "https://gamai.io/agent",
                     "what": "the page states the same release PyPI has",
                     "ok": not claimed or claimed == version,
                     "code": claimed or "not stated", "ms": page["ms"],
                     "note": "" if not claimed else ("same" if claimed == version
                                                    else "site says %s, PyPI has %s" % (claimed, version))})
    os.makedirs(WEB, exist_ok=True)
    html = render(rows, version, provenance, now)
    with open(os.path.join(WEB, "index.html"), "w", encoding="utf-8") as handle:
        handle.write(html)
    with open(os.path.join(WEB, "status.json"), "w", encoding="utf-8") as handle:
        json.dump({"checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
                   "state": "all green" if all(row["ok"] for row in rows) and provenance == 200 else "degraded",
                   "version": version, "provenance_http": provenance,
                   "checks": [{k: v for k, v in row.items()} for row in rows]},
                  handle, indent=1)
        handle.write("\n")
    bad = [row["label"] for row in rows if not row["ok"]]
    print("status: %s%s" % ("ok" if not bad and provenance == 200 else "degraded",
                            "" if not bad else " | failing: " + ", ".join(bad)))
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
