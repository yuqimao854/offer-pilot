"""OfferPilot 对象存储：把用户上传的原文件保存到 Supabase Storage，并提取正文。"""

import io
import logging
import os
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import httpx
from dotenv import load_dotenv
from pypdf import PdfReader

logger = logging.getLogger(__name__)

load_dotenv(Path(__file__).resolve().parent / ".env")

# 根据扩展名决定文件类型，保证中文文本在浏览器中以 UTF-8 打开
CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".md": "text/plain; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
}


def _base_url() -> str:
    """去掉末尾斜杠和可能误填的 /rest/v1，得到项目根地址"""
    url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    if url.endswith("/rest/v1"):
        url = url[: -len("/rest/v1")].rstrip("/")
    return url


def _secret_key() -> str:
    return os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()


def _bucket() -> str:
    return os.getenv("SUPABASE_BUCKET", "").strip() or "offer-pilot-files"


def is_storage_configured() -> bool:
    """只有 URL 和后端密钥都配置后，才启用云端原文件存储"""
    return bool(_base_url() and _secret_key())


def _auth_headers() -> dict[str, str]:
    key = _secret_key()
    headers = {"apikey": key}
    # 新版 sb_secret_ 密钥不是 JWT，只放在 apikey 请求头中；旧版 service_role 密钥使用 Bearer
    if not key.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {key}"
    return headers


def _bucket_path() -> str:
    return quote(_bucket(), safe="")


def upload_to_oss(
    filename: str, content_bytes: bytes, content_type: str | None = None
) -> str | None:
    """上传原始文件，返回公开访问地址；未配置对象存储时返回 None"""
    if not is_storage_configured():
        return None

    ext = Path(filename).suffix.lower()
    if ext not in CONTENT_TYPES:
        raise RuntimeError("不支持的文件类型，仅支持 .pdf、.md、.txt")

    # 云端文件名只使用日期和随机字符串，避免中文文件名导致 URL 或上传失败
    # 原始文件名仍保存在 PostgreSQL 的 doc_name 字段中
    object_key = f"uploads/{datetime.now():%Y%m%d}-{uuid.uuid4().hex[:8]}{ext}"
    mime = content_type or CONTENT_TYPES[ext]
    headers = {
        **_auth_headers(),
        "Content-Type": mime,
        "x-upsert": "true",
    }
    try:
        response = httpx.post(
            f"{_base_url()}/storage/v1/object/{_bucket_path()}/{object_key}",
            headers=headers,
            content=content_bytes,
            timeout=60,
        )
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as error:
        # 不输出原始异常，避免请求头中的密钥进入日志
        raise RuntimeError(
            f"上传到 Supabase Storage 失败（{type(error).__name__}），请检查网络和对象存储配置"
        ) from None

    if not response.is_success:
        raise RuntimeError(
            f"上传到 Supabase Storage 失败（HTTP {response.status_code}），"
            "请检查存储桶是否存在以及后端密钥是否正确"
        ) from None

    return f"{_base_url()}/storage/v1/object/public/{_bucket_path()}/{object_key}"


# 兼容别名，保存原文件和手动输入的文字都使用同一个上传函数
upload_file_to_storage = upload_to_oss


def delete_from_oss(file_url: str) -> None:
    """删除本应用存储桶中的原文件，用于入库失败回滚和测试清理"""
    prefix = f"{_base_url()}/storage/v1/object/public/{_bucket_path()}/"
    if not is_storage_configured() or not file_url.startswith(prefix):
        raise RuntimeError("无法删除该文件：对象存储未配置或文件地址不属于当前存储桶")
    object_key = file_url[len(prefix):]
    try:
        response = httpx.request(
            "DELETE",
            f"{_base_url()}/storage/v1/object/{_bucket_path()}",
            headers=_auth_headers(),
            json={"prefixes": [object_key]},
            timeout=30,
        )
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as error:
        raise RuntimeError(f"删除 Supabase Storage 文件失败（{type(error).__name__}）") from None
    if not response.is_success:
        raise RuntimeError(f"删除 Supabase Storage 文件失败（HTTP {response.status_code}）")


def extract_text_from_file(filename: str, content_bytes: bytes) -> str:
    """提取 PDF、Markdown 或纯文本文件中的正文"""
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(content_bytes))
            if reader.is_encrypted and not reader.decrypt(""):
                raise ValueError("PDF 已加密，请先解除密码后再上传")
            pages = [page.extract_text() or "" for page in reader.pages]
            text = "\n".join(pages)
        except ValueError as error:
            if str(error) == "PDF 已加密，请先解除密码后再上传":
                raise
            raise ValueError("无法解析该 PDF，请确认文件没有损坏或加密") from None
        except Exception:
            raise ValueError("无法解析该 PDF，请确认文件没有损坏或加密") from None
    elif ext in (".md", ".txt"):
        # utf-8-sig 与 UTF-8 兼容，同时会去掉文件开头可能存在的 BOM
        text = content_bytes.decode("utf-8-sig", errors="replace")
    else:
        raise ValueError("不支持的文件类型，仅支持 .pdf、.md、.txt")

    # PostgreSQL 文本字段不能保存 NUL 字符
    return text.replace("\x00", "").strip()
