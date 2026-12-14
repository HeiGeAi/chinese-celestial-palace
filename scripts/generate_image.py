#!/usr/bin/env python3
import argparse
import base64
import binascii
import io
import warnings

try:
    from PIL import Image, UnidentifiedImageError
except ImportError as error:
    raise SystemExit("请先安装图片校验依赖：python3 -m pip install -r requirements.txt") from error

import ipaddress
import json
import math
import os
import re
import tempfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


DEFAULT_MODEL = "gpt-image-2"
MAX_RESPONSE_BYTES = 64 * 1024 * 1024
IMAGE_SIGNATURES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"RIFF")


def _script_version():
    try:
        version = (Path(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").strip()
        return version or "dev"
    except OSError:
        return "dev"


USER_AGENT = f"Chinese-Celestial-Palace/{_script_version()}"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


class _HttpsOnlyRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlsplit(newurl)
        if parsed.scheme != "https" or not parsed.hostname:
            if fp is not None:
                fp.close()
            raise ValueError("生图结果重定向到了非 HTTPS 地址")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_NO_REDIRECT_OPEN = build_opener(_NoRedirect).open
_FOLLOW_REDIRECT_OPEN = build_opener(_HttpsOnlyRedirectHandler).open


def _is_loopback(hostname):
    if hostname == "localhost":
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def image_endpoint(base_url):
    if not base_url or not base_url.strip():
        raise ValueError("缺少接口地址：请设置 IMAGE_API_BASE_URL 环境变量或传 --base-url（服务根地址，如 https://example.com/v1）")
    base_url = base_url.strip()
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("IMAGE_API_BASE_URL 必须是有效的 HTTP(S) URL")
    if parsed.scheme != "https" and not _is_loopback(parsed.hostname):
        raise ValueError("IMAGE_API_BASE_URL 必须使用 HTTPS")
    clean = base_url.rstrip("/")
    return clean if clean.endswith("/images/generations") else f"{clean}/images/generations"


def _read_limited(response, limit=MAX_RESPONSE_BYTES):
    data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("生图接口响应超过 64 MiB 安全上限")
    return data


def _http_error(error, secret=None):
    detail = None
    try:
        raw = error.read(4097)[:4096]
    except OSError:
        raw = b""
    finally:
        close = getattr(error, "close", None)
        if callable(close):
            close()
    if raw:
        try:
            payload = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            payload = None
        if isinstance(payload, dict):
            err_field = payload.get("error")
            if isinstance(err_field, dict):
                detail = err_field.get("message")
            elif isinstance(err_field, str):
                detail = err_field
            if not detail:
                detail = payload.get("message")
    if detail:
        detail = re.sub(r"(?i)Bearer\s+\S+|sk-[A-Za-z0-9_-]{8,}", "[REDACTED]", str(detail))
        if secret:
            detail = detail.replace(secret, "[REDACTED]")
    suffix = f"：{detail[:300]}" if detail else ""
    return RuntimeError(f"生图接口 HTTP {error.code}{suffix}")


MAX_IMAGE_PIXELS = 32_000_000


def _valid_image(data):
    """Check structure and decode pixels before replacing any existing output."""
    if not data or len(data) > MAX_RESPONSE_BYTES:
        return False
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                if image.format not in {"PNG", "JPEG", "WEBP"}:
                    return False
                width, height = image.size
                if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                    return False
                image.verify()
            # verify() checks containers; load() also validates compressed pixels.
            with Image.open(io.BytesIO(data)) as image:
                image.load()
    except (OSError, ValueError, SyntaxError, UnidentifiedImageError,
            Image.DecompressionBombError, Image.DecompressionBombWarning):
        return False
    return True


def image_bytes_from_payload(payload, opener=None, timeout=300):
    # 结果图下载不带凭证，允许跟随重定向（CDN 302 签名链接）；API 请求仍禁重定向
    opener = opener or _FOLLOW_REDIRECT_OPEN
    data = payload.get("data") if isinstance(payload, dict) else None
    candidate = data[0] if isinstance(data, list) and data else None
    if not isinstance(candidate, dict):
        raise ValueError("生图响应缺少 data[0]")

    encoded = candidate.get("b64_json")
    if encoded is not None and encoded != "":
        if not isinstance(encoded, str) or len(encoded) > ((MAX_RESPONSE_BYTES + 2) // 3) * 4 + 128:
            raise ValueError("生图响应包含无效或过大的 base64")
        if encoded.startswith("data:"):
            encoded = encoded.partition(",")[2]
        try:
            image = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as error:
            raise ValueError("生图响应包含无效 base64") from error
    elif candidate.get("url") is not None:
        image_url = candidate["url"]
        if not isinstance(image_url, str) or not image_url.strip():
            raise ValueError("生图结果 URL 必须使用 HTTPS")
        parsed = urlsplit(image_url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("生图结果 URL 必须使用 HTTPS")
        request = Request(image_url, headers={"Accept": "image/*", "User-Agent": USER_AGENT})
        try:
            with opener(request, timeout=timeout) as response:
                final = urlsplit(response.geturl())
                if final.scheme != "https":
                    raise ValueError("生图结果重定向到了非 HTTPS 地址")
                content_type = response.headers.get_content_type()
                if not content_type.startswith("image/"):
                    raise ValueError("生图结果 URL 未返回图片")
                image = _read_limited(response)
        except HTTPError as error:
            raise _http_error(error) from error
        except URLError as error:
            raise RuntimeError(f"下载生图结果失败：{error.reason}") from error
    else:
        raise ValueError("生图响应缺少 b64_json 或 url")

    if not image or not _valid_image(image):
        raise ValueError("生图响应不是受支持的 PNG、JPEG 或 WebP 图片")
    return image


def _prepare_output_path(output):
    raw = Path(output).expanduser()
    if raw.is_symlink():
        raise ValueError("输出路径不能是符号链接")
    resolved = raw.resolve()
    if resolved.exists() and resolved.is_dir():
        raise ValueError("输出路径不能是目录")
    return resolved


def _write_atomic(output, data):
    if not _valid_image(data):
        raise ValueError("图片损坏、格式不支持或尺寸超限")
    output = _prepare_output_path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent, prefix=f".{output.name}.", delete=False) as handle:
            temp_path = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, output)
    except Exception:
        if temp_path:
            temp_path.unlink(missing_ok=True)
        raise
    return output


def generate_image(
    prompt,
    output,
    size="1536x2048",
    base_url=None,
    model=None,
    timeout=300,
    opener=None,
):
    key = os.environ.get("IMAGE_API_KEY")
    if not key:
        raise ValueError("缺少 IMAGE_API_KEY 环境变量")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout 必须大于 0")
    output = _prepare_output_path(output)
    opener = opener or _NO_REDIRECT_OPEN
    prompt = prompt.strip()
    if not prompt:
        raise ValueError("提示词不能为空")
    if not re.fullmatch(r"(?:\d{3,5}x\d{3,5}|[124]K)", size):
        raise ValueError("size 必须是像素尺寸或 1K、2K、4K")
    if "x" in size:
        width, height = (int(part) for part in size.split("x"))
        if not (256 <= width <= 8192 and 256 <= height <= 8192):
            raise ValueError("size 宽高必须在 256 到 8192 像素之间")
    model = model or os.environ.get("IMAGE_API_MODEL", DEFAULT_MODEL)
    if not model.strip():
        raise ValueError("IMAGE_API_MODEL 不能为空")
    endpoint = image_endpoint(base_url or os.environ.get("IMAGE_API_BASE_URL", ""))
    body = json.dumps(
        {"model": model, "prompt": prompt, "n": 1, "size": size},
        ensure_ascii=False,
    ).encode("utf-8")
    request = Request(
        endpoint,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with opener(request, timeout=timeout) as response:
            raw = _read_limited(response)
    except HTTPError as error:
        raise _http_error(error, key) from error
    except URLError as error:
        raise RuntimeError(f"生图接口连接失败：{error.reason}") from error
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ValueError("生图接口返回了无效 JSON") from error
    return _write_atomic(output, image_bytes_from_payload(payload, timeout=timeout))


def _prompt_from_args(args):
    if args.prompt is not None:
        return args.prompt
    path = Path(args.prompt_file).expanduser()
    if path.stat().st_size > 1024 * 1024:
        raise ValueError("提示词文件超过 1 MiB")
    return path.read_text(encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="使用 OpenAI 兼容 Images API 生成一张图片")
    prompt_group = parser.add_mutually_exclusive_group(required=True)
    prompt_group.add_argument(
        "--prompt",
        help="提示词文本。注意：该参数会出现在 shell history 和进程列表中，敏感内容请改用 --prompt-file",
    )
    prompt_group.add_argument("--prompt-file")
    parser.add_argument("--output", required=True)
    parser.add_argument("--size", default="1536x2048")
    parser.add_argument(
        "--base-url",
        default=os.environ.get("IMAGE_API_BASE_URL"),
        help="OpenAI 兼容服务的根地址（如 https://example.com/v1），不要传完整的 /images/generations endpoint；未传时读取 IMAGE_API_BASE_URL，没有默认地址",
    )
    parser.add_argument("--model", default=os.environ.get("IMAGE_API_MODEL", DEFAULT_MODEL))
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    try:
        result = generate_image(
            _prompt_from_args(args),
            args.output,
            size=args.size,
            base_url=args.base_url,
            model=args.model,
            timeout=args.timeout,
        )
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"错误：{error}\n")
    print(result)


if __name__ == "__main__":
    main()
