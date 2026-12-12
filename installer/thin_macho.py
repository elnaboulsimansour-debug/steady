"""Thin universal (fat) Mach-O files in a folder to one architecture, like `lipo -thin`. Prints bytes saved."""
import os, struct, sys
CPU = {"arm64": 0x0100000C, "x86_64": 0x01000007}
def thin(root, arch, dry=False):
    want = CPU[arch]; saved = 0; n = 0
    for d, _, fs in os.walk(root):
        for f in fs:
            p = os.path.join(d, f)
            if os.path.islink(p) or os.path.getsize(p) < 4096: continue
            with open(p, "rb") as fh:
                head = fh.read(8)
                if len(head) < 8: continue
                magic, nf = struct.unpack(">II", head)
                if magic not in (0xCAFEBABE, 0xCAFEBABF) or nf > 8: continue   # 0xCAFEBABE also = Java class; nf check
                is64 = magic == 0xCAFEBABF
                ent = []
                for _ in range(nf):
                    if is64:
                        ct, cs, off, sz, al, _r = struct.unpack(">iiQQII", fh.read(32))
                    else:
                        ct, cs, off, sz, al = struct.unpack(">iiIII", fh.read(20))
                    ent.append((ct, off, sz))
                pick = [e for e in ent if e[0] == want]
                if not pick: continue
                _, off, sz = pick[0]
                fh.seek(off); data = fh.read(sz)
            if data[:4] not in (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe"): continue
            saved += os.path.getsize(p) - len(data); n += 1
            if not dry:
                mode = os.stat(p).st_mode
                with open(p, "wb") as fh: fh.write(data)
                os.chmod(p, mode)
    print(f"{arch}: thinned {n} files, saved {saved/1e6:.0f} MB")
if __name__ == "__main__":
    thin(sys.argv[1], sys.argv[2], dry=len(sys.argv) > 3)
