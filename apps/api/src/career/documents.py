import json
import os
import subprocess
import sys
from pathlib import Path

from career.config import Settings


def validate_pdf(content: bytes) -> dict:
    try:
        result = subprocess.run(  # noqa: S603 - fixed interpreter/script, document only on stdin
            [sys.executable, "-I", str(Path(__file__).with_name("pdf_worker.py"))],
            input=content,
            capture_output=True,
            timeout=20,
            check=True,
            env={
                "AV_REQUIRE_PDF_SANDBOX": str(Settings().require_pdf_sandbox).lower(),
                **{
                    key: value
                    for key, value in os.environ.items()
                    if key.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP"}
                },
            },
        )
        return json.loads(result.stdout)
    except (subprocess.SubprocessError, ValueError):
        raise ValueError("PDF rejected or processing limit exceeded") from None
