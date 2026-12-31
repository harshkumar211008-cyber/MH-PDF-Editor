"""Verify the release separately from the hosting account before installing."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.request import urlopen

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

BASE = "https://github.com/harshkumar211008-cyber/MH-PDF-Editor/releases/"
PUBLIC = bytes.fromhex("b60e5c1293190cc141a192719f8787f620963c0aafb9707e96f46da931f970ac")


def get(path):
    return urlopen(BASE+path,timeout=25)


def verify(data,signature):
    Ed25519PublicKey.from_public_bytes(PUBLIC).verify(signature,data)
    info = json.loads(data)
    if not re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}",info["version"]):
        raise ValueError("Invalid release version")
    if not 0 < info["size"] <= 1024**3:
        raise ValueError("Invalid release size")
    return info


def install(exe):
    root = Path(sys.executable).resolve().parent
    if not getattr(sys,"frozen",False) or root.parent.name != "Versions":
        raise RuntimeError("Use the installed editor to update")
    env = dict(os.environ,PYINSTALLER_RESET_ENVIRONMENT="1")
    subprocess.run([str(exe),"/update",str(root.parent.parent)],check=True,timeout=300,env=env)


def check(current,folder):
    with get("latest/download/update.json") as response:
        data = response.read(4097)
    with get("latest/download/update.sig") as response:
        info = verify(data,response.read(65))
    version = info["version"]
    if tuple(map(int,version.split("."))) <= tuple(map(int,current.split("."))):
        return None
    if getattr(sys,"frozen",False):
        from winreg import OpenKey,HKEY_CURRENT_USER,QueryValue
        with OpenKey(HKEY_CURRENT_USER,r"Software\Classes\MHPDFEditor.Document\shell\open") as key:
            registered = QueryValue(key,"command").split('"')[1]
        if Path(registered).parent.name==version and Path(registered).is_file():
            return version
    with TemporaryDirectory(dir=folder) as tmp:
        exe = Path(tmp)/"MH-Setup.exe"
        digest = hashlib.sha256()
        deadline = time.monotonic()+600
        with get(f"download/v{version}/MH-PDF-Editor-Setup.exe") as source, exe.open("xb") as dest:
            while chunk := source.read(1024*256):
                if dest.tell()+len(chunk)>info["size"] or time.monotonic()>deadline:
                    raise ValueError("Update limit exceeded")
                digest.update(chunk)
                dest.write(chunk)
        if exe.stat().st_size!=info["size"] or digest.hexdigest()!=info["sha256"]:
            raise ValueError("Update verification failed")
        install(exe)
    return version
