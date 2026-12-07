"""Small checks every download and unpack goes through.

Steady downloads three kinds of things: its own updates, AI models, and one helper program (the Real-ESRGAN
upscaler). Each file is checked against a SHA-256 written into this code before it is used, so a file that was
swapped on the server (or damaged on the way) is refused instead of run. Zips are unpacked only inside their
own folder, whatever names they carry."""
import hashlib
import os
import re
from urllib.parse import urlparse

# SHA-256 of the files Steady fetches on first use (pinned 2026-12-06 from the URLs in the modules that use them;
# the LaMa value also matches the check in installer/build_payload.sh)
PINNED = {
    "isnet-general-use.onnx": "60920e99c45464f2ba57bee2ad08c919a52bbf852739e96947fbb4358c0d964a",
    "vit_b-encoder-quant.onnx": "cf99a3b79eea0ac4f7c9b06cdce5b2763ff41a3f631213c748d497cba233df6a",
    "vit_b-decoder-quant.onnx": "40b02c2f694bb87b8360bb04ad8aaa84eab9673f4092b4911e0513890812b42e",
    "lama_fp32.onnx": "1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6",
    "realesrgan-ncnn-vulkan-20220424-windows.zip": "abc02804e17982a3be33675e4d471e91ea374e65b70167abc09e31acb412802d",
}

_VERSION = re.compile(r"^\d{1,4}\.\d{1,4}(\.\d{1,4})?(-(alpha|beta|rc)(\.\d{1,4})?)?$")
_LOCAL = ("127.0.0.1", "localhost", "::1")


class Unsafe(ValueError):
    """A download or an update failed a safety check. Nothing was changed."""


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def check_file(path, want):
    """Refuse (and delete) a file whose SHA-256 is not `want`. A missing `want` is refused too."""
    if not want:
        _rm(path)
        raise Unsafe("This download has no checksum to check it against, so Steady did not use it.")
    if sha256_file(path).lower() != want.lower():
        _rm(path)
        raise Unsafe("The download is damaged (checksum does not match). Nothing was changed.")


def check_pinned(path, name=None):
    check_file(path, PINNED.get(name or os.path.basename(path)))


def url_ok(url):
    """Only https (plain http only to this computer, for the tests' local servers). No file://, ftp:// ..."""
    u = urlparse(str(url or ""))
    if u.scheme == "https" and u.hostname:
        return True
    return u.scheme == "http" and (u.hostname or "") in _LOCAL


def check_url(url):
    if not url_ok(url):
        raise Unsafe("Steady refused a download address that is not secure.")
    return url


def version_ok(v):
    """A version is used as a folder name: only numbers, dots and a beta/rc tag - never ../ or a drive."""
    return bool(_VERSION.match(str(v or "")))


def file_name_ok(name):
    n = str(name or "")
    return bool(n) and n == os.path.basename(n) and n not in (".", "..") and not re.search(r'[\\/:*?"<>|\x00-\x1f]', n)


def member_path(root, name):
    """Where zip member `name` may go inside `root`, or Unsafe if it would land anywhere else."""
    n = str(name).replace("\\", "/")
    if not n or n.startswith("/") or re.match(r"^[A-Za-z]:", n) or ".." in n.split("/") or "\x00" in n:
        raise Unsafe("Unsafe file in the download: " + str(name)[:80])
    root_abs = os.path.realpath(root)
    dst = os.path.realpath(os.path.join(root_abs, *[p for p in n.split("/") if p]))
    if os.path.commonpath([root_abs, dst]) != root_abs:
        raise Unsafe("Unsafe file in the download: " + str(name)[:80])
    return dst


def check_zip(z, root):
    """Every member of zipfile `z` must stay inside `root`."""
    for n in z.namelist():
        member_path(root, n)


def _rm(path):
    try:
        os.remove(path)
    except OSError:
        pass
