"""按任务选择模型和思考模式，类似前端根据不同场景调用不同的处理函数。"""

import os
import re
from dataclasses import dataclass
from typing import Any, Literal

from dotenv import load_dotenv

# 任务名称只能是以下三种，类似 TypeScript 的联合类型
TaskType = Literal["analyze", "summary", "interview"]


@dataclass
class RouteConfig:
    """一次模型调用的路由配置。thinking_enabled 为 None 表示使用模型默认行为。"""

    model: str
    extra_body: dict[str, Any] | None = None
    thinking_enabled: bool | None = None
    tier: str = "smart"


def _load_models() -> tuple[str, str, bool]:
    """调用时再读取环境变量，确保 load_dotenv() 已经执行。"""
    load_dotenv()
    smart_model = os.getenv("LLM_MODEL", "gpt-4o-mini")
    # 未配置快速模型时，继续使用主模型
    fast_model = os.getenv("LLM_FAST_MODEL", "").strip() or smart_model
    disable_thinking = (
        os.getenv("LLM_FAST_DISABLE_THINKING", "true").strip().lower()
        not in ("0", "false", "no")
    )
    return smart_model, fast_model, disable_thinking


def _supports_qwen_thinking_toggle(model: str) -> bool:
    """判断是否为可以开关深度思考的通义千问混合思考模型。"""
    name = model.strip().lower()
    base_url = os.getenv("LLM_BASE_URL", "").strip().lower()

    # OpenRouter 使用自己的 reasoning 参数，不发送通义千问的 enable_thinking
    if "openrouter.ai" in base_url:
        return False

    # 兼容带有厂商前缀的模型名，例如 Qwen/Qwen3-8B
    if name.startswith("qwen/"):
        name = name[len("qwen/"):]

    # 这些专用模型只支持思考或只支持非思考，保留其默认行为
    if any(part in name for part in ("thinking", "-instruct", "deepseek", "coder", "embedding")):
        return False
    if name in ("qwen3.7-max-preview", "qwen3.7-max-2026-05-17", "qwen3.8-2.4t-a95b"):
        return False

    # 早期 qwen-plus / qwen-flash 快照不支持切换思考模式
    old_snapshot = re.fullmatch(r"qwen-(?:plus|flash)-(\d{4}-\d{2}-\d{2})", name)
    if old_snapshot and old_snapshot.group(1) < "2025-04-28":
        return False

    # 例如 qwen3.5-flash、qwen3.6-plus、qwen3-max、qwen-plus、qwen-flash
    return bool(re.fullmatch(r"(?:qwen3(?:\.\d+)?(?:-.+)?|qwen-(?:plus|flash)(?:-latest|-\d{4}-\d{2}-\d{2})?)", name))


def select_route(task: TaskType) -> RouteConfig:
    """分析简历和压缩摘要走快速路线，模拟面试保留主模型的默认思考行为。"""
    smart_model, fast_model, disable_thinking = _load_models()

    if task in ("analyze", "summary"):
        if disable_thinking and _supports_qwen_thinking_toggle(fast_model):
            return RouteConfig(
                model=fast_model,
                extra_body={"enable_thinking": False},
                thinking_enabled=False,
                tier="fast",
            )
        return RouteConfig(model=fast_model, tier="fast")

    if task == "interview":
        return RouteConfig(model=smart_model, tier="smart")

    raise ValueError(f"未知任务类型: {task}")


def build_chat_kwargs(route: RouteConfig) -> dict[str, Any]:
    """生成可直接用 ** 展开的 SDK 参数；默认路线不额外发送任何参数。"""
    kwargs: dict[str, Any] = {"model": route.model}
    if route.extra_body:
        kwargs["extra_body"] = dict(route.extra_body)
    return kwargs


def get_routing_summary() -> dict[str, Any]:
    """只返回公开的路由信息供健康检查使用，不包含密钥或服务地址。"""
    smart_model, _, _ = _load_models()
    fast_route = select_route("analyze")
    return {
        "smart_model": smart_model,
        "fast_model": fast_route.model,
        "fast_thinking_disabled": fast_route.thinking_enabled is False,
    }
