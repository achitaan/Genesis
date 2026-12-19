"""Build the distributable source kit, preserving executable permissions."""
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
from pathlib import Path
import hashlib

root=Path(__file__).resolve().parents[1]
manifest=root/'release/SHA256SUMS'
output=root.parent/'Genesis-0.5.0.zip'
def include(f):
    return (f.is_file() and f!=manifest and not f.is_symlink() and
            not any(p in f.relative_to(root).parts for p in ('node_modules','__pycache__','.git','out','.genesis-cache')) and
            f.suffix not in ('.pyc','.zip','.tmp') and f.name!='.DS_Store')
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
paths=sorted(p for p in root.rglob('*') if include(p))
manifest.write_text(''.join(f'{sha(p)}  {p.relative_to(root).as_posix()}\n' for p in paths))
with ZipFile(output,'w',compression=ZIP_DEFLATED,compresslevel=9) as z:
    for p in paths+[manifest]:
        name='genesis-0.5/'+p.relative_to(root).as_posix()
        info=ZipInfo.from_file(p,arcname=name)
        info.create_system=3
        info.external_attr=(0o100755 if p.stat().st_mode&0o111 else 0o100644)<<16
        z.writestr(info,p.read_bytes(),compress_type=ZIP_DEFLATED,compresslevel=9)
with ZipFile(output) as z:
    assert z.testzip() is None
    print(output,len(z.namelist()),output.stat().st_size,sha(output))

