"""Build an installable extension ZIP using the manifest's file list."""
from pathlib import Path
import argparse
import tomllib
import zipfile


def archive_path(root, version):
    suffix = "-modular" if version == "0.54.0" else ""
    return root / "dist" / f"shot_rig-{version}{suffix}.zip"


def package_legacy(root):
    """Preserve the old 0.54.0 ZIP; publish its monolithic payload as 0.53.27."""
    original = root / "dist" / "shot_rig-0.54.0.zip"
    destination = archive_path(root, "0.53.27")
    edits = {
        "blender_manifest.toml": (b'version = "0.54.0"', b'version = "0.53.27"'),
        "shot_rig_addon.py": (b'"version": (0, 54, 0)', b'"version": (0, 53, 27)'),
        "README.md": (b"**0.54.0**", b"**0.53.27**"),
    }
    with zipfile.ZipFile(original) as src:
        entries = {name: src.read(name) for name in src.namelist()}
    for name, (before, after) in edits.items():
        if before not in entries[name]:
            raise ValueError(f"Expected monolithic 0.54.0 version marker missing in {name}")
        entries[name] = entries[name].replace(before, after, 1)
    with zipfile.ZipFile(destination, "x", zipfile.ZIP_DEFLATED) as archive:
        for name, contents in entries.items():
            archive.writestr(name, contents)
    with zipfile.ZipFile(destination) as archive:
        assert archive.testzip() is None and set(archive.namelist()) == set(entries)
    print(destination)


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--legacy", action="store_true")
    if parser.parse_args().legacy:
        package_legacy(root)
        return
    manifest_path = root / "blender_manifest.toml"
    manifest = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
    paths = ["blender_manifest.toml", *manifest["build"]["paths"]]
    sources = {path.relative_to(root).as_posix() for path in (root / "shotrig").rglob("*.py")}
    declared = {name for name in paths if name.startswith("shotrig/") and name.endswith(".py")}
    if sources != declared:
        raise ValueError(f"Manifest and source modules differ: {sorted(sources ^ declared)}")
    for name in paths:
        source = (root / name).resolve()
        if not source.is_relative_to(root.resolve()) or not source.is_file():
            raise ValueError(f"Invalid package file: {name}")
    destination = archive_path(root, manifest["version"])
    destination.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in paths:
            archive.write(root / name, Path(name).as_posix())
    with zipfile.ZipFile(destination) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == {
            Path(name).as_posix() for name in paths
        }
        packaged_manifest = tomllib.loads(
            archive.read("blender_manifest.toml").decode("utf-8")
        )
        assert packaged_manifest["version"] == manifest["version"]
        for name in paths:
            assert archive.read(Path(name).as_posix()) == (root / name).read_bytes()
    print(destination)
    print("PACKAGE_CONTENTS_AND_CRC_OK")


if __name__ == "__main__":
    main()
