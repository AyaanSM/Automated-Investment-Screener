import importlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fresh_code


def test_changed_file_is_read_again(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(fresh_code, "_seen", None)
    module = tmp_path / "offherd_sample.py"
    module.write_text("VALUE = 1\n")
    assert fresh_code.forget_changed_modules(tmp_path)
    assert importlib.import_module("offherd_sample").VALUE == 1

    module.write_text("VALUE = 22\n")
    os.utime(module, ns=(0, module.stat().st_mtime_ns + 5_000_000_000))
    assert importlib.import_module("offherd_sample").VALUE == 1
    assert fresh_code.forget_changed_modules(tmp_path)
    assert importlib.import_module("offherd_sample").VALUE == 22
    assert not fresh_code.forget_changed_modules(tmp_path)
    sys.modules.pop("offherd_sample")
