"""Print TestFlight crash reports for one app: the build, device model, iOS version, why
it stopped and the crashed thread's frames. Nothing personal (comments, device names,
emails) is printed, since the workflow's log is public."""
import json, os, re, sys, time

import jwt
import requests

target = json.load(open(sys.argv[1]))
bundle = target["bundle_id"]
limit = int(target.get("limit", 5))

key = json.loads(os.environ["APP_STORE_KEY"])
key_id, issuer = key["key_id"].strip(), key["issuer_id"].strip()
print(f"::add-mask::{key_id}")
print(f"::add-mask::{issuer}")
pem = key["key"].replace("\\n", "\n").strip() + "\n"
now = int(time.time())
token = jwt.encode({"iss": issuer, "iat": now, "exp": now + 900, "aud": "appstoreconnect-v1"}, pem,
                   algorithm="ES256", headers={"kid": key_id, "typ": "JWT"})
H = {"Authorization": f"Bearer {token}"}
API = "https://api.appstoreconnect.apple.com"


def get(path, **params):
    r = requests.get(API + path, headers=H, params=params, timeout=60)
    if r.status_code != 200:
        print(f"::warning::{path}: HTTP {r.status_code}: {r.text[:300]}")
        return None
    return r.json()


apps = get("/v1/apps", **{"filter[bundleId]": bundle})
if not apps or not apps["data"]:
    sys.exit(f"no app with bundle id {bundle}")
app = apps["data"][0]["id"]

builds = get(f"/v1/builds", **{"filter[app]": app, "sort": "-uploadedDate", "limit": 5,
                               "fields[builds]": "version,uploadedDate,processingState"})
build_version = {}
for b in (builds or {}).get("data", []):
    a = b["attributes"]
    build_version[b["id"]] = a.get("version")
    print(f"build {a.get('version')} uploaded {a.get('uploadedDate')} state {a.get('processingState')}")

subs = get(f"/v1/apps/{app}/betaFeedbackCrashSubmissions", sort="-createdDate", limit=limit, include="build")
items = (subs or {}).get("data", [])
print(f"\n{len(items)} crash report(s) sent from TestFlight")

KEEP = re.compile(r"^(Incident|Hardware Model|Version|Code Type|OS Version|Exception Type|Exception Codes|"
                  r"Exception Subtype|Exception Note|Termination Reason|Termination Description|Triggered by Thread|"
                  r"Crashed Thread|Application Specific Information|Date/Time|Launch Time)\b")
for s in items:
    a = s["attributes"]
    rel = s.get("relationships", {}).get("build", {}).get("data") or {}
    print("\n" + "=" * 72)
    print(f"sent {a.get('createdDate')} build {build_version.get(rel.get('id'), rel.get('id'))} "
          f"device {a.get('deviceModel')} iOS {a.get('osVersion')} locale {a.get('locale')}")
    log = get(f"/v1/betaFeedbackCrashSubmissions/{s['id']}/crashLog")
    text = ((log or {}).get("data") or {}).get("attributes", {}).get("logText") or ""
    if not text:
        print("(no crash log attached)")
        continue
    lines = text.splitlines()
    # Header facts, then the crashed (or triggering) thread's frames, then the
    # Application Specific Information block, which carries abort messages.
    for ln in lines:
        if KEEP.match(ln.strip()):
            print(ln.rstrip()[:300])
    crashed = None
    for i, ln in enumerate(lines):
        if re.match(r"^Thread \d+ (name: .*)?Crashed", ln) or re.match(r"^Thread \d+ Crashed", ln):
            crashed = i
            break
    if crashed is None:
        # .ips JSON format: print the faulting thread's frames from the JSON body.
        try:
            body = json.loads(text.split("\n", 1)[1]) if text.lstrip().startswith("{") else None
        except Exception:
            body = None
        if body:
            exc = body.get("exception", {})
            print(f"exception {exc.get('type')} {exc.get('signal')} {exc.get('subtype','')}")
            print(f"termination {json.dumps(body.get('termination', {}))[:600]}")
            asi = body.get("asi")
            if asi:
                print(f"asi {json.dumps(asi)[:1500]}")
            imgs = body.get("usedImages", [])
            ft = body.get("faultingThread", 0)
            th = body.get("threads", [])[ft] if body.get("threads") else {}
            for k, fr in enumerate(th.get("frames", [])[:40]):
                img = imgs[fr.get("imageIndex", 0)] if imgs else {}
                print(f"{k:2d} {img.get('name','?'):28s} {fr.get('symbol','')} +{fr.get('symbolLocation','')} (off {fr.get('imageOffset')})")
        else:
            print("\n".join(l[:300] for l in lines[:120]))
        continue
    for ln in lines[crashed:crashed + 45]:
        if not ln.strip():
            break
        print(ln.rstrip()[:300])
