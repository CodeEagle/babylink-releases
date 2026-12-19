"""Count the top-level bindings of a Bun IIFE bundle (the guest's .pocket-build/app.js).
QuickJS keeps every binding of a function as a local, and a non-async function's locals
live on the C stack while it runs, so the IIFE's one frame is about 16 bytes a binding.
Prints the total and the source files that add the most."""
import collections, re, sys

text = open(sys.argv[1], encoding="utf-8", errors="replace").read()
lines = text.split("\n")
decl = re.compile(r"^  (?:var|let|const|function\*?|async function\*?|class)\s+([A-Za-z_$][\w$]*)")
multi = re.compile(r"^  (?:var|let|const)\s")
by_file = collections.Counter()
cur = "(prelude)"
total = 0
for ln in lines:
    if ln.startswith("  // ") and ("/" in ln or ln.endswith((".ts", ".tsx", ".js", ".mjs"))):
        cur = ln[5:].strip()
        continue
    m = decl.match(ln)
    if m:
        n = 1
        if multi.match(ln) and ln.rstrip().endswith(","):
            n += 1  # a declaration list that runs on; counted roughly
        total += n
        by_file[cur] += n
print(f"bundle {len(text)/1024/1024:.2f} MB, {len(lines)} lines, ~{total} top-level bindings "
      f"(~{total*16/1024:.0f} KB of C stack for the IIFE frame alone)")
for f, n in by_file.most_common(25):
    print(f"{n:6d}  {f}")
