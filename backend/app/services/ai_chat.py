"""OpenAI 兼容对话调用。不记录密钥和正文。"""

import json
import logging
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)


class AiChatError(Exception):
    """模型请求失败，或回复不是分组 JSON。"""


def chat_url(base_url: str) -> str:
    """去掉空白和末尾斜杠，必要时补上对话补全路径。"""
    text = base_url.strip().rstrip("/")
    if text.endswith("/chat/completions"):
        return text
    return f"{text}/chat/completions"


def chat_payload(model: str, base_url: str, messages: list[dict]) -> dict:
    """组装对话请求。DeepSeek 默认会思考，分组时关掉。"""
    body = {"model": model.strip(), "temperature": 0, "stream": False, "messages": messages}
    if urlparse(chat_url(base_url)).hostname == "api.deepseek.com":
        body["thinking"] = {"type": "disabled"}
    return body


def parse_reply(content: str) -> dict:
    """去掉可选的 markdown 围栏后解析分组 JSON。"""
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AiChatError("模型回复不是 JSON") from exc
    if not isinstance(data, dict) or not isinstance(data.get("assign"), list) or not isinstance(data.get("create"), list):
        raise AiChatError("模型回复不是分组 JSON")
    return data


def complete_chat(base_url: str, api_key: str, model: str, messages: list[dict], timeout: float) -> str:
    """发送一轮对话，返回助手正文。失败抛 AiChatError。"""
    url = chat_url(base_url)
    logger.info("ai chat request host=%s timeout=%s", urlparse(url).hostname, timeout)
    try:
        response = httpx.post(
            url,
            headers={"Authorization": f"Bearer {api_key.strip()}"},
            json=chat_payload(model, base_url, messages),
            timeout=timeout,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
    except Exception as exc:
        logger.warning("ai chat failed error=%s", type(exc).__name__)
        raise AiChatError("模型请求失败") from exc
    if not isinstance(content, str) or not content.strip():
        raise AiChatError("模型回复为空")
    return content
