"""Mirror only the signed Studio catalog and verified content-addressed assets."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

# Same Ed25519 public key as Studio. The signing key never enters this repository.
KEY = "df9e8f1a958e39b6b57f81a87fd41e8935a6594a3f3d20673c2b7c3106a2bb86"


def verify(raw, key=KEY):
    if len(raw) > 512 * 1024:
        raise ValueError("Oversized catalog")
    envelope = json.loads(raw)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "public").write_bytes(bytes.fromhex("302a300506032b6570032100" + key))
        (folder / "payload").write_bytes(envelope["payload"].encode())
        (folder / "sig").write_bytes(bytes.fromhex(envelope["signature"]))
        subprocess.run(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-keyform", "DER",
                        "-inkey", "public", "-in", "payload", "-sigfile", "sig"], cwd=folder, check=True)
    data = json.loads(envelope["payload"])
    if data["schema"] != "keebart-displays-v1" or data["expires"] <= time.time():
        raise ValueError("Invalid or expired Studio catalog")
    return data


def mirror(source, destination):
    catalog = source / "catalog.json"
    if catalog.is_symlink():
        raise ValueError("Invalid catalog path")
    data = verify(catalog.read_bytes())
    # Keep prior assets for Studio sessions with an earlier unexpired catalog.
    for path in source.iterdir():
        if re.fullmatch("[a-f0-9]{64}", path.name):
            if (path.is_symlink() or path.stat().st_size > 2 * 1024 * 1024
                    or hashlib.sha256(path.read_bytes()).hexdigest() != path.name):
                raise ValueError(f"Invalid asset: {path.name}")
            shutil.copyfile(path, destination / path.name)
    for row in data["presets"]:
        for asset in (row["preview"], *row["images"].values()):
            if (not re.fullmatch("[a-f0-9]{64}", asset["sha256"])
                    or (destination / asset["sha256"]).stat().st_size != asset["bytes"]):
                raise ValueError("Missing or incomplete display asset")
    shutil.copyfile(catalog, destination / "catalog.json")


if __name__ == "__main__":
    mirror(Path(sys.argv[1]), Path(sys.argv[2]))
