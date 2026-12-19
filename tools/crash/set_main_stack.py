"""Set the main thread's stack size (LC_MAIN stacksize) of a thin 64-bit Mach-O executable,
so a simulator build can run with an iPhone's 1 MB main-thread stack."""
import struct, sys

path, kb = sys.argv[1], int(sys.argv[2])
size = kb * 1024
assert size % 16384 == 0, "stack size must be a multiple of 16 KB"
b = bytearray(open(path, "rb").read())
magic = struct.unpack_from("<I", b, 0)[0]
if magic != 0xFEEDFACF:
    sys.exit(f"not a thin 64-bit Mach-O (magic {magic:#x})")
ncmds = struct.unpack_from("<I", b, 16)[0]
off = 32
for _ in range(ncmds):
    cmd, cmdsize = struct.unpack_from("<II", b, off)
    if cmd == 0x80000028:  # LC_MAIN: entryoff u64, stacksize u64
        old = struct.unpack_from("<Q", b, off + 16)[0]
        struct.pack_into("<Q", b, off + 16, size)
        open(path, "wb").write(b)
        print(f"LC_MAIN stacksize {old} -> {size}")
        break
    off += cmdsize
else:
    sys.exit("no LC_MAIN")
