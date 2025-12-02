"""示例：基于 Playwright 的签名服务（HTTP），用于给 Scrapy 提供加密 headers。

说明：
- 这是一个独立示例文件，不会影响你现有的 2.py。
- 使用 FastAPI + Playwright：
  - 服务启动时：打开 https://shopeefood.vn/ ，等待 window.screen.bbb 可用；
  - 提供 /sign 接口：接收一个 url，调用 window.screen.bbb(url) 生成安全参数，然后和固定 headers 合并后返回给调用方。
- Scrapy 侧可以通过 Downloader Middleware 调用这个服务，把返回的 headers 加到 Request 上再发请求。

依赖：
- pip install "playwright" "fastapi" "uvicorn[standard]"
- playwright install chromium

运行：
    uvicorn sign_service:app --host 127.0.0.1 --port 9000 --reload
"""

import asyncio
import os
from typing import Dict, Optional

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel
from playwright.async_api import async_playwright, Page, Browser, Playwright

# =========================
# 可配置参数（后续你可以抽出去）
# =========================

START_URL = "https://shopeefood.vn/"

# 判定 JS 环境准备就绪（这里假设 window.screen.bbb 存在即可）
JS_READY_FUNCTION = "() => window.screen && window.screen.bbb"

# 生成签名的 JS 函数表达式：
# 约定：传入 (url, options) 两个参数，其中 options 现在用不到，先传 undefined
SIGN_FUNCTION_EXPR = "(url, options) => window.screen.bbb(url, options)"

# 固定 headers（来自你原来的 2.py，可以按需再补充/修改）
BASE_HEADERS: Dict[str, str] = {
    "accept": "application/json, text/plain, */*",
    "accept-language": "zh-CN,zh;q=0.9,en;q=0.9,en-GB;q=0.8,en-US;q=0.7",
    "cache-control": "no-cache",
    "pragma": "no-cache",
    "priority": "u=1, i",
    "sec-ch-ua": '"Chromium";v="142", "Microsoft Edge";v="142", "Not A(Brand";v="99"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Linux"',
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "cross-site",
    "x-foody-access-token": "",
    "x-foody-api-version": "1",
    "x-foody-app-type": "1004",
    "x-foody-client-id": "",
    "x-foody-client-language": "vi",
    "x-foody-client-type": "1",
    "x-foody-client-version": "3.0.0",
}

# 需要本地替换的 JS 资源示例（可选）：
VENDOR_JS_URL = "https://shopeefood.vn/app/assets/js/vendor-44af7fe3567cabf1519c.js"
VENDOR_LOCAL_PATH = "./vendor-44af7fe3567cabf1519c.js"  # 你当前目录已有该文件


# =========================
# Playwright 全局实例
# =========================

app = FastAPI(title="Playwright Sign Service", version="0.1.0")

_playwright: Optional[Playwright] = None
_browser: Optional[Browser] = None
_page: Optional[Page] = None


async def _handle_route(route):
    """示例 route 处理：把指定的 vendor JS 替换成本地文件，逻辑与 2.py 类似。"""
    request = route.request
    url = request.url

    # 只处理我们关心的 JS 文件
    if url == VENDOR_JS_URL and os.path.exists(VENDOR_LOCAL_PATH):
        try:
            with open(VENDOR_LOCAL_PATH, "r", encoding="utf-8") as f:
                content = f.read()
            await route.fulfill(
                status=200,
                content_type="application/javascript",
                body=content,
            )
            print(f"[route] 替换 JS: {url} -> {VENDOR_LOCAL_PATH}")
            return
        except Exception as e:
            print(f"[route] 读取本地 JS 失败: {e}")

    # 其他请求一律放行
    await route.continue_()


async def init_playwright_once():
    """启动 Playwright + 浏览器 + 页面，只初始化一次。"""
    global _playwright, _browser, _page

    if _page is not None:
        return

    print("[sign_service] 初始化 Playwright...")

    _playwright = await async_playwright().start()
    _browser = await _playwright.chromium.launch(headless=True)
    _page = await _browser.new_page()

    # 设置路由拦截，用于 JS 替换
    await _page.route("**/*", _handle_route)

    # 打开入口页面
    await _page.goto(START_URL, timeout=0)
    await _page.wait_for_load_state("networkidle", timeout=0)

    # 等待 bbb 等 JS 准备好
    await _page.wait_for_function(JS_READY_FUNCTION)
    print("[sign_service] JS 环境已就绪 (window.screen.bbb 可用)")


async def close_playwright():
    global _playwright, _browser, _page
    try:
        if _browser is not None:
            await _browser.close()
        if _playwright is not None:
            await _playwright.stop()
    finally:
        _browser = None
        _page = None
        _playwright = None


class SignResponse(BaseModel):
    headers: Dict[str, str]


@app.on_event("startup")
async def on_startup():
    # 服务启动时初始化 Playwright
    await init_playwright_once()


@app.on_event("shutdown")
async def on_shutdown():
    # 优雅关闭 Playwright
    await close_playwright()


@app.get("/health")
async def health_check():
    """简单健康检查接口。"""
    ok = _page is not None
    return {"status": "ok" if ok else "not_ready"}


@app.get("/sign", response_model=SignResponse)
async def sign(url: str = Query(..., description="需要签名的完整请求 URL")):
    """给定接口 URL，返回合并后的 headers（固定 headers + bbb 动态 headers）。"""
    if _page is None:
        raise HTTPException(status_code=503, detail="Playwright page not ready")

    try:
        # 确保 JS 环境仍然可用
        await _page.wait_for_function(JS_READY_FUNCTION)

        # 生成安全参数：这里按照 sign_function(url, undefined) 的约定来调用
        js_code = f"({SIGN_FUNCTION_EXPR})"
        security_params = await _page.evaluate(js_code, url, None)

        if not isinstance(security_params, dict):
            raise ValueError("security_params is not a dict")

        headers = {**BASE_HEADERS, **security_params}
        return SignResponse(headers=headers)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"sign error: {e}")


# 如果你想用 "python sign_service.py" 直接启动，也可以：
if __name__ == "__main__":
    import uvicorn

    uvicorn.run("sign_service:app", host="127.0.0.1", port=9000, reload=True)
