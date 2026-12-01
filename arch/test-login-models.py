"""Check the reference login and ACM models with the installed native yangc."""

import argparse
from hashlib import file_digest
from pathlib import Path
import subprocess
import tarfile
import tempfile


MODELS = {
    "configd_2.18.tar.gz": (
        "configd-v1", "ietf-inet-types", "ietf-yang-types", "vyatta-system-acm-configd-v1",
    ),
    "vyatta-cfg_1.36.tar.xz": (
        "vyatta-types-v1", "vyatta-system-v1", "vyatta-system-acm-v1", "vyatta-dscp-v1",
    ),
    "vyatta-login_2.46.tar.xz": (
        "vyatta-system-login-v1", "vyatta-system-password-requirements-v1",
        "vyatta-system-login-tally-v1",
    ),
    "vyatta-cfg-system_2.43.tar.xz": ("vyatta-system-network-v1",),
    "vyatta-interfaces_2.11.tar.xz": ("vyatta-interfaces-v1",),
    "vyatta-tacacs_1.37.tar.gz": ("vyatta-system-tacplus-v1",),
}


def check(pool):
    inventory = Path(__file__).with_name("candidate-inputs.txt").read_text()
    sources = inventory.split("\nCandidate source artifacts\n", 1)[1]
    hashes = {}
    for line in sources.splitlines():
        if line.startswith("  "):
            digest, _, filename = line.split()
            hashes[filename] = digest

    with tempfile.TemporaryDirectory() as directory:
        for filename, names in MODELS.items():
            with (pool / filename).open("rb") as archive:
                if file_digest(archive, "sha256").hexdigest() != hashes[filename]:
                    raise ValueError(f"{filename} differs from the candidate source index")
                archive.seek(0)
                with tarfile.open(fileobj=archive) as package:
                    for name in names:
                        member = package.getmember(f"pkg/yang/{name}.yang")
                        if not member.isfile():
                            raise ValueError(f"{member.name} must be a regular file")
                        data = package.extractfile(member).read()
                        Path(directory, f"{name}.yang").write_bytes(data)
        subprocess.run(["yangc", directory], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pool", type=Path, help="directory of reference source archives")
    check(parser.parse_args().pool)
