# -*- coding: utf-8 -*-
"""
AI 模型服务模块

统一管理所有 AI 模型调用：
- 文本生成模型 (call_text_model)
- 图片生成模型 (call_image_model)
- 搜索 API (call_search_api)

使用方式：
    from app.services.ai_models import call_text_model, call_image_model, call_search_api
"""
import json
import requests
import base64
import re
from io import BytesIO
from PIL import Image


########################################
# 文本生成模型
########################################

def call_text_model(prompt, api_model):
    """
    调用文本生成模型

    参数:
        prompt: 提示词
        api_model: API模型配置 dict，包含 api_url, api_key, model_id, provider
    返回:
        模型生成的文本内容
    """
    api_url = api_model.get('api_url', '')
    api_key = api_model.get('api_key', '')
    model_id = api_model.get('model_id', '')
    provider = api_model.get('provider', 'openai')

    print(f"正在调用文本模型 → 提供商: {provider} | 模型: {model_id}")

    headers = {"Content-Type": "application/json"}

    if provider in ['openai', 'qwen', 'deepseek', 'zhipu']:
        headers["Authorization"] = f"Bearer {api_key}"
    elif provider == 'anthropic':
        headers["x-api-key"] = api_key
        headers["anthropic-version"] = "2023-06-01"

    try:
        if provider == 'anthropic':
            # Anthropic API 格式
            payload = {
                "model": model_id,
                "max_tokens": 4096,
                "messages": [
                    {"role": "user", "content": prompt}
                ]
            }
            res = requests.post(
                f"{api_url}/v1/messages",
                headers=headers,
                json=payload,
                timeout=120
            ).json()

            if "content" in res:
                return res["content"][0]["text"]
            else:
                raise Exception(f"API 返回错误: {res}")

        else:
            # OpenAI 兼容格式 - 修复 URL 重复 /v1 的问题
            base_url = api_url.rstrip('/')
            if base_url.endswith('/v1'):
                base_url = base_url[:-3]
            chat_url = f"{base_url}/v1/chat/completions"
            
            payload = {
                "model": model_id,
                "messages": [
                    {"role": "user", "content": prompt}
                ]
            }
            res = requests.post(
                chat_url,
                headers=headers,
                json=payload,
                timeout=120
            )
            
            if res.status_code != 200:
                print(f"[DEBUG] API 错误: 状态码 {res.status_code}")
                print(f"  请求 URL: {chat_url}")
                print(f"  响应: {res.text[:300]}")
                raise Exception(f"API 请求失败，状态码: {res.status_code}")
            
            try:
                response_data = res.json()
            except:
                print(f"[DEBUG] API 返回非 JSON 格式: {res.text[:300]}")
                raise Exception(f"API 返回格式错误")
            
            if "choices" not in response_data or not response_data["choices"]:
                print(f"[DEBUG] API 响应缺少 choices: {str(response_data)[:200]}")
                raise Exception(f"API 返回格式错误")

            return response_data["choices"][0]["message"]["content"]

    except requests.exceptions.ConnectionError:
        raise Exception(f"无法连接到 API 服务: {api_url}")
    except requests.exceptions.Timeout:
        raise Exception("API 请求超时")
    except Exception as e:
        raise Exception(f"文本生成失败: {str(e)}")


def call_local_ollama(prompt, config):
    """
    调用本地 Ollama 模型

    参数:
        prompt: 提示词
        config: 配置字典，包含 OLLAMA_URL 和 MODEL_NAME
    返回:
        模型生成的文本内容
    """
    ollama_url = config.get('OLLAMA_URL', "http://localhost:11434/v1/chat/completions")
    model_name = config.get('MODEL_NAME', "qwen2.5:7b-instruct")

    payload = {
        "model": model_name,
        "messages": [
            {"role": "user", "content": prompt}
        ]
    }

    try:
        print(f"正在调用本地 OLLAMA → URL: {ollama_url} | 模型: {model_name}")
        res = requests.post(ollama_url, json=payload, timeout=120).json()

        if "choices" not in res or not res["choices"]:
            raise Exception(f"OLLAMA 返回格式错误: {res}")

        return res["choices"][0]["message"]["content"]

    except requests.exceptions.ConnectionError:
        raise Exception(f"无法连接到 OLLAMA 服务: {ollama_url}")
    except requests.exceptions.Timeout:
        raise Exception("OLLAMA 请求超时")
    except Exception as e:
        raise Exception(f"本地模型调用失败: {str(e)}")


########################################
# 图片生成模型
########################################

def call_image_model(prompt, api_model, size=(1024, 1024)):
    """
    调用图片生成模型

    参数:
        prompt: 图片描述提示词
        api_model: API模型配置 dict
        size: 图片尺寸，默认 (1024, 1024)
    返回:
        PIL.Image 对象，失败返回 None
    """
    api_url = api_model.get('api_url', '')
    api_key = api_model.get('api_key', '')
    model_id = api_model.get('model_id', '')
    provider = api_model.get('provider', 'openai')

    print(f"正在调用图片生成模型 → 提供商: {provider} | 模型: {model_id}")

    headers = {"Content-Type": "application/json"}

    if provider in ['openai', 'qwen', 'deepseek', 'zhipu']:
        headers["Authorization"] = f"Bearer {api_key}"
    elif provider == 'anthropic':
        headers["x-api-key"] = api_key
        headers["anthropic-version"] = "2023-06-01"

    try:
        if provider == 'openai':
            # OpenAI DALL-E 格式
            payload = {
                "model": model_id or "dall-e-3",
                "prompt": prompt,
                "n": 1,
                "size": f"{size[0]}x{size[1]}",
                "response_format": "b64_json"
            }
            res = requests.post(
                f"{api_url}/v1/images/generations",
                headers=headers,
                json=payload,
                timeout=120
            ).json()

            if "data" in res and res["data"]:
                img_data = res["data"][0].get("b64_json", "")
                if img_data:
                    # 去除可能的 data URL 前缀
                    if img_data.startswith("data:image"):
                        img_data = re.sub(r'^data:image/\w+;base64,', '', img_data)
                    img_bytes = base64.b64decode(img_data)
                    return Image.open(BytesIO(img_bytes))

        elif provider == 'qwen':
            # 阿里云通义万相 - 多模态生成接口（qwen-image-2.0 专用）
            image_api_url = "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"
            headers["Authorization"] = f"Bearer {api_key}"
            
            payload = {
                "model": model_id,
                "input": {
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"text": prompt}
                            ]
                        }
                    ]
                },
                "parameters": {
                    "size": f"{size[0]}*{size[1]}",
                    "n": 1
                }
            }
            
            res = requests.post(image_api_url, headers=headers, json=payload, timeout=120)
            
            if res.status_code != 200:
                print(f"[DEBUG] 图片生成错误: {res.status_code} - {res.text[:300]}")
                raise Exception(f"API 返回错误: {res.text}")
            
            response_data = res.json()
            print(f"[DEBUG] Qwen 图片生成响应结构: {json.dumps(response_data, ensure_ascii=False)[:500]}")
            
            # 辅助函数：处理图片数据（可能是 base64 或 URL）
            def process_image_data(image_data):
                if not image_data:
                    return None
                # 如果是 URL
                if isinstance(image_data, str) and (image_data.startswith("http://") or image_data.startswith("https://")):
                    print(f"[DEBUG] 从 URL 下载图片: {image_data[:100]}...")
                    img_resp = requests.get(image_data, timeout=30)
                    img_resp.raise_for_status()
                    return Image.open(BytesIO(img_resp.content))
                # 如果是 data URL 或纯 base64
                if isinstance(image_data, str):
                    # 去除 data:image/...;base64, 前缀
                    if image_data.startswith("data:image"):
                        image_data = re.sub(r'^data:image/\w+;base64,', '', image_data)
                    # 尝试解码 base64
                    try:
                        img_bytes = base64.b64decode(image_data)
                        return Image.open(BytesIO(img_bytes))
                    except:
                        pass
                return None
            
            # 解析新版响应格式：output.choices[0].message.content[].image
            if "output" in response_data and "choices" in response_data["output"]:
                choices = response_data["output"]["choices"]
                if choices and "message" in choices[0]:
                    content = choices[0]["message"]["content"]
                    if isinstance(content, list):
                        for item in content:
                            if "image" in item:
                                img = process_image_data(item["image"])
                                if img:
                                    return img
                    elif isinstance(content, dict) and "image" in content:
                        img = process_image_data(content["image"])
                        if img:
                            return img
            
            # 兼容旧版格式：output.image
            if "output" in response_data and "image" in response_data["output"]:
                img = process_image_data(response_data["output"]["image"])
                if img:
                    return img
            
            raise Exception(f"未找到图片数据，响应内容: {response_data}")

        elif provider == 'zhipu':
            # 智谱 CogView 格式
            payload = {
                "model": model_id,
                "prompt": prompt
            }
            res = requests.post(
                f"{api_url}/images/generations",
                headers=headers,
                json=payload,
                timeout=120
            ).json()

            if "data" in res and res["data"]:
                img_data = res["data"][0].get("b64_json", "")
                if img_data:
                    if img_data.startswith("data:image"):
                        img_data = re.sub(r'^data:image/\w+;base64,', '', img_data)
                    img_bytes = base64.b64decode(img_data)
                    return Image.open(BytesIO(img_bytes))

        elif provider == 'deepseek':
            # DeepSeek 格式 (如果有的话)
            payload = {
                "model": model_id,
                "prompt": prompt,
                "image_size": f"{size[0]}x{size[1]}"
            }
            res = requests.post(
                f"{api_url}/images/generations",
                headers=headers,
                json=payload,
                timeout=120
            ).json()

            if "data" in res and res["data"]:
                img_data = res["data"][0].get("b64_json", "")
                if img_data:
                    if img_data.startswith("data:image"):
                        img_data = re.sub(r'^data:image/\w+;base64,', '', img_data)
                    img_bytes = base64.b64decode(img_data)
                    return Image.open(BytesIO(img_bytes))

        # 尝试 URL 格式（通用后备）
        if "data" in res:
            img_url = res["data"][0].get("url", "")
            if img_url:
                img_response = requests.get(img_url, timeout=30)
                return Image.open(BytesIO(img_response.content))

        raise Exception(f"图片生成失败: {res}")

    except Exception as e:
        print(f"[ERROR] 图片生成失败: {e}")
        return None


def generate_cover_with_ai(topic, user_id, temp_dir, size=(900, 500)):
    """
    使用用户配置的图片生成模型生成封面图

    参数:
        topic: 文章主题
        user_id: 用户ID
        temp_dir: 临时目录路径
        size: 图片尺寸 (width, height)
    返回:
        封面图片路径，失败返回 None
    """
    from app.models import AIModel

    # 获取用户默认的图片生成模型
    api_model_config = AIModel.get_default(user_id, model_type='generation')

    if not api_model_config:
        print("[WARNING] 未配置图片生成模型，使用本地封面生成器")
        return None

    # 解密 API key
    decrypted_key = api_model_config.decrypt_key()

    api_model = {
        'api_url': api_model_config.api_url,
        'api_key': decrypted_key,
        'model_id': api_model_config.model_id,
        'provider': api_model_config.provider
    }

    # 构建提示词
    prompt = (
        f"Create a professional WeChat article cover image about: {topic}. "
        f"Style: modern, clean, minimalist with subtle gradients and professional typography feel. "
        f"High quality, {size[0]}x{size[1]}."
    )

    print(f"[INFO] 使用图片生成模型: {api_model_config.name}")

    try:
        image = call_image_model(prompt, api_model, size=size)

        if image:
            # 保存
            cover_path = f"{temp_dir}/cover.png"
            image.save(cover_path, "PNG")
            print(f"[OK] AI生成的封面已保存：{cover_path}")
            return cover_path
        else:
            print("⚠️ 图片生成模型返回空，使用本地封面生成器")
            return None

    except Exception as e:
        print(f"❌ 图片生成失败: {e}，使用本地封面生成器")
        return None


########################################
# 搜索 API
########################################

def call_search_api(query, api_model, max_results=10):
    """
    调用搜索API获取搜索结果

    参数:
        query: 搜索查询词
        api_model: API模型配置 dict
        max_results: 最大返回结果数
    返回:
        搜索结果列表，每项包含 title, url, snippet
    """
    api_url = api_model.get('api_url', '')
    api_key = api_model.get('api_key', '')
    model_id = api_model.get('model_id', '')
    provider = api_model.get('provider', 'openai')

    print(f"正在调用搜索API → 提供商: {provider} | 模型: {model_id}")

    headers = {"Content-Type": "application/json"}

    if provider in ['openai', 'qwen', 'deepseek', 'zhipu']:
        headers["Authorization"] = f"Bearer {api_key}"

    results = []

    try:
        if provider == 'openai':
            # OpenAI Search API
            payload = {
                "query": query,
                "max_results": max_results,
                "model": model_id or "gpt-4o-search-preview"
            }
            res = requests.post(
                f"{api_url}/v1/search",
                headers=headers,
                json=payload,
                timeout=60
            ).json()

            if "results" in res:
                for item in res["results"]:
                    results.append({
                        "title": item.get("title", ""),
                        "url": item.get("url", ""),
                        "snippet": item.get("snippet", "")
                    })

        elif provider == 'qwen':
            # 阿里云百炼搜索
            payload = {
                "model": model_id,
                "input": {"query": query}
            }
            res = requests.post(
                f"{api_url}/services/dashscope/text-generation/text-generation",
                headers=headers,
                json=payload,
                timeout=60
            ).json()

            if "output" in res and "text" in res["output"]:
                text = res["output"]["text"]
                try:
                    parsed = json.loads(text)
                    if isinstance(parsed, list):
                        results = parsed[:max_results]
                except:
                    pass

        else:
            print(f"[WARNING] 提供商 {provider} 暂不支持搜索API")

        return results[:max_results]

    except Exception as e:
        print(f"[ERROR] 搜索API调用失败: {e}")
        return []


def search_with_api_model(query, api_model, max_results=10):
    """
    使用提供的API配置进行搜索

    参数:
        query: 搜索查询词
        api_model: API配置字典 {'api_url', 'api_key', 'model_id', 'provider'}
        max_results: 最大结果数
    返回:
        搜索结果列表
    """
    return call_search_api(query, api_model, max_results)


def search_with_user_config(query, user_id, max_results=10):
    """
    使用用户配置的搜索API进行搜索

    参数:
        query: 搜索查询词
        user_id: 用户ID
        max_results: 最大结果数
    返回:
        搜索结果列表
    """
    from app.models import AIModel

    # 获取用户默认的搜索API
    api_model_config = AIModel.get_default(user_id, model_type='search')

    if not api_model_config:
        print("[WARNING] 未配置搜索API，使用 DuckDuckGo")
        return search_with_ddg(query, max_results)

    # 解密 API key
    decrypted_key = api_model_config.decrypt_key()

    api_model = {
        'api_url': api_model_config.api_url,
        'api_key': decrypted_key,
        'model_id': api_model_config.model_id,
        'provider': api_model_config.provider
    }

    return call_search_api(query, api_model, max_results)


def search_with_ddg(query, max_results=10):
    """
    使用 DuckDuckGo 搜索（免费备选）

    参数:
        query: 搜索查询词
        max_results: 最大结果数
    返回:
        搜索结果列表
    """
    try:
        from ddgs import DDGS
        results = []
        with DDGS() as ddgs:
            for r in ddgs.text(query, max_results=max_results):
                results.append({
                    "title": r.get("title", ""),
                    "url": r.get("href", ""),
                    "snippet": r.get("body", "")
                })
        return results
    except ImportError:
        print("❌ ddgs 库未安装，请运行: pip install ddgs")
        return []
    except Exception as e:
        print(f"[ERROR] DuckDuckGo 搜索失败: {e}")
        return []


########################################
# 获取用户模型配置
########################################

def get_text_model_config(user_id):
    """
    获取用户的文本模型配置

    参数:
        user_id: 用户ID
    返回:
        API模型配置 dict，如果没有配置返回 None
    """
    from app.models import AIModel

    api_model_config = AIModel.get_default(user_id, model_type='text')

    if not api_model_config:
        return None

    return {
        'api_url': api_model_config.api_url,
        'api_key': api_model_config.decrypt_key(),
        'model_id': api_model_config.model_id,
        'provider': api_model_config.provider
    }