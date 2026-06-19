#!/usr/bin/env python3
"""Resume Builder — static files + DeepSeek AI polish API."""

import json
import os
import logging
from pathlib import Path
import aiohttp
from aiohttp import web

HOST = "127.0.0.1"
PORT = 8766
STATIC_ROOT = Path(__file__).resolve().parent
DEEPSEEK_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
DEEPSEEK_URL = "https://api.deepseek.com/v1/chat/completions"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("resume-builder")


async def static_handler(request: web.Request) -> web.Response:
    path = request.match_info.get("path", "index.html")
    if not path or path == "/":
        path = "index.html"
    file_path = STATIC_ROOT / path
    try:
        file_path = file_path.resolve()
        file_path.relative_to(STATIC_ROOT.resolve())
    except (ValueError, FileNotFoundError):
        raise web.HTTPNotFound()
    if not file_path.is_file():
        raise web.HTTPNotFound()
    return web.FileResponse(file_path)


async def polish_handler(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except json.JSONDecodeError:
        raise web.HTTPBadRequest(text="Invalid JSON")

    text = body.get("text", "").strip()
    style = body.get("style", "professional")

    if not text:
        return web.json_response({"polished": text, "style": style, "changed": False})

    # Map template names → polish styles
    STYLE_MAP = {
        "standard": "professional", "tech": "professional", "minimal": "professional",
        "creative": "creative", "bilingual": "bilingual",
        "concise": "concise", "professional": "professional",
    }
    style = STYLE_MAP.get(style, "professional")

    prompts = {
        "professional": "请优化以下简历文案，使其更专业、更有影响力。使用有力的动词，尽量加入量化成果。保持原意和长度，直接返回优化后的文本，不要解释。\n\n原文：",
        "concise": "请将以下简历文案精简为一句话（20字以内），删除所有冗余修饰，只保留最核心的成果和技能。直接返回精简后的一句话，不要解释。\n\n原文：",
        "creative": "请用更有创意和吸引力的方式重写以下简历文案，融入行业热词。保持原意，直接返回重写后的文本，不要解释。\n\n原文：",
        "bilingual": "请将以下简历文案润色为专业中英双语版本，先中文后英文，用「/」分隔。英文要地道，不要直译。直接返回结果，不要解释。\n\n原文：",
    }
    prompt = prompts.get(style, prompts["professional"]) + text

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                DEEPSEEK_URL,
                headers={
                    "Authorization": f"Bearer {DEEPSEEK_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "deepseek-chat",
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 800,
                },
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                if resp.status != 200:
                    err = await resp.text()
                    logger.error(f"DeepSeek error {resp.status}: {err[:200]}")
                    return web.json_response(
                        {"polished": text, "style": style, "changed": False},
                        status=502,
                    )
                data = await resp.json()
                result = data["choices"][0]["message"]["content"].strip()
                # Remove common AI prefixes
                for prefix in ("优化后的文本：", "优化后：", "以下是", "文案：", "```", "**"):
                    if result.startswith(prefix):
                        result = result[len(prefix):].strip()
                for suffix in ("```",):
                    if result.endswith(suffix):
                        result = result[:-len(suffix)].strip()

    except Exception as e:
        logger.error(f"DeepSeek call failed: {e}")
        return web.json_response(
            {"polished": text, "style": style, "changed": False},
            status=502,
        )

    changed = result != text
    logger.info(f"[/polish] style={style} len: {len(text)}→{len(result)} changed={changed}")
    return web.json_response({"polished": result, "style": style, "changed": changed})


def create_app() -> web.Application:
    app = web.Application()
    app.router.add_route("GET", "/{path:.*}", static_handler)
    app.router.add_post("/polish", polish_handler)
    return app


if __name__ == "__main__":
    logger.info(f"📄 Resume Builder → http://{HOST}:{PORT}")
    app = create_app()
    web.run_app(app, host=HOST, port=PORT, print=None)
