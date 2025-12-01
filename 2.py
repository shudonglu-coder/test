import asyncio
import os
import json
from playwright.async_api import async_playwright

# 全局变量存储页面对象和注入状态
page_instance = None
js_injected = False

async def main():
    global page_instance
    async with async_playwright() as p:
        # 1. 启动浏览器
        browser = await p.chromium.launch(headless=False)
        page_instance = await browser.new_page()
        
        # 设置默认超时时间为0（无超时）
        page_instance.set_default_timeout(0)
        page_instance.set_default_navigation_timeout(0)
        
        # 2. 启用网络拦截
        await page_instance.route("**/*", handle_route)
        
        try:
            # 3. 开始导航（无超时）
            await page_instance.goto("https://shopeefood.vn/", timeout=0)
            
            # 等待页面加载完成（无超时）
            await page_instance.wait_for_load_state("networkidle", timeout=0)
            
            # 无限期保持浏览器打开
            while True:
                await asyncio.sleep(60)
                print("浏览器保持运行中...")
                
        except Exception as e:
            print(f"出现错误但继续运行: {e}")
            # 即使出错也保持运行
            while True:
                await asyncio.sleep(60)
                print("浏览器保持运行中...")

async def execute_js_injection():
    """执行JS注入的核心逻辑"""
    global js_injected, page_instance
    
    # 确保只执行一次
    if js_injected:
        return
        
    js_injected = True
    print("开始执行JS注入...")
    
    # 等待3秒确保页面完全准备好
    await asyncio.sleep(3)
    
    # 创建data目录（如果不存在）
    if not os.path.exists('data'):
        os.makedirs('data')
    
    # 定义ID数组
    ids = [102229, 22194, 22370, 316876, 316882]
    
    # 基础URL模板
    base_url = "https://gappapi.deliverynow.vn/api/delivery/get_detail?id_type=2&request_id="
    
    # 固定的headers
    fixed_headers = {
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
        "x-foody-client-version": "3.0.0"
    }
    
    # 对每个ID发送请求
    for i, request_id in enumerate(ids):
        url = base_url + str(request_id)
        
        try:
            # 使用window.screen.bbb方法生成安全参数
            security_params = await page_instance.evaluate("""([url, undefined]) => {
                return window.screen.bbb(url, undefined);
            }""", [url, None])
            print(security_params)
            
            # 合并headers
            headers = {**fixed_headers, **security_params}
            
            print(f"Sending request for ID: {request_id}")
            
            # 使用page.request.get来绕过CORS限制
            response = await page_instance.request.get(url, headers=headers)
            response_data = await response.json()
            
            print(f"Response for ID {request_id}: {response.status} {response.status_text}")
            print(f"Response data for ID {request_id}: {response_data}")
            
            # 保存响应数据到本地JSON文件
            filename = f"data/response_{request_id}.json"
            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(response_data, f, ensure_ascii=False, indent=2)
            print(f"Response data for ID {request_id} saved to {filename}")
            
            # 发送到后端（模拟）
            await send_data_to_backend(request_id, response_data)
            
            # 等待几秒再发送下一个请求
            # if i < len(ids) - 1:
            #     print("Waiting 3 seconds before next request...")
            #     await asyncio.sleep(3)
                
        except Exception as e:
            print(f"Error sending request for ID {request_id}: {e}")

async def send_data_to_backend(request_id, response_data):
    """
    模拟发送数据到后端的函数
    """
    print(f"Sending data for request ID {request_id} to backend")
    # 这里应该实现实际的后端数据发送逻辑

async def handle_route(route):
    global js_injected
    request = route.request
    url = request.url
    
    print(f"拦截到请求: {url}")
    
    # 检查是否是我们要拦截的特定请求
    if url == "https://ubt.tracking.shopee.vn/v4/event_batch":
        print("拦截到目标请求，3秒后执行JS注入")
        # 先继续网络请求
        await route.continue_()
        # 创建后台任务3秒后执行JS注入
        asyncio.create_task(schedule_js_injection())
        return
    
    # 检查是否是我们要拦截的特定JS文件
    if url == "https://shopeefood.vn/app/assets/js/vendor-44af7fe3567cabf1519c.js":
        # 定义本地文件映射规则
        filename = os.path.basename(url)  # 获取 'vendor-44af7fe3567cabf1519c.js'
        local_file_path = f'./{filename}'  # 映射到本地文件
        
        # 检查本地文件是否存在
        if os.path.exists(local_file_path):
            print(f"  -> 找到本地替换文件: {local_file_path}")
            try:
                # 读取本地文件内容
                with open(local_file_path, 'r', encoding='utf-8') as f:
                    file_content = f.read()
                
                # 拦截响应并返回本地内容
                await route.fulfill(
                    status=200,
                    content_type='application/javascript',
                    body=file_content
                )
                print(f"  -> 已成功替换为本地文件")
                return  # 成功替换，函数返回
            except Exception as e:
                print(f"  -> 读取本地文件失败: {e}")
    
    # 如果不是我们要拦截的请求，或者本地文件不存在，则继续原始请求
    print(f"  -> 继续网络请求")
    await route.continue_()

async def schedule_js_injection():
    """安排JS注入任务，延时3秒执行"""
    await asyncio.sleep(3)
    await execute_js_injection()

if __name__ == '__main__':
    # 使用现代的asyncio语法
    asyncio.run(main())