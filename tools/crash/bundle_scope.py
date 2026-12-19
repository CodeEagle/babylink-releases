"""Count the top-level bindings of a Bun IIFE bundle (the guest's .pocket-build/app.js).
QuickJS keeps every binding of a function as a local, and a non-async function's locals
live on the C stack while it runs, so the IIFE's one frame is about 16 bytes a binding.
Bun lists the bindings of lazily started modules as `var a, b, c;` at the top level, so a
declaration's names are counted one by one. Prints the total and the files that add most."""
import collections, re, sys

text = open(sys.argv[1], encoding="utf-8", errors="replace").read()
lines = text.split("\n")
start = re.compile(r"^  (var|let|const|function\*?|async function\*?|class)\b")
by_file = collections.Counter()
cur = "(prelude)"
total = 0
i = 0


def count_names(stmt):
    """Names in `var a = 1, b, c = f(x, y);`: commas at bracket depth 0, outside strings."""
    depth, n, q, k = 0, 1, None, 0
    while k < len(stmt):
        ch = stmt[k]
        if q:
            if ch == "\\":
                k += 1
            elif ch == q:
                q = None
        elif ch in "'\"`":
            q = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            n += 1
        elif ch == ";" and depth == 0:
            break
        k += 1
    return n


while i < len(lines):
    ln = lines[i]
    if ln.startswith("  // ") and ("/" in ln or ln.rstrip().endswith((".ts", ".tsx", ".js", ".mjs"))):
        cur = ln[5:].strip()
        i += 1
        continue
    m = start.match(ln)
    if m:
        kind = m.group(1)
        if kind in ("var", "let", "const"):
            stmt = ln[len(m.group(0)):]
            j = i
            # a declaration list can run over several lines; stop at the first line that
            # ends the statement at the top level
            while not stmt.rstrip().endswith(";") and j + 1 < len(lines) and j - i < 4000:
                j += 1
                nxt = lines[j]
                if start.match(nxt) or nxt.startswith("  // "):
                    break
                stmt += "\n" + nxt
            n = count_names(stmt)
        else:
            n = 1
        total += n
        by_file[cur] += n
    i += 1
print(f"bundle {len(text)/1024/1024:.2f} MB, {len(lines)} lines, ~{total} top-level bindings "
      f"(~{total*16/1024:.0f} KB of C stack for the IIFE frame alone)")
for f, n in by_file.most_common(25):
    print(f"{n:6d}  {f}")
