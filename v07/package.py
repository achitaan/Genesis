"""Make a native-only Linux kit from the source checkout."""
from pathlib import Path
import hashlib
from zipfile import ZipFile, ZIP_DEFLATED
root=Path(__file__).resolve().parent.parent
dest=root.parent/'Genesis-0.7.0-linux-x86_64.zip'
files=[root/'genesis',root/'README.md',root/'v07/genesis',root/'v07/Makefile']
for pattern in ('v07/*.cpp','v07/*.hpp','v07/*.py','v07/*.txt','v07/.deps/**/*','applications/**/*.gen','study07/**/*'):
    files.extend(p for p in root.glob(pattern) if p.is_file() and '__pycache__' not in p.parts)
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
with ZipFile(dest,'w',compression=ZIP_DEFLATED) as z:
    lines=[]
    for p in sorted(files):
        name=p.relative_to(root).as_posix()
        z.write(p,'genesis-0.7/'+name)
        lines.append(f'{digest(p)}  {name}\n')
    z.writestr('genesis-0.7/SHA256SUMS',''.join(lines))
print(dest,digest(dest))
