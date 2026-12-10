#!/usr/bin/env bash
# Smoke test a running SentinelAI deployment and save a raw request transcript (JSON).
#
#   scripts/smoke_hosted.sh BASE_URL OUT.json            # curl-style suite, no billed call
#   scripts/smoke_hosted.sh BASE_URL OUT.json --ask "Q"  # one analyst question (may be billed)
#
# Every request is recorded with its UTC timestamp, elapsed time, status, full response headers
# (session cookie value redacted, flags kept) and body (JSON as-is; HTML/JS/CSS as length,
# sha256 and a short prefix). Exit code 1 if any check fails. Needs only Python 3 stdlib.
set -euo pipefail
[ $# -ge 2 ] || { echo "usage: $0 BASE_URL OUT.json [--ask QUESTION]" >&2; exit 2; }
exec "${PYTHON:-python3}" - "$@" <<'PY'
import hashlib, json, re, sys, time, urllib.error, urllib.request
from datetime import UTC, datetime

base, out = sys.argv[1].rstrip("/"), sys.argv[2]
ask = sys.argv[4] if len(sys.argv) > 4 and sys.argv[3] == "--ask" else None
https = base.startswith("https://")
FOREIGN = "https://foreign.example"
log, checks = [], []


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


opener = urllib.request.build_opener(NoRedirect)


def redact_cookie(v: str) -> str:
    return re.sub(r"^(\w+)=[^;]*", r"\1=<redacted>", v)


def req(method, path, jar=None, body=None, origin=None, note=""):
    hdrs = {"Accept": "*/*", "User-Agent": "sentinel-smoke/1"}
    if body is not None:
        hdrs["Content-Type"] = "application/json"
    if origin:
        hdrs["Origin"] = origin
    if jar is not None and jar.get("sid"):
        hdrs["Cookie"] = f"sid={jar['sid']}"
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(base + path, data=data, method=method, headers=hdrs)
    t_utc = datetime.now(UTC).isoformat(timespec="milliseconds")
    t0 = time.perf_counter()
    try:
        resp = opener.open(r, timeout=60)
        status, headers, raw = resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as e:
        status, headers, raw = e.code, e.headers, e.read()
    ms = round((time.perf_counter() - t0) * 1000, 1)
    hlist = [[k, redact_cookie(v) if k.lower() == "set-cookie" else v] for k, v in headers.items()]
    for k, v in headers.items():
        if k.lower() == "set-cookie" and jar is not None and v.startswith("sid="):
            jar["sid"] = v.split(";", 1)[0][4:]
    ctype = headers.get("content-type", "")
    if "json" in ctype:
        try:
            shown = json.loads(raw)
        except ValueError:
            shown = raw[:500].decode("utf-8", "replace")
    else:
        shown = {"length": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                 "prefix": raw[:160].decode("utf-8", "replace")}
    sent = {k: ("sid=<redacted>" if k == "Cookie" else v) for k, v in hdrs.items()}
    entry = {"seq": len(log) + 1, "t_utc": t_utc, "note": note, "method": method, "path": path,
             "request_headers": sent, "request_body": body, "status": status, "elapsed_ms": ms,
             "response_headers": hlist, "body": shown}
    log.append(entry)
    return entry, raw


def check(name, ok, observed, seq):
    checks.append({"check": name, "pass": bool(ok), "observed": observed, "request_seq": seq})


def ctype(e):
    return next((v for k, v in e["response_headers"] if k.lower() == "content-type"), "")


A, B = {}, {}  # two independent cookie jars = two anonymous viewers
step_path = "/api/v1/missions/{}/replay/step"

e, _ = req("GET", "/api/health", note="first request; timing reported, not called a cold start")
h = e["body"] if isinstance(e["body"], dict) else {}
check("health 200 status ok", e["status"] == 200 and h.get("status") == "ok", h, e["seq"])

if ask is None:
    e, raw = req("GET", "/", note="SPA index")
    check("index 200 html", e["status"] == 200 and "text/html" in ctype(e), ctype(e), e["seq"])
    js = re.findall(rb'/assets/[\w.-]+\.js', raw)
    if js:
        e2, _ = req("GET", js[0].decode(), note="hashed SPA bundle")
        check("SPA bundle 200 javascript", e2["status"] == 200 and "javascript" in ctype(e2), ctype(e2), e2["seq"])
    else:
        check("SPA bundle referenced by index", False, "no /assets/*.js in index", e["seq"])
    for p in ("/incidents", "/frames", "/analyst"):
        e, _ = req("GET", p, note="deep link")
        check(f"deep link {p} 200 html", e["status"] == 200 and "text/html" in ctype(e), ctype(e), e["seq"])
    for p, kind in (("/cesiumStatic/Workers/createRectangleGeometry.js", "javascript"),
                    ("/cesiumStatic/Widgets/widgets.css", "css"),
                    ("/cesiumStatic/Assets/approximateTerrainHeights.json", "json")):
        e, _ = req("GET", p, note="Cesium static asset")
        check(f"Cesium {p} 200 {kind}", e["status"] == 200 and kind in ctype(e), ctype(e), e["seq"])
    for p in ("/api/v1/does-not-exist", "/assets/does-not-exist-0000.js", "/cesiumStatic/Workers/nope.js"):
        e, _ = req("GET", p, note="real 404, never SPA HTML")
        check(f"404 {p} not html", e["status"] == 404 and "text/html" not in ctype(e), [e["status"], ctype(e)], e["seq"])
    e, _ = req("GET", "/api/v1/scenarios", jar=A)
    check("scenarios 200", e["status"] == 200, e["status"], e["seq"])

scenario = "D2" if ask else "D3"
e, _ = req("POST", "/api/v1/missions", jar=A, body={"scenario_id": scenario}, origin=base, note="mission create")
check("mission create 201", e["status"] == 201, e["status"], e["seq"])
sc = next((v for k, v in e["response_headers"] if k.lower() == "set-cookie"), "")
flags = {"HttpOnly": "httponly" in sc.lower(), "SameSite=lax": "samesite=lax" in sc.lower(),
         "Secure": "secure" in sc.lower()}
check("cookie HttpOnly + SameSite=lax" + (" + Secure (https)" if https else ""),
      flags["HttpOnly"] and flags["SameSite=lax"] and (flags["Secure"] or not https), flags, e["seq"])
m = e["body"]["mission"]
mid, rev = m["mission_id"], m["revision"]

if ask is None:
    body = {"request_id": "smoke-step-0001", "expected_revision": rev, "frames": 20}
    e, _ = req("POST", step_path.format(mid), jar=A, body=body, origin=base, note="first step")
    check("step 200", e["status"] == 200, e["status"], e["seq"])
    first = e["body"]
    e, _ = req("POST", step_path.format(mid), jar=A, body=body, origin=base, note="same request id again")
    check("repeat request id is idempotent (same response)", e["status"] == 200 and e["body"] == first,
          e["status"], e["seq"])
    e, _ = req("POST", step_path.format(mid), jar=A, origin=base, note="stale expected_revision",
               body={"request_id": "smoke-step-0002", "expected_revision": rev, "frames": 20})
    check("stale revision 409", e["status"] == 409, e["status"], e["seq"])
    rev = first["snapshot"]["mission"]["revision"]
    e, _ = req("POST", step_path.format(mid), jar=A, origin=FOREIGN, note="foreign Origin",
               body={"request_id": "smoke-step-0003", "expected_revision": rev, "frames": 20})
    check("foreign Origin 403", e["status"] == 403, e["status"], e["seq"])
    e, _ = req("GET", f"/api/v1/missions/{mid}", jar=B, note="other viewer reads this mission")
    check("cross-session 404", e["status"] == 404, e["status"], e["seq"])
    snap = first["snapshot"]
else:
    snap = None

for i in range(60):  # bounded replay to the end
    if snap is not None and snap["done"]:
        break
    e, _ = req("POST", step_path.format(mid), jar=A, origin=base, note="replay to end",
               body={"request_id": f"smoke-run-{i:04d}", "expected_revision": rev, "frames": 20})
    if e["status"] != 200:
        check("replay step 200", False, e["status"], e["seq"])
        break
    snap = e["body"]["snapshot"]
    rev = snap["mission"]["revision"]
check("replay reached the end", bool(snap and snap["done"]), snap and snap["done"], len(log))

if ask is None:
    e, _ = req("GET", f"/api/v1/missions/{mid}/alerts", jar=A, note="anonymous flow: alerts")
    items = e["body"].get("items", []) if isinstance(e["body"], dict) else []
    rules = [a["rule_id"] for a in items]
    check("alert raised (D3 night_loitering)", "night_loitering" in rules, rules, e["seq"])
    if items:
        e, _ = req("GET", f"/api/v1/missions/{mid}/alerts/{items[0]['alert_id']}", jar=A, note="alert detail")
        ev = [x["ref"] for x in e["body"]["alert"]["evidence"]] if e["status"] == 200 else []
        check("alert detail lists evidence", e["status"] == 200 and len(ev) > 0, ev, e["seq"])
        if ev:
            e, _ = req("GET", f"/api/v1/missions/{mid}/frames/{ev[-1]}", jar=A, note="open evidence frame")
            check("evidence frame 200", e["status"] == 200, e["status"], e["seq"])
    e, _ = req("GET", f"/api/v1/missions/{mid}/frames?object_type=person", jar=A, note="search frames by object")
    check("frame search object_type=person total > 0", e["status"] == 200 and e["body"].get("total", 0) > 0,
          e["body"].get("total"), e["seq"])
    e, _ = req("GET", f"/api/v1/missions/{mid}/frames?keyword=jacket", jar=A, note="search frames by keyword")
    check("frame search keyword=jacket total > 0", e["status"] == 200 and e["body"].get("total", 0) > 0,
          e["body"].get("total"), e["seq"])
else:
    e, _ = req("POST", f"/api/v1/missions/{mid}/analyst/query", jar=A, origin=base, note="the one analyst question",
               body={"question": ask, "request_id": "smoke-ask-0001"})
    b = e["body"] if isinstance(e["body"], dict) else {}
    check("analyst 200", e["status"] == 200, e["status"], e["seq"])
    check("analyst mode llm (no fallback)", b.get("mode") == "llm" and not b.get("fallback_reason"),
          {k: b.get(k) for k in ("mode", "provider", "fallback_reason", "input_tokens", "output_tokens")}, e["seq"])

doc = {"base_url": base, "run_started_utc": log[0]["t_utc"], "run_ended_utc": log[-1]["t_utc"],
       "mode": "ask" if ask else "suite", "health_reasoning": {k: h.get(k) for k in
       ("version", "reasoning_mode", "reasoning_provider", "reasoning_reason")},
       "checks_passed": sum(c["pass"] for c in checks), "checks_total": len(checks),
       "checks": checks, "transcript": log}
with open(out, "w", encoding="utf-8") as f:
    json.dump(doc, f, indent=1, ensure_ascii=False)
    f.write("\n")
for c in checks:
    print(("PASS " if c["pass"] else "FAIL ") + c["check"])
print(f"{doc['checks_passed']}/{doc['checks_total']} checks; first request {log[0]['elapsed_ms']} ms; "
      f"health reasoning {doc['health_reasoning']}")
sys.exit(0 if doc["checks_passed"] == doc["checks_total"] else 1)
PY
