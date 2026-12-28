"""Fetch and verify the pinned linux/amd64 ATS image, reusing local layers."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import requests

REGISTRY = "https://registry-1.docker.io/v2/metsi/ats/"
MANIFEST = "99cf6cf581b721aea7acb2f906e5760cf9d9f1627bc5b403e8eb05bdbb49b7b1"


def verified(path, digest):
    if not path.exists():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest


def download(path, endpoint, digest):
    if verified(path, digest):
        return
    auth = requests.get(
        "https://auth.docker.io/token",
        params={"service": "registry.docker.io", "scope": "repository:metsi/ats:pull"},
        timeout=30,
    )
    auth.raise_for_status()
    headers = {
        "Authorization": "Bearer " + auth.json()["token"],
        "Accept": "application/vnd.oci.image.manifest.v1+json",
    }
    tmp = path.with_suffix(".part")
    with requests.get(
        REGISTRY + endpoint, headers=headers, stream=True, timeout=120
    ) as response:
        if not response.ok:
            raise RuntimeError(
                f"Downloading {path} failed, HTTP {response.status_code}"
            )
        with tmp.open("wb") as out:
            for block in response.iter_content(1024**2):
                out.write(block)
    if not verified(tmp, digest):
        raise ValueError(f"SHA256 mismatch for {path}")
    tmp.replace(path)


def get_layer(item):
    i, layer = item
    digest = layer["digest"]
    download(Path(f"layer{i}"), "blobs/" + digest, digest.removeprefix("sha256:"))


if __name__ == "__main__":
    manifest = Path("manifest.json")
    download(manifest, "manifests/sha256:" + MANIFEST, MANIFEST)
    layers = json.loads(manifest.read_bytes())["layers"]
    if len(layers) != 33:
        raise ValueError("Unexpected number of ATS layers")
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(get_layer, enumerate(layers, 1)))
