"""Run in an isolated subprocess. Never interpret document content as instructions."""

import base64  # noqa: F401
import binascii  # noqa: F401
import codecs
import collections  # noqa: F401
import decimal  # noqa: F401
import encodings.ascii  # noqa: F401
import encodings.charmap  # noqa: F401
import encodings.cp437  # noqa: F401
import encodings.cp1250  # noqa: F401
import encodings.cp1252  # noqa: F401
import encodings.iso8859_1  # noqa: F401
import encodings.iso8859_15  # noqa: F401
import encodings.latin_1  # noqa: F401
import encodings.mac_roman  # noqa: F401
import encodings.raw_unicode_escape  # noqa: F401
import encodings.unicode_escape  # noqa: F401
import encodings.utf_8  # noqa: F401
import encodings.utf_8_sig  # noqa: F401
import encodings.utf_16  # noqa: F401
import encodings.utf_16_be  # noqa: F401
import encodings.utf_16_le  # noqa: F401
import encodings.utf_32  # noqa: F401
import encodings.utf_32_be  # noqa: F401
import encodings.utf_32_le  # noqa: F401
import functools  # noqa: F401
import hashlib
import io
import itertools  # noqa: F401
import json
import logging
import math  # noqa: F401
import os
import string  # noqa: F401
import struct  # noqa: F401
import sys
import traceback  # noqa: F401
import unicodedata  # noqa: F401
import warnings  # noqa: F401
import zlib  # noqa: F401
from typing import cast

import pypdf._cmap  # noqa: F401
import pypdf._codecs  # noqa: F401
import pypdf._codecs.adobe_glyphs  # noqa: F401
import pypdf._codecs.pdfdoc  # noqa: F401
import pypdf._codecs.std  # noqa: F401
import pypdf._codecs.symbol  # noqa: F401
import pypdf._codecs.zapfding  # noqa: F401
import pypdf._text_extraction  # noqa: F401
import pypdf._text_extraction._layout_mode  # noqa: F401
import pypdf.filters  # noqa: F401
from pypdf import PdfReader
from pypdf.generic import DictionaryObject

for _enc in (
    "utf-8",
    "utf-8-sig",
    "utf-16",
    "utf-16-be",
    "utf-16-le",
    "utf-32",
    "utf-32-be",
    "utf-32-le",
    "latin-1",
    "iso8859-1",
    "iso8859-15",
    "cp1252",
    "cp1250",
    "cp437",
    "mac-roman",
    "charmap",
    "ascii",
    "unicode-escape",
    "raw-unicode-escape",
):
    codecs.lookup(_enc)

logging.disable(logging.CRITICAL)


def reject_active_content(reader):
    stack = [reader.trailer["/Root"]]
    seen = set()
    while stack:
        item = stack.pop()
        if hasattr(item, "get_object"):
            item = item.get_object()
        identity = id(item)
        if identity in seen:
            continue
        seen.add(identity)
        if len(seen) > 100000:
            raise ValueError("PDF object complexity limit exceeded")
        if isinstance(item, dict):
            if any(
                key in item
                for key in (
                    "/OpenAction",
                    "/AA",
                    "/JS",
                    "/JavaScript",
                    "/EmbeddedFiles",
                    "/AcroForm",
                    "/XFA",
                )
            ):
                raise ValueError("Active PDF content is not accepted")
            if item.get("/S") in (
                "/JavaScript",
                "/Launch",
                "/SubmitForm",
                "/ImportData",
                "/GoToR",
            ) or item.get("/Subtype") in (
                "/RichMedia",
                "/FileAttachment",
                "/Movie",
                "/Sound",
                "/Screen",
            ):
                raise ValueError("Unsafe PDF action is not accepted")
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)


def restrict_process():
    """Linux syscall allowlist after imports: no network, file opens, subprocesses or writes."""
    if sys.platform != "linux":
        if os.environ.get("AV_REQUIRE_PDF_SANDBOX") == "true":
            raise RuntimeError("Linux sandbox required")
        return
    import ctypes
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (768 * 1024 * 1024, 768 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
    library = ctypes.CDLL("libseccomp.so.2", use_errno=True)
    library.seccomp_init.argtypes = [ctypes.c_uint32]
    library.seccomp_init.restype = ctypes.c_void_p
    library.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    library.seccomp_syscall_resolve_name.restype = ctypes.c_int
    library.seccomp_rule_add.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_int,
        ctypes.c_uint,
    ]
    library.seccomp_load.argtypes = [ctypes.c_void_p]
    library.seccomp_release.argtypes = [ctypes.c_void_p]
    # Default EPERM. Only memory, signal, time and existing stdio descriptor operations survive.
    context = library.seccomp_init(0x00050001)
    if not context:
        raise RuntimeError("Unable to initialize parser sandbox")
    try:
        for name in (
            "read",
            "write",
            "readv",
            "writev",
            "close",
            "fstat",
            "newfstatat",
            "lseek",
            "mmap",
            "mprotect",
            "munmap",
            "brk",
            "mremap",
            "madvise",
            "rt_sigaction",
            "rt_sigprocmask",
            "rt_sigreturn",
            "sigaltstack",
            "futex",
            "clock_gettime",
            "getpid",
            "gettid",
            "getrandom",
            "sched_yield",
            "exit",
            "exit_group",
        ):
            number = library.seccomp_syscall_resolve_name(name.encode())
            if number >= 0 and library.seccomp_rule_add(context, 0x7FFF0000, number, 0) != 0:
                raise RuntimeError("Unable to configure parser sandbox")
        if library.seccomp_load(context) != 0:
            raise RuntimeError("Unable to enforce parser sandbox")
    finally:
        library.seccomp_release(context)


def inspect_pdf(content: bytes) -> dict:
    if not content.startswith(b"%PDF-") or b"%%EOF" not in content[-1024:]:
        raise ValueError("Invalid PDF signature or trailer")
    reader = PdfReader(io.BytesIO(content), strict=False)
    if reader.is_encrypted or not 1 <= len(reader.pages) <= 20:
        raise ValueError("Encrypted PDF or invalid page count")
    reject_active_content(reader)
    root = cast(DictionaryObject, reader.trailer["/Root"])
    if any(key in root for key in ("/OpenAction", "/AA")):
        raise ValueError("Active document content is not accepted")
    pages = []
    total = 0
    for number, page in enumerate(reader.pages, 1):
        if page.get("/AA"):
            raise ValueError("Active page content is not accepted")
        text = page.extract_text() or ""
        total += len(text)
        if total > 500000:
            raise ValueError("Extracted content too large")
        pages.append({"page": number, "text": text})
    if len(json.dumps(pages, ensure_ascii=False).encode("utf-8")) > 700000:
        raise ValueError("Extracted document exceeds metadata limit")
    return {
        "sha256": hashlib.sha256(content).hexdigest(),
        "size": len(content),
        "mime_type": "application/pdf",
        "page_count": len(pages),
        "pages": pages,
        "trust": "untrusted_source_data",
        "evidence_review": "pending",
    }


if __name__ == "__main__":
    try:
        restrict_process()
        result = inspect_pdf(sys.stdin.buffer.read(10 * 1024 * 1024 + 1))
        sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode("utf-8"))
    except Exception as exc:
        sys.stderr.write(f"PDF validation failed: {type(exc).__name__}")
        sys.exit(1)
