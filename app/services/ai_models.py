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
    
    except Exception as e:
        print(f"[ERROR] 图片生成失败: {e}")
        return None


def generate_images_with_ai_prompts(image_decisions, user_id, temp_dir, size=(1024, 1024)):
    """
    根据AI决策生成的提示词进行图片生成
    
    参数:
        image_decisions: AI决策中的图片决策列表
        user_id: 用户ID
        temp_dir: 临时文件目录
        size: 图片尺寸
    返回:
        图片路径列表，按插入位置排序
    """
    # 智能选择图片模型
    image_model = get_model_for_user(user_id, 'generation')
    
    image_paths = []
    
    for index, img_decision in enumerate(image_decisions):
        prompt = img_decision.get('prompt', '')
        position = img_decision.get('position', index)
        img_type = img_decision.get('type', f'图片{index+1}')
        
        if not prompt:
            print(f"[WARNING] 第{index+1}张图片缺少提示词，跳过生成")
            continue
        
        try:
            image_url = None
            
            if image_model:
                # 使用配置的图片API模型
                print(f"[INFO] 使用图片API模型生成 {img_type}")
                image = call_image_model(prompt, image_model, size=size)
                if image:
                    image_path = f"{temp_dir}/ai_generated_{index+1}.png"
                    image.save(image_path, "PNG")
                    image_url = image_path
            else:
                # 使用备用图片生成方式
                print(f"[INFO] 使用本地方式生成 {img_type}")
                # 这里可以调用现有的generate_cover_with_ai等函数
                # 或者实现简单的本地图片生成/搜索
                from app.services import search
                keyword = f"{img_type} {prompt[:30]}..."
                image_url = search.baidu_search_image(keyword, temp_dir)
            
            if image_url:
                image_paths.append({
                    'url': image_url,
                    'type': img_type,
                    'position': position
                })
                print(f"[OK] {img_type} 生成成功: {image_url}")
            else:
                print(f"[WARNING] {img_type} 生成失败，将使用默认图片")
                
        except Exception as e:
            print(f"[ERROR] 生成 {img_type} 时出错: {e}")
            # API失败时尝试本地方式
            if image_model:
                print(f"[INFO] 图片API失败，尝试本地生成 {img_type}")
                try:
                    from app.services import search
                    keyword = f"{img_type} {prompt[:30]}..."
                    image_url = search.baidu_search_image(keyword, temp_dir)
                    if image_url:
                        image_paths.append({
                            'url': image_url,
                            'type': img_type,
                            'position': position
                        })
                except Exception as local_error:
                    print(f"[ERROR] 本地生成也失败: {local_error}")
    
    # 按位置排序
    image_paths.sort(key=lambda x: x['position'])
    return image_paths


def generate_simple_image_locally(prompt, temp_dir, size=(1024, 1024)):
    """
    简易本地图片生成（基础实现，可扩展）
    
    参数:
        prompt: 图片生成提示词
        temp_dir: 临时目录
        size: 图片尺寸
    返回:
        图片路径或None
    """
    try:
        # 这里可以实现简单的本地图片生成逻辑
        # 例如：使用模板图片、调用其他本地API等
        print(f"[INFO] 简易本地图片生成: {prompt[:50]}...")
        
        # 暂时返回None，表示需要外部的图片生成方式
        return None
        
    except Exception as e:
        print(f"[ERROR] 本地图片生成失败: {e}")
        return None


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


########################################
# 智能模型选择与决策引擎
########################################

def get_model_for_user(user_id, model_type='text'):
    """
    智能选择用户配置的模型
    
    参数:
        user_id: 用户ID
        model_type: 模型类型 ('text', 'generation', 'search')
    返回:
        API模型配置 dict，无配置时返回 None（表示使用本地）
    """
    from app.models import AIModel
    
    api_model_config = AIModel.get_default(user_id, model_type=model_type)
    
    if not api_model_config:
        print(f"[INFO] 用户 {user_id} 未配置 {model_type} 模型，将使用本地方式")
        return None
    
    print(f"[INFO] 使用配置的 {model_type} 模型: {api_model_config.name}")
    
    return {
        'api_url': api_model_config.api_url,
        'api_key': api_model_config.decrypt_key(),
        'model_id': api_model_config.model_id,
        'provider': api_model_config.provider
    }


def call_decision_model(topic, user_id, config, decision_model=None):
    """
    使用用户配置的模型或本地模型进行AI决策
    
    参数:
        topic: 文章主题
        user_id: 用户ID  
        config: 应用配置
        decision_model: 指定的决策模型配置（可选）
    返回:
        AI决策结果 (JSON格式字符串)
    """
    # 智能选择模型：优先使用传入的决策模型，否则智能选择
    if decision_model:
        text_model = decision_model
    else:
        text_model = get_model_for_user(user_id, 'text')
    
    # AI统一决策提示词
    decision_prompt = f"""
请为微信公众号文章创作提供完整的AI决策。

文章主题：{topic}

请分析主题并生成如下JSON格式的决策结果：

{{
  "template_decision": {{
    "type": "最合适的模板类型", 
    "structure": ["各章节标题"],
    "reasoning": "选择理由"
  }},
  "text_prompt": "详细的正文写作提示词，包含专业性和可读性要求",
  "image_decisions": [
    {{
      "type": "封面图",
      "prompt": "详细的图片生成提示词，包含风格、配色、元素等具体要求",
      "style": "图片风格描述",
      "position": 0
    }},
    {{
      "type": "内容图1",
      "prompt": "详细的图片生成提示词",
      "style": "图片风格描述", 
      "position": 文章中间位置（数字）
    }}
  ]
}}

要求：
1. 根据主题选择最合适的文章结构模板
2. 生成专业的写作提示词，体现深度思考
3. 为每张图片提供详细、具体的生成提示词
4. 确保JSON格式正确，可直接解析
"""
    
    try:
        if text_model:
            # 使用配置的API模型
            result = call_text_model(decision_prompt, text_model)
        else:
            # 使用本地Ollama模型
            result = call_local_ollama(decision_prompt, config)
        
        print(f"[INFO] AI决策完成，结果长度：{len(result)} 字符")
        return result
        
    except Exception as e:
        print(f"[ERROR] AI决策调用失败: {e}")
        # API失败时自动回退到本地
        if text_model and config:
            print("[INFO] API失败，自动回退到本地Ollama模型")
            return call_local_ollama(decision_prompt, config)
        raise Exception(f"AI决策调用失败，且无本地后备: {e}")


def parse_decision_result(decision_text):
    """
    解析AI决策结果的JSON格式
    
    参数:
        decision_text: AI返回的决策文本
    返回:
        解析后的字典对象
    """
    import json
    
    try:
        # 尝试直接解析JSON
        return json.loads(decision_text)
    except json.JSONDecodeError:
        # 如果直接解析失败，尝试提取JSON部分
        import re
        json_match = re.search(r'\{[\s\S]*\}', decision_text)
        if json_match:
            try:
                extracted_json = json_match.group(0)
                return json.loads(extracted_json)
            except:
                pass
        
        # 如果还是失败，创建默认决策
        print("[WARNING] 无法解析AI决策JSON，使用默认决策")
        return {
            "template_decision": {
                "type": "深度解读",
                "structure": ["背景介绍", "核心问题", "解决方案", "总结展望"]
            },
            "text_prompt": f"请以专业视角详细分析主题：{decision_text[:100]}...",
            "image_decisions": [
                {
                    "type": "封面图",
                    "prompt": f"专业的微信公众号封面图，主题：{decision_text[:50]}...",
                    "style": "现代简洁风格",
                    "position": 0
                }
            ]
        }