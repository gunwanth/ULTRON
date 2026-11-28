"""Use current-user DPAPI on Windows and owner-only files on POSIX."""
import base64
import json
import os
import subprocess
from pathlib import Path

def dpapi(data, operation):
    if operation not in ("Protect","Unprotect"):
        raise ValueError("Invalid protection operation")
    script = ("Add-Type -AssemblyName System.Security; $data=[Convert]::FromBase64String([Console]::In.ReadToEnd()); "
              "[Convert]::ToBase64String([Security.Cryptography.ProtectedData]::"+operation+
              "($data,$null,[Security.Cryptography.DataProtectionScope]::CurrentUser))")
    result=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
        input=base64.b64encode(data),capture_output=True,check=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    return base64.b64decode(result.stdout)

def write(path, payload):
    data=payload.encode()
    if os.name=="nt":
        data=b"dpapi:"+base64.b64encode(dpapi(data,"Protect"))
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as out:
        out.write(data)

def read(path):
    data=Path(path).read_bytes()
    if data.startswith(b"dpapi:"):
        data=dpapi(base64.b64decode(data[6:]),"Unprotect")
    return json.loads(data)

