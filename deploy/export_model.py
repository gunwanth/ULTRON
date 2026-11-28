"""Export exactly the verified Ollama manifest and its blobs for an offline PVC."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tarfile
import tempfile

DIGEST="2b0496514337a3d5901f1d253d01726c890b721e891335a56d6e08cedf3e2cb0"
MANIFEST=Path("manifests/registry.ollama.ai/library/qwen2.5-coder/latest")

class VerifiedReader:
    def __init__(self, stream):
        self.stream=stream
        self.hash=hashlib.sha256()
    def read(self, size):
        data=self.stream.read(size)
        self.hash.update(data)
        return data

def export(root,target):
    if target.exists():
        raise FileExistsError(target)
    manifest=(root/MANIFEST).read_bytes()
    if hashlib.sha256(manifest).hexdigest()!=DIGEST:
        raise ValueError("Manifest differs from deployment digest")
    model=json.loads(manifest)
    files={MANIFEST:(DIGEST,len(manifest))}
    for layer in [model["config"],*model["layers"]]:
        digest=layer["digest"]
        if not re.fullmatch("sha256:[a-f0-9]{64}",digest):
            raise ValueError("Invalid blob identifier")
        files[Path("blobs")/digest.replace(":","-")]=(digest[7:],layer["size"])
    target.parent.mkdir(parents=True,exist_ok=True)
    needed=sum(n for _,n in files.values())
    if shutil.disk_usage(target.parent).free < needed+256*1024**2:
        raise OSError("Insufficient destination space")
    with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as tmp:
        staging=Path(tmp.name)
    try:
        with tarfile.open(staging,"w",format=tarfile.PAX_FORMAT) as archive:
            for path,(digest,size) in files.items():
                src=root/path
                if src.stat().st_size!=size:
                    raise ValueError("Unexpected blob size")
                info=tarfile.TarInfo("models/"+path.as_posix())
                info.size=size
                with src.open("rb") as stream:
                    reader=VerifiedReader(stream)
                    archive.addfile(info,reader)
                    if reader.hash.hexdigest()!=digest:
                        raise ValueError("Blob integrity check failed")
        # Atomic no-clobber publication on the same filesystem.
        if os.name=="nt":
            os.rename(staging,target)
        else:
            os.link(staging,target)
    finally:
        staging.unlink(missing_ok=True)
    print(f"Verified {len(files)} files, {needed} bytes, model sha256:{DIGEST}")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("output",type=Path)
    p.add_argument("--models",type=Path,default=Path(os.getenv("OLLAMA_MODELS",str(Path.home()/".ollama"/"models"))))
    args=p.parse_args()
    export(args.models,args.output)

