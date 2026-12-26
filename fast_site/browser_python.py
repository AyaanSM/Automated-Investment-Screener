"""Gets Python itself for the visitor's browser: Pyodide with numpy, pandas and the little that they need, made as small as it goes.

    files = browser_python.collect(figures)      {name: bytes}, for the builder to save. figures names the parts of plotly to take

Pyodide is Python compiled for browsers (Mozilla Public License 2.0). Its versions fix those of everything else: Python is
3.12, and pandas has to be the one in requirements.txt, because the browser opens tables that the builder's pandas saved.
Each download is checked against its known fingerprint and kept in ~/.cache, so that the next build has it at hand.
"""

import hashlib
import importlib.util
import io
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from importlib import metadata
from pathlib import Path

import pandas as pd

CACHE = Path.home() / ".cache" / "offherd-browser-python"
CORE = ("https://registry.npmjs.org/pyodide/-/pyodide-0.27.8.tgz", "2595c4b6800f8fc21d1e9b5222b3b3458b479b5f55fd241fee9ec6be0ad7edae")
PACKAGES = ("https://github.com/pyodide/pyodide/releases/download/0.27.8/pyodide-0.27.8.tar.bz2", "cc72c2ec27cc018d8c20a4b8811bfdd1301f600d6b76250886fb455e62ed20a8")  # 390 MB, for numpy alone, which has no smaller download
PANDAS = ("https://files.pythonhosted.org/packages/82/66/4833124c4b62a49127a59c58ac545469b5ed677e2c42872d00f15aba1927/pandas-3.1.2-cp312-cp312-pyemscripten_2024_0_wasm32.whl", "e4c2eac02e69b812e0194fd14896bbc3db6504559c035887fb3444c5169fc8d3")
WANTED = ("pyodide.asm.js", "pyodide.asm.wasm", "pyodide.mjs", "python_stdlib.zip", "pyodide-lock.json")
FROM_PACKAGES = ("numpy-", "python_dateutil-", "six-", "tzdata-", "pytz-")
FROM_HERE = ("jinja2", "markupsafe", "narwhals", "packaging")  # plain Python that the builder has installed itself
UNUSED = re.compile(r"(^|/)(tests?|testing/tests|_pyinstaller|f2py|distutils|conftest\.py)(/|$)|\.(pyi|h|c|pxd|pyx|a|lib|md|txt|rst|js|map)$|dist-info/(?!METADATA$)")
LICENSE = re.compile(r"(licen[sc]e|copying|notice)[^/]*$", re.I)  # these have to go along
CREDITS = """The Python that this site runs in the browser, in this folder:

Pyodide 0.27.8, https://github.com/pyodide/pyodide (Mozilla Public License 2.0; its source is at that address)
Python 3.12, https://www.python.org (Python Software Foundation License)
numpy, pandas, python-dateutil, six, tzdata, pytz, Jinja2, MarkupSafe, narwhals, packaging and plotly: each has its license in packages.zip or plotly.zip
plotly.js 4.4.0, https://github.com/plotly/plotly.js (MIT License, copyright Plotly, Inc.), beside the other files of the site
"""


PLOTLY = ("https://registry.npmjs.org/plotly.js-cartesian-dist-min/-/plotly.js-cartesian-dist-min-4.4.0.tgz", "3f2b31b7e2814fd4ac8f8eb16226c7cbad66f17a3f52cffce1be2232dd85852c")  # the version that requirements.txt's plotly was made for


def plotly_js():
    """What draws the few charts that aren't prices (MIT license)."""
    with tarfile.open(_download(*PLOTLY)) as file:
        return file.extractfile("package/plotly-cartesian.min.js").read()


def _download(address, fingerprint):
    place = CACHE / address.rpartition("/")[2]
    if not place.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(address, timeout=120) as answer, tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as file:
            shutil.copyfileobj(answer, file)
        Path(file.name).replace(place)
    found = hashlib.file_digest(place.open("rb"), "sha256").hexdigest()
    if found != fingerprint:
        place.unlink()
        raise ValueError(f"{address} isn't the file it should be: {found}")
    return place


def _unpack(wheel, folder):
    with zipfile.ZipFile(wheel) as file:
        file.extractall(folder)


def _pack(folder):
    """Everything in a folder as one file, with Python already compiled, which saves the browser half of its starting time."""
    python = sys.executable if sys.version_info[:2] == (3, 12) else shutil.which("python3.12")
    if not python:
        raise RuntimeError("Building this needs Python 3.12, as the browser's Python only reads what that has compiled")
    subprocess.run([python, "-m", "compileall", "-q", "-b", "-j", "0", "--invalidation-mode", "unchecked-hash", folder], check=False, stdout=subprocess.DEVNULL)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as file:
        for path in sorted(Path(folder).rglob("*")):
            name = path.relative_to(folder).as_posix()
            if path.is_file() and not (UNUSED.search(name) and not LICENSE.search(name)) and not (path.suffix == ".py" and path.with_suffix(".pyc").exists()) and "__pycache__" not in name:
                entry = zipfile.ZipInfo(name)
                entry.compress_type = zipfile.ZIP_DEFLATED
                file.writestr(entry, path.read_bytes())
    return out.getvalue()


def _installed(name, folder):
    source = Path(__import__(name).__file__).parent
    shutil.copytree(source, Path(folder) / name, ignore=shutil.ignore_patterns("*.so", "__pycache__"))


def _plotly(folder, modules):
    """Only these modules of plotly."""
    source = Path(__import__("plotly").__file__).parent.parent
    for name in modules:
        found = importlib.util.find_spec(name)
        if found and found.origin:
            path = Path(found.origin)
            place = Path(folder) / path.relative_to(source)
            place.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(path, place)
    shutil.copytree(source / "plotly" / "package_data" / "templates", Path(folder) / "plotly" / "package_data" / "templates")
    for path in (source / "plotly" / "validators").glob("*.json"):
        (Path(folder) / "plotly" / "validators").mkdir(parents=True, exist_ok=True)
        shutil.copy(path, Path(folder) / "plotly" / "validators" / path.name)
    shutil.copytree(source / f"plotly-{metadata.version('plotly')}.dist-info", Path(folder) / f"plotly-{metadata.version('plotly')}.dist-info")


def collect(figures):
    if pd.__version__ not in PANDAS[0]:
        raise RuntimeError(f"pandas is {pd.__version__} here. Point PANDAS in browser_python.py to the same version")
    files = {}
    with tarfile.open(_download(*CORE)) as core:
        for name in WANTED:
            files[name] = core.extractfile(f"package/{name}").read()
    small = CACHE / f"packages-{PACKAGES[1][:12]}"
    if not small.exists():  # the few wheels out of the large file, so that it is only read once
        with tempfile.TemporaryDirectory(dir=CACHE) as folder, tarfile.open(_download(*PACKAGES), "r|bz2") as all_of_them:
            for member in all_of_them:
                name = Path(member.name).name
                if name.startswith(FROM_PACKAGES) and name.endswith(".whl") and "tests" not in name:
                    (Path(folder) / name).write_bytes(all_of_them.extractfile(member).read())
            shutil.copytree(folder, small)
    with tempfile.TemporaryDirectory() as folder:
        for wheel in [*small.glob("*.whl"), _download(*PANDAS)]:
            _unpack(wheel, folder)
        for name in FROM_HERE:
            _installed(name, folder)
        files["packages.zip"] = _pack(folder)
    with tempfile.TemporaryDirectory() as folder:
        _plotly(folder, figures)
        files["plotly.zip"] = _pack(folder)
    files["LICENSES.txt"] = CREDITS.encode()
    return files
