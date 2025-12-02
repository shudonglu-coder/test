"""示例：Scrapy Downloader Middleware，通过 HTTP 调用 sign_service.py 获取 headers。

说明：
- 这是一个独立示例文件，不依赖具体项目结构，你可以复制到 Scrapy 项目里按需调整。
- 工作流程：
  1. Scrapy 生成请求（指向 gappapi.deliverynow.vn 的接口 URL）。
  2. 本中间件在 process_request 中：
     - 调用本机的签名服务：http://127.0.0.1:9000/sign?url=... ;
     - 拿到 headers JSON；
     - 将这些 headers 写回 Scrapy 的 Request；
  3. Scrapy Downloader 用修改后的 Request 发出真实 HTTP 请求。

使用前提：
- 你已经在本机启动了 sign_service.py：

    uvicorn sign_service:app --host 127.0.0.1 --port 9000 --reload

- Scrapy 项目的 settings.py 里启用了该中间件（见本文件底部的注释）。
"""

from __future__ import annotations

import logging
from typing import Dict

import requests
from scrapy import Request
from scrapy.crawler import Crawler
from scrapy.http import Response
from scrapy.spiders import Spider

logger = logging.getLogger(__name__)


class HttpSignProvider:
    """通过 HTTP 调用签名服务，获取 headers。

    这里用同步的 requests 请求，方便在 Scrapy Downloader Middleware 中使用。
    """

    def __init__(self, base_url: str) -> None:
        # 比如 "http://127.0.0.1:9000"
        self.base_url = base_url.rstrip("/")

    def sign(self, url: str) -> Dict[str, str]:
        """调用签名服务的 /sign 接口，返回 headers 字典。"""
        sign_url = f"{self.base_url}/sign"
        try:
            resp = requests.get(sign_url, params={"url": url}, timeout=5)
            resp.raise_for_status()
            data = resp.json()
            headers = data.get("headers") or {}

            if not isinstance(headers, dict):
                logger.warning("sign_service 返回的 headers 不是 dict: %r", headers)
                return {}

            return {str(k): str(v) for k, v in headers.items()}
        except Exception as e:
            logger.error("调用签名服务失败: %s", e)
            return {}


class ShopeeFoodSignDownloaderMiddleware:
    """示例 Downloader Middleware：给 ShopeeFood API 请求自动加签名 headers。

    逻辑：
    - 只对目标域名 (gappapi.deliverynow.vn) 生效；
    - process_request 中先调用签名服务获取 headers，再更新 request.headers。
    """

    def __init__(self, sign_provider: HttpSignProvider, target_domain: str) -> None:
        self.sign_provider = sign_provider
        self.target_domain = target_domain

    @classmethod
    def from_crawler(cls, crawler: Crawler) -> "ShopeeFoodSignDownloaderMiddleware":
        settings = crawler.settings

        # 从 settings 读取签名服务地址和目标域名，提供默认值便于快速测试
        base_url = settings.get("SIGN_SERVICE_URL", "http://127.0.0.1:9000")
        target_domain = settings.get("SHOPEEFOOD_API_DOMAIN", "gappapi.deliverynow.vn")

        provider = HttpSignProvider(base_url)
        return cls(provider, target_domain)

    def process_request(self, request: Request, spider: Spider):
        # 1. 只处理目标域名的请求
        if self.target_domain not in request.url:
            return None

        logger.debug("为请求加签名 headers: %s", request.url)

        # 2. 调用签名服务
        headers = self.sign_provider.sign(request.url)
        if not headers:
            logger.warning("未能从签名服务获取 headers，继续使用原始请求头: %s", request.url)
            return None

        # 3. 合并 headers 到 Scrapy Request 上
        for key, value in headers.items():
            # Scrapy 的 headers 是大小写不敏感的字典，这里统一转为 bytes
            request.headers[key] = value

        return None


# =============================
# 使用方式示例（在 Scrapy 项目中）
# =============================

# 1. 在你的 Scrapy 项目的 settings.py 中启用中间件：
#
# DOWNLOADER_MIDDLEWARES = {
#     # 数字表示优先级，可根据项目需要调整
#     'your_project_name.scrapy_sign_middleware.ShopeeFoodSignDownloaderMiddleware': 543,
# }
#
# # 配置签名服务地址和 API 域名（可选，不配时用默认值）：
# SIGN_SERVICE_URL = 'http://127.0.0.1:9000'
# SHOPEEFOOD_API_DOMAIN = 'gappapi.deliverynow.vn'
#
# 2. 在 Spider 中只需正常写请求即可，例如：
#
# import scrapy
#
# class ShopeeFoodSpider(scrapy.Spider):
#     name = 'shopeefood'
#
#     def start_requests(self):
#         ids = [102229, 22194, 22370, 316876, 316882]
#         base_url = 'https://gappapi.deliverynow.vn/api/delivery/get_detail?id_type=2&request_id='
#         for rid in ids:
#             url = base_url + str(rid)
#             yield scrapy.Request(url, callback=self.parse_detail)
#
#     def parse_detail(self, response):
#         # 如果接口返回 JSON：
#         data = response.json()
#         # 后续就交给你的 pipelines 处理即可
#         yield data
#
# 3. 启动前记得先跑起 sign_service.py：
#
#    uvicorn sign_service:app --host 127.0.0.1 --port 9000 --reload
#
# 这样 Scrapy 在每次访问 gappapi.deliverynow.vn 时，都会先调用签名服务，
# 自动为请求加上 Playwright/页面 JS 生成的加密 headers，spider 端完全不用关心加密细节。
 