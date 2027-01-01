# Build SteadyClick

## Run from source

You need Windows and Python 3.10 or newer. Minimizing to the tray needs Tk 9, which
comes with Python 3.14.

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python run.py
```

## Build and test

Use Python 3.14 on Windows x64:

```powershell
.\.venv\Scripts\python -m pip install --require-hashes -r requirements-build.txt
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python scripts/check_version.py
.\.venv\Scripts\python scripts/ui_smoke.py --screenshots
.\.venv\Scripts\python -m PyInstaller --noconfirm SteadyClick.spec
.\.venv\Scripts\python scripts/exe_smoke.py dist/SteadyClick.exe
.\.venv\Scripts\python scripts/package_release.py
```

The EXE and ZIP are written to `dist`. Packages are pinned by version and hash, but
builds may still not be byte-for-byte identical.

## Releases

Pushing a version tag, or a change to `version_info.txt` on `main`, starts a release.
GitHub Actions runs every check, then creates the tag if needed and publishes the files
with checksums and build provenance. Only the publishing job can write to the
repository, and it runs no project code.

See the [release notes for maintainers](RELEASE_HANDOFF.md) for details.
