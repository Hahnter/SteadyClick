"""Create the Windows ZIP, notices, checksum files and human-readable release notes."""
import hashlib
from importlib import metadata
from pathlib import Path
import shutil
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from steadyclick import __version__


def main():
    dist = Path("dist")
    stage = Path("build/release-package")
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    for source, name in ((dist / "SteadyClick.exe", "SteadyClick.exe"),
                         (Path("LICENSE"), "LICENSE.txt"),
                         (Path("QUICK_START.txt"), "QUICK_START.txt"),
                         (Path("CHANGELOG.md"), "CHANGELOG.md"),
                         (Path("THIRD_PARTY_NOTICES.md"), "THIRD_PARTY_NOTICES.md")):
        shutil.copy2(source, stage / name)
    licenses = stage / "licenses"
    licenses.mkdir()
    for package in ("pynput", "six", "pyinstaller"):
        distribution = metadata.distribution(package)
        count = 0
        for entry in distribution.files or []:
            if any(part.lower().startswith(("license", "copying")) for part in entry.parts):
                source = Path(distribution.locate_file(entry))
                if source.is_file():
                    target = licenses / f"{package}-{count}-{source.name}"
                    shutil.copy2(source, target)
                    count += 1
        if not count:
            raise RuntimeError(f"Missing license text for {package}")
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if not python_license.is_file():
        raise RuntimeError("Python license not found")
    shutil.copy2(python_license, licenses / "Python-LICENSE.txt")
    for member in ("tcl_library", "tk_library"):
        source = Path("build/tcl_runtime") / member / "license.terms"
        if not source.is_file():
            raise RuntimeError(f"{member} license not found")
        shutil.copy2(source, licenses / f"{member}-license.terms")
    exe_hash = hashlib.sha256((dist / "SteadyClick.exe").read_bytes()).hexdigest()
    exe_sum = f"{exe_hash}  SteadyClick.exe\n"
    (dist / "SteadyClick.exe.sha256").write_text(exe_sum, encoding="ascii")
    (stage / "SHA256SUMS.txt").write_text(exe_sum, encoding="ascii")
    archive = dist / f"SteadyClick-{__version__}-windows-x64.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for file in sorted(stage.rglob("*")):
            if file.is_file():
                bundle.write(file, file.relative_to(stage).as_posix())
    zip_hash = hashlib.sha256(archive.read_bytes()).hexdigest()
    (dist / "SHA256SUMS.txt").write_text(exe_sum + f"{zip_hash}  {archive.name}\n", encoding="ascii")
    section = Path("CHANGELOG.md").read_text().split(f"## {__version__}\n", 1)[1].split("\n## ", 1)[0]
    notes = (f"Windows x64. Download **{archive.name}**, extract it, then open **SteadyClick.exe**.\n\n"
             "No Python installation needed. F6 starts/stops, F7 pauses/resumes, Esc stops.\n\n"
             + section.strip() + "\n\nBuilt and smoke-tested by GitHub Actions. "
             "See SHA256SUMS.txt for download hashes.\n\n"
             "Verify provenance with `gh attestation verify SteadyClick.exe --repo Hahnter/SteadyClick`. "
             "The ZIP is also attested. Build provenance does not remove Windows unsigned-app warnings.\n")
    (dist / "release-notes.md").write_text(notes, encoding="utf-8")
    print(f"Packaged {archive.name}")


if __name__ == "__main__":
    main()
