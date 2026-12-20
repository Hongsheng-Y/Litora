"""Populate an empty Windows build workspace. Run with Python 3.12 x64."""
import hashlib
import os
from pathlib import Path
import py_compile
import shutil
import subprocess
import sys
from urllib.request import urlopen
import zipfile


def fetch(path, url, expected):
    if not path.exists():
        with urlopen(url, timeout=120) as stream, path.open('wb') as out:
            shutil.copyfileobj(stream, out)
    with path.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != expected:
            raise ValueError(f'Checksum mismatch for {path.name}')
    return zipfile.ZipFile(path)


def prepare(work):
    if sys.version_info[:2] != (3,12) or sys.platform!='win32' or sys.maxsize<2**32:
        raise SystemExit('Use 64-bit CPython 3.12 on Windows')
    if len(str(work))>72:
        raise SystemExit('Use a short absolute staging path (at most 72 characters).')
    work.mkdir(exist_ok=True,parents=True)
    stage=work/'stage'
    if stage.exists() or (work/'package').exists():
        raise SystemExit('Choose an empty staging directory to prevent stale runtime files.')
    (work.parent/'outputs').mkdir(exist_ok=True)
    runtime=stage/'runtime'
    with fetch(work/'py.zip','https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip',
               '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3') as archive:
        archive.extractall(runtime)
    with fetch(work/'web.zip','https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/1.0.3351.48/microsoft.web.webview2.1.0.3351.48.nupkg',
               'ad98e9d951361e62b6edc137273ec1787242c5c28539c1a101f98a1e07d060f9') as archive:
        for member in ('lib/net462/Microsoft.Web.WebView2.Core.dll','lib/net462/Microsoft.Web.WebView2.WinForms.dll',
                       'runtimes/win-x64/native/WebView2Loader.dll'):
            (stage/Path(member).name).write_bytes(archive.read(member))
    site=runtime/'Lib/site-packages'
    lock=Path(__file__).with_name('requirements-win.txt')
    subprocess.run([sys.executable,'-m','pip','install','--disable-pip-version-check','--target',str(site),
                    '--only-binary=:all:','--no-compile','--no-deps','-r',str(lock)],check=True)
    compile_packages(site)


def compile_packages(site):
    # Relative output paths leave room for py_compile temporary suffixes on Windows.
    from contextlib import chdir
    with chdir(site):
        _compile_relative(Path("."))


def _compile_relative(site):
    for f in site.rglob('*.py'):
        if {'test','tests','__pycache__'} & set(f.parts):continue
        py_compile.compile(str(f),cfile=str(f)+'c',dfile=str(f.relative_to(site)),doraise=True,optimize=1)


if __name__=='__main__':
    prepare(Path(sys.argv[1]).resolve())
