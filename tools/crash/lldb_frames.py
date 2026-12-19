# Run inside lldb after the app stops on its crash: print each frame's stack use
# (the distance from its stack pointer to the next frame's), its module and function.
import lldb

p = lldb.debugger.GetSelectedTarget().GetProcess()
t = p.GetSelectedThread()
print("stop:", t.GetStopDescription(300), "frames:", t.GetNumFrames())
frames = [t.GetFrameAtIndex(i) for i in range(t.GetNumFrames())]
total = 0
by_mod = {}
for i, f in enumerate(frames):
    sp = f.GetSP()
    nxt = frames[i + 1].GetSP() if i + 1 < len(frames) else sp
    used = nxt - sp
    total += used
    mod = f.GetModule().GetFileSpec().GetFilename() or "?"
    by_mod[mod] = by_mod.get(mod, 0) + used
    name = f.GetFunctionName() or f.GetSymbol().GetName() or "?"
    print(f"{i:3d} sp={sp:#x} {used:9d} B  {mod:24s} {name[:120]}")
print(f"total {total} B")
for m, n in sorted(by_mod.items(), key=lambda x: -x[1]):
    print(f"  {n:9d} B  {m}")
