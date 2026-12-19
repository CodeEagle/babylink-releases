"""Print the parts of an .ips crash report that say why the app stopped: the exception,
the termination reason, the abort message and the crashed thread's frames."""
import json, sys

text = open(sys.argv[1]).read()
head, _, rest = text.partition("\n")
try:
    body = json.loads(rest)
except Exception:
    print(text[:6000]); sys.exit(0)
print("exception:", json.dumps(body.get("exception", {})))
print("termination:", json.dumps(body.get("termination", {}))[:800])
if body.get("asi"):
    print("asi:", json.dumps(body["asi"])[:2000])
if body.get("ktriageinfo"):
    print("ktriage:", body["ktriageinfo"][:800])
imgs = body.get("usedImages", [])
ft = body.get("faultingThread", 0)
th = (body.get("threads") or [{}])[ft]
print(f"faulting thread {ft} {th.get('name','')} {th.get('queue','')}")
ts = th.get("threadState", {})
regs = {k: (hex(v["value"]) if isinstance(v, dict) and "value" in v else v) for k, v in ts.items() if k in ("sp", "fp", "lr", "pc")}
print("registers:", regs)
if body.get("vmRegionInfo"):
    print("vmRegionInfo:", body["vmRegionInfo"][:1500])
for k, fr in enumerate(th.get("frames", [])[:50]):
    img = imgs[fr.get("imageIndex", 0)] if imgs else {}
    print(f"{k:2d} {img.get('name','?'):30s} {fr.get('symbol','')} +{fr.get('symbolLocation','')} off={fr.get('imageOffset')}")
