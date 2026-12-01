"""AI 连接测试。"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services.ai_chat import AiChatError, complete_chat

router = APIRouter(prefix="/ai", tags=["ai"])


class AiTestRequest(BaseModel):
    """测试连接时提交的三项配置，不写入设置。"""

    ai_base_url: str = ""
    ai_api_key: str = ""
    ai_model: str = ""


@router.post("/test")
def test_ai(body: AiTestRequest) -> dict:
    """用当前表单值发一条 ping，确认地址、密钥和模型可用。"""
    if not (body.ai_base_url.strip() and body.ai_api_key.strip() and body.ai_model.strip()):
        raise HTTPException(status_code=400, detail="请填写接口地址、密钥和模型")
    try:
        content = complete_chat(
            body.ai_base_url,
            body.ai_api_key,
            body.ai_model,
            [{"role": "user", "content": "ping"}],
            30,
        )
    except AiChatError as exc:
        raise HTTPException(status_code=502, detail="模型请求失败") from exc
    if not content.strip():
        raise HTTPException(status_code=502, detail="模型请求失败")
    return {"ok": True}
