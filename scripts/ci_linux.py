"""Verify the source, two Debian builds, package bytes, and extracted offline execution."""
import argparse
import configparser
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect_package(package, root):
    files = {
        "usr/bin/recallweave": root / "packaging/recallweave",
        "usr/share/applications/recallweave.desktop": root / "packaging/recallweave.desktop",
        "usr/share/doc/recallweave/copyright": root / "LICENSE",
        "usr/share/doc/recallweave/README.md": root / "README.md",
    }
    files.update({f"usr/lib/recallweave/recallweave/{p.name}": p
                  for p in (root / "recallweave").glob("*.py")})
    files.update({f"usr/share/doc/recallweave/docs/{p.name}": p for p in (root / "docs").glob("*.md")})
    ancestors = {str(parent) for name in files for parent in Path(name).parents}
    for flag, expected, directories in (("--fsys-tarfile", files, ancestors),
                                       ("--ctrl-tarfile", {"control": root / "packaging/control"}, {"."})):
        raw = subprocess.check_output(["dpkg-deb", flag, package])
        seen = set()
        with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
            for member in archive:
                name = member.name.removeprefix("./")
                require(member.uid == member.gid == 0, "Package member ownership mismatch")
                if member.isdir():
                    require(name in directories and member.mode == 0o755, "Unexpected package directory")
                    continue
                require(name not in seen and name in expected and member.isfile(), "Unexpected package file")
                require(member.mode == (0o755 if name == "usr/bin/recallweave" else 0o644),
                        "Unexpected package file permissions")
                require(archive.extractfile(member).read() == expected[name].read_bytes(),
                        f"Package file differs from source: {name}")
                seen.add(name)
        require(seen == set(expected), "Missing package files")
    fields = subprocess.check_output(["dpkg-deb", "--show", "--showformat",
                                      "${Package} ${Version} ${Architecture}", package], text=True)
    require(fields.split() == ["recallweave", package.name.split("_")[1], "all"], "Debian metadata mismatch")


SMOKE = """
import json, os, sys
from pathlib import Path
lib = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(lib))
from recallweave import providers, store
from recallweave.isolation import offline_worker
if Path(store.__file__).resolve().parent.parent != lib:
    raise RuntimeError("Unexpected installed module path")
offline_worker()
db = store.Store(Path(sys.argv[2]) / "project.db")
try:
    p = db.project("Synthetic lighthouse")
    mid = db.remember(p, "Inspection day", "Monday", "Agenda", "Monday inspection")
    packet = providers.prepare("Offline", "Auto", "Inspection day?", db.recall(p, "Inspection"))
    answer = providers.run("Offline", packet["route"], packet["context"])
    if packet["memory_ids"] != [mid] or "Monday" not in answer or "Agenda" not in answer:
        raise RuntimeError("Installed offline recall failed")
finally:
    db.close()
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, help="fresh directory for package and receipt")
    output = parser.parse_args().output
    require(os.getuid() != 0 and sys.platform == "linux", "Run in an unprivileged Linux job")
    root = Path(__file__).resolve().parents[1]
    os.chdir(root)
    for folder in ("recallweave", "scripts", "tests"):
        for path in (root / folder).glob("*.py"):
            compile(path.read_bytes(), str(path), "exec")
    sys.path.insert(0, str(root))
    loader = unittest.TestLoader()
    suite = loader.discover(str(root / "tests"))
    expected_count = suite.countTestCases()
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    require(not loader.errors and result.wasSuccessful() and not result.skipped
            and result.testsRun == expected_count and expected_count > 0, "Incomplete test suite")

    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        packages = []
        for directory in ("first", "second"):
            target = work / directory
            subprocess.run(["/bin/sh", root / "scripts/build-deb", target], check=True)
            package, = target.glob("recallweave_*_all.deb")
            packages.append(package)
        first, second = packages
        require(first.name == second.name and sha(first) == sha(second), "Builds differ")
        inspect_package(first, root)
        layout = work / "layout"
        subprocess.run(["dpkg-deb", "--extract", first, layout], check=True)
        entry = configparser.ConfigParser(interpolation=None)
        entry.read(layout / "usr/share/applications/recallweave.desktop")
        require(entry["Desktop Entry"]["Exec"] == "recallweave", "Desktop command mismatch")
        subprocess.run(["/bin/sh", "-n", layout / "usr/bin/recallweave"], check=True)
        subprocess.run(["/usr/bin/python3", "-I", "-B", "-c", SMOKE,
                        layout / "usr/lib/recallweave", work], cwd=work, check=True, timeout=15)
        report = {"schema": 1, "package": first.name, "package_sha256": sha(first),
                  "bytes": first.stat().st_size, "tests_passed": result.testsRun, "tests_skipped": 0,
                  "identical_builds": 2, "archive_contents_verified": True, "extracted_offline_recall": True}
        line = json.dumps(report, sort_keys=True)
        if output:
            output.mkdir(parents=True, exist_ok=True)
            require(not any(output.iterdir()), "Output directory must be empty")
            shutil.copyfile(first, output / first.name)
            (output / "ci-receipt.json").write_text(line + "\n", encoding="utf-8")
        print(line)


if __name__ == "__main__":
    main()
