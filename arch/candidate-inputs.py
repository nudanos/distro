"""Print the Debian .4 package inputs used as the reference for native Arch."""

import argparse
from collections import deque
from email.parser import Parser
from hashlib import sha256
from pathlib import Path
import re


INDEXES = {
    "Packages": "0bd2885d5002168b68a36760cc92d270a5dacb023429df7fa22f3ac97708dd4e",
    "Sources": "e12394607db300af2142534fdab9a2d5ff59e5708e19ccc368b38cdb7aa50607",
}
ROOTS = (
    "configd", "yangd", "config-utils", "yang-utils", "vyatta-login",
    "vyatta-system-login-v1-yang", "vyatta-system-login-user-isolation-v1-yang",
    "vyatta-vci-bus", "provisiond",
)


def records(directory, filename):
    data = (directory / filename).read_bytes()
    if sha256(data).hexdigest() != INDEXES[filename]:
        raise ValueError(f"{filename} differs from the signed .4 index")
    rows = [Parser().parsestr(block) for block in data.decode().strip().split("\n\n")]
    result = {row["Package"]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError(f"{filename} has duplicate package names")
    return result


def references(row, field):
    # Preserve complete dependency expressions in the output. Visit each
    # named candidate alternative to include its source in the inventory.
    value = row.get(field, "")
    if value:
        print(f"  {field}: {value}")
    return re.findall(r"(?:^|[,|])\s*([a-z0-9][a-z0-9+.-]*)", value)


def print_inputs(directory):
    binaries = records(directory, "Packages")
    sources = records(directory, "Sources")
    pending = deque(ROOTS)
    visited = set()
    used_sources = set()
    while pending:
        name = pending.popleft()
        if name in visited:
            continue
        visited.add(name)
        row = binaries[name]
        source = row.get("Source", name).split()[0]
        used_sources.add(source)
        print(f'{name} {row["Version"]} {row["Architecture"]} {row["SHA256"]} ({source})')
        for field in ("Pre-Depends", "Depends"):
            pending.extend(dep for dep in references(row, field) if dep in binaries)
        for field in ("Built-Using", "Static-Built-Using"):
            used_sources.update(dep for dep in references(row, field) if dep in sources)
    print("\nCandidate source artifacts")
    for name in sorted(used_sources):
        row = sources[name]
        print(f'{name} {row["Version"]}')
        for line in row["Checksums-Sha256"].splitlines():
            if line.strip():
                print("  " + line.strip())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="directory containing Packages and Sources")
    print_inputs(parser.parse_args().directory)
