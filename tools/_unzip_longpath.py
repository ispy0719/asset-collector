import os
import shutil
import sys
import time
import zipfile

src = sys.argv[1]
root = sys.argv[2]
LONG = "\\\\?\\" + root

os.makedirs(LONG, exist_ok=True)
t = time.time()
cnt = 0
fail = 0
with zipfile.ZipFile(src) as z:
    for info in z.infolist():
        name = info.filename.replace("/", "\\")
        if name.endswith("\\"):
            continue
        target = LONG + "\\" + name
        d = os.path.dirname(target)
        if d and not os.path.isdir(d):
            try:
                os.makedirs(d, exist_ok=True)
            except FileExistsError:
                pass
        if info.is_dir():
            continue
        try:
            with z.open(info) as fsrc, open(target, "wb") as fdst:
                shutil.copyfileobj(fsrc, fdst, 1024 * 256)
            cnt += 1
        except Exception as e:
            fail += 1
            print("FAIL", name, e)
print("extracted %d files, %d failed, %.1fs" % (cnt, fail, time.time() - t))
print(sorted(os.listdir(root))[:8])
