import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.skipif(sys.platform != "linux", reason="Linux syscall sandbox is exercised in CI")
def test_parser_sandbox_denies_network_files_processes_and_excess_memory():
    worker = Path(__file__).resolve().parents[2] / "apps/api/src/career/pdf_worker.py"
    code = f"""
import os, runpy, socket
namespace=runpy.run_path({str(worker)!r})
namespace['restrict_process']()
def denied(fn):
    try: fn()
    except (PermissionError, MemoryError): return
    raise AssertionError('Sandbox did not deny the operation')
denied(lambda: open('/etc/passwd', 'rb'))
denied(lambda: socket.socket())
denied(lambda: os.fork())
denied(lambda: bytearray(700*1024*1024))
print('Sandbox denied all probes')
"""
    result = subprocess.run(  # noqa: S603 - fixed sandbox probe with no external input
        [sys.executable, "-I", "-c", code],
        capture_output=True,
        timeout=20,
        env={"PATH": os.environ.get("PATH", "")},
    )  # noqa: S603 - fixed test program, no external input
    assert result.returncode == 0, result.stderr.decode()
    assert b"denied all probes" in result.stdout
