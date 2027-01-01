"""Build only synthetic pointer repositories and public control bytes for Pages."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import urllib.parse

values = json.loads(Path("source-values.json").read_text())
oid = values["oid"]
size = values["size"]

if (
    len(oid) != 64
    or any(c not in "0123456789abcdef" for c in oid)
    or not 40 <= size <= 1024
):
    raise SystemExit("Unexpected synthetic fixture metadata")

base = values["siteUrl"].rstrip("/")
uri = urllib.parse.urlsplit(base)

if (
    uri.scheme != "https"
    or uri.hostname != "kartonfalter101.github.io"
    or uri.path != "/lfs-import-fixture-guest"
    or uri.username
    or uri.password
    or uri.port
    or uri.query
    or uri.fragment
):
    raise SystemExit("Unexpected Pages origin")

public = Path("public")
if public.exists():
    raise SystemExit("Refuse to overwrite public fixture")
public.mkdir()

public_body = b"QUANTIN_PUBLIC_IMPORT_CONTROL\n"
public_oid = hashlib.sha256(public_body).hexdigest()

(public / "public-control.bin").write_bytes(public_body)
(public / "wrong.bin").write_bytes(b"WRONG")
(public / "index.html").write_text(
    "Owned synthetic Git/LFS protocol fixture. No private file contents.\n",
    encoding="utf-8",
)
(public / ".nojekyll").touch()

cases = [
    ("public-control", public_oid, len(public_body), "public-control.bin"),
    ("small-control", oid, size, "wrong.bin"),
    ("inflated", oid, 2097152, "wrong.bin"),
]

result = {
    "siteUrl": base,
    "cases": [],
    "privateContentPublished": False,
}

for name, object_oid, claimed_size, response_file in cases:
    work = Path("repo-work") / name
    bare = Path("bare-build") / name
    work.mkdir(parents=True)
    bare.parent.mkdir(exist_ok=True)

    subprocess.run(
        ["git", "init", "-b", "main", str(work)],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run(
        ["git", "-C", str(work), "config", "user.name", "Quantin Fixture"],
        check=True,
    )
    subprocess.run(
        [
            "git", "-C", str(work), "config",
            "user.email", "fixture@example.invalid",
        ],
        check=True,
    )

    (work / ".gitattributes").write_text(
        "payload.bin filter=lfs diff=lfs merge=lfs -text\n",
        encoding="utf-8",
    )

    batch_file = "batch-" + name + ".json"

    (work / ".lfsconfig").write_text(
        "[lfs]\n\turl = " + base + "/" + batch_file + "\n",
        encoding="utf-8",
    )
    (work / "payload.bin").write_text(
        "version https://git-lfs.github.com/spec/v1\n"
        "oid sha256:" + object_oid + "\n"
        "size " + str(claimed_size) + "\n",
        encoding="utf-8",
    )

    subprocess.run(
        [
            "git", "-C", str(work), "add",
            ".gitattributes", ".lfsconfig", "payload.bin",
        ],
        check=True,
    )
    subprocess.run(
        [
            "git", "-C", str(work), "commit",
            "-m", "Add synthetic LFS import fixture",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run(
        ["git", "clone", "--bare", "--no-hardlinks", str(work), str(bare)],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run(
        ["git", "-C", str(bare), "update-server-info"],
        check=True,
    )

    target = public / (name + ".git")
    target.mkdir()

    for relative in ("HEAD", "info/refs", "objects", "refs", "packed-refs"):
        source = bare / relative
        if source.is_dir():
            shutil.copytree(source, target / relative)
        elif source.is_file():
            (target / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target / relative)

    commit = subprocess.check_output(
        ["git", "-C", str(work), "rev-parse", "HEAD"],
        text=True,
    ).strip()

    batch = {
        "objects": [
            {
                "oid": object_oid,
                "size": claimed_size,
                "actions": {
                    "download": {
                        "href": base + "/" + response_file,
                    }
                },
            }
        ]
    }

    (public / batch_file).write_text(
        json.dumps(batch, separators=(",", ":")),
        encoding="utf-8",
    )

    result["cases"].append(
        {
            "name": name,
            "importUrl": base + "/" + name + ".git",
            "batchUrl": base + "/" + batch_file,
            "oid": object_oid,
            "claimedSize": claimed_size,
            "responseFile": response_file,
            "commit": commit,
        }
    )

job_secret = os.environ.get("CI_JOB_TOKEN", "").encode()

for entry in public.rglob("*"):
    if entry.is_symlink():
        raise SystemExit("No links permitted in public fixture")
    if entry.is_file():
        content = entry.read_bytes()
        if (
            b"QUANTIN_OWN_PRIVATE_LFS_" in content
            or (job_secret and job_secret in content)
        ):
            raise SystemExit("Refuse to publish private marker or job credential")

(public / "fixture-meta.json").write_text(
    json.dumps(result, separators=(",", ":")),
    encoding="utf-8",
)

print("QUANTIN_LFS_SOURCE_META=" + json.dumps(result, separators=(",", ":")))
