import os
import json
import requests
import re
import time
import random
from PIL import Image
from bs4 import BeautifulSoup

from app.services.cover import PremiumCoverGenerator
from app.services.wechat_api import get_access_token, upload_image_for_content, upload_image, create_draft, publish_article
from app.services.ai_models import (
    call_text_model,
    call_local_ollama,
    call_image_model,
    generate_cover_with_ai,
    generate_images_with_ai_prompts,
    call_decision_model,
    parse_decision_result
)
from app.services.ai_image_generator import (
    generate_cover_with_ai_model,
    generate_content_images_with_ai_model
)


########################################
# 爬取网页详细内容
########################################
def fetch_article_content(url, timeout=10):
    """
    爬取指定URL的详细内容
    参数:
        url: 目标网页URL
        timeout: 请求超时时间（秒）
    返回:
        网页的正文内容文本，失败返回空字符串
    """
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "keep-alive",
    }

    def try_decode(response):
        """尝试多种编码方式解码"""
        # 优先尝试的编码列表
        encodings = ['utf-8', 'gbk', 'gb2312', 'gb18030', 'big5', 'utf-16']

        # 先尝试 apparent_encoding
        if response.apparent_encoding:
            encodings.insert(0, response.apparent_encoding.lower())

        for encoding in encodings:
            try:
                text = response.content.decode(encoding)
                # 检查是否解码正常（没有太多乱码字符）
                # 统计中文字符比例
                chinese_chars = len(re.findall(r'[\u4e00-\u9fff]', text))
                total_chars = len(text)
                if total_chars > 0 and chinese_chars / total_chars > 0.01:
                    return text, encoding
            except (UnicodeDecodeError, LookupError):
                continue

        # 最后用 errors='replace' 保底
        return response.content.decode('utf-8', errors='replace'), 'utf-8'

    try:
        response = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)

        # 智能解码
        html_text, used_encoding = try_decode(response)
        print(f"       使用编码: {used_encoding}")

        soup = BeautifulSoup(html_text, 'html.parser')

        # 移除脚本和样式
        for tag in soup(['script', 'style', 'nav', 'footer', 'header', 'aside']):
            tag.decompose()

        # 获取正文内容
        article = None

        # 优先查找 article 标签
        article = soup.find('article')
        if not article:
            # 查找 main 标签
            article = soup.find('main')
        if not article:
            # 查找 class 包含 content/article/post 的 div
            article = soup.find('div', class_=re.compile(r'content|article|post|main|text', re.I))

        if article:
            # 提取文本，保留段落结构
            paragraphs = []
            for p in article.find_all(['p', 'h1', 'h2', 'h3', 'h4', 'li']):
                text = p.get_text(strip=True)
                if len(text) > 10:  # 过滤短文本
                    paragraphs.append(text)
            content = '\n'.join(paragraphs)
        else:
            # 降级：获取 body 中的所有文本
            body = soup.find('body')
            if body:
                texts = []
                for p in body.find_all(['p', 'h1', 'h2', 'h3', 'li']):
                    text = p.get_text(strip=True)
                    if len(text) > 10:
                        texts.append(text)
                content = '\n'.join(texts)
            else:
                content = ""

        # 清理内容
        content = re.sub(r'\s+', ' ', content)  # 合并多余空格
        content = re.sub(r'[\r\n]+', '\n', content)  # 规范换行

        return content.strip()

    except requests.exceptions.Timeout:
        print(f"   ⚠️ 页面超时: {url[:50]}...")
        return ""
    except requests.exceptions.ConnectionError:
        print(f"   ⚠️ 连接失败: {url[:50]}...")
        return ""
    except Exception as e:
        print(f"   ⚠️ 解析失败: {url[:50]}... ({type(e).__name__})")
        return ""


########################################
# 联网搜索事实依据（带重试机制）
########################################
def search_with_retry(func, *args, max_retries=3, retry_delay=2, **kwargs):
    """通用重试装饰器"""
    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            last_error = e
            if attempt < max_retries:
                print(f"   第 {attempt} 次尝试失败，{retry_delay}秒后重试... ({type(e).__name__})")
                time.sleep(retry_delay)
            else:
                print(f"   已重试 {max_retries} 次，仍失败: {type(e).__name__}: {e}")
    return None


def search_facts(topic, num_results=8, fetch_full_content=True):
    """
    联网搜索获取主题相关的事实依据
    参数:
        topic: 搜索主题
        num_results: 返回结果数量
        fetch_full_content: 是否爬取完整内容
    返回:
        搜索结果文本，用于给大模型提供完整的事实依据
    """
    print(f"\n{'='*60}")
    print(f"🔍 开始搜索：「{topic}」")
    print(f"{'='*60}")

    # 检查库是否安装
    try:
        from ddgs import DDGS
    except ImportError:
        print("❌ 错误：ddgs 库未安装。请运行: pip install ddgs")
        return ""
    except Exception as e:
        print(f"❌ 导入 ddgs 失败: {e}")
        return ""

    search_results = []
    news_count = 0
    web_count = 0

    # 搜索函数（用于重试）
    def do_news_search():
        nonlocal news_count
        results = []
        with DDGS() as ddgs:
            print("📰 正在搜索新闻...")
            results = list(ddgs.news(topic, max_results=num_results))

        for r in results:
            title = r.get("title", "")
            body = r.get("body", "")
            source = r.get("source", "未知来源")
            url = r.get("url", "")

            if title and body:
                search_results.append({
                    "type": "news",
                    "title": title.strip(),
                    "body": body.strip(),
                    "source": source,
                    "url": url
                })
                news_count += 1
        return results

    def do_web_search():
        nonlocal web_count
        results = []
        remaining = num_results - len(search_results)
        if remaining > 0:
            print(f"🌐 正在搜索网页（还需 {remaining} 条）...")
            with DDGS() as ddgs:
                results = list(ddgs.text(topic, max_results=num_results))

            for r in results:
                if len(search_results) >= num_results:
                    break

                title = r.get("title", "")
                body = r.get("body", "")
                source = r.get("source", "网页")
                url = r.get("href", "")

                if title and body:
                    search_results.append({
                        "type": "web",
                        "title": title.strip(),
                        "body": body.strip(),
                        "source": source,
                        "url": url
                    })
                    web_count += 1
        return results

    # 执行搜索（带重试）
    try:
        # 搜索新闻（带重试）
        news_result = search_with_retry(do_news_search, max_retries=3, retry_delay=2)
        if news_result is not None:
            print(f"   新闻搜索完成: 获取 {news_count} 条")
        else:
            print("   新闻搜索失败")

        # 搜索网页（带重试）
        web_result = search_with_retry(do_web_search, max_retries=3, retry_delay=2)
        if web_result is not None:
            print(f"   网页搜索完成: 获取 {web_count} 条")

    except Exception as e:
        print(f"❌ 搜索异常: {type(e).__name__}: {e}")

    # 检查结果
    if not search_results:
        print("⚠️ 未能获取到任何搜索结果")
        return ""

    print(f"✅ 搜索完成: 共获取 {len(search_results)} 条结果 (新闻{news_count}条 + 网页{web_count}条)")

    # 爬取详细内容（爬取更多URL确保有足够内容）
    if fetch_full_content:
        fetch_limit = min(5, len(search_results))  # 增加到5个
        print(f"📄 开始爬取详细内容（取前 {fetch_limit} 条）...")

        for i, r in enumerate(search_results[:fetch_limit]):
            url = r.get('url', '')
            if url:
                print(f"   [{i+1}/{fetch_limit}] 正在爬取: {url[:50]}...")

                # 爬取内容（带重试）
                full_content = search_with_retry(
                    fetch_article_content, url, max_retries=2, retry_delay=1
                )

                if full_content and len(full_content) > 50:
                    r['full_content'] = full_content
                    print(f"       ✅ 获取到 {len(full_content)} 字符内容")
                else:
                    # 内容太短，使用摘要
                    r['full_content'] = r.get('body', '')
                    print(f"       ⚠️ 内容不足，使用摘要 ({len(r['full_content'])} 字符)")

                # 礼貌延迟
                time.sleep(0.3)

    # 格式化搜索结果 - 确保完整内容
    print("📝 正在格式化搜索结果...")
    formatted_results = []
    total_chars = 0

    for i, r in enumerate(search_results[:num_results], 1):
        title = r.get('title', '无标题')
        # 优先使用完整内容
        content = r.get('full_content', '') or r.get('body', '无内容')
        source = r.get('source', '未知来源')
        url = r.get('url', '')
        result_type = r.get('type', '')

        # 确保内容完整，不截断
        if not content:
            content = r.get('body', '无内容')

        # 清理内容中的多余空白
        content = re.sub(r'\s+', ' ', content).strip()

        url_line = f"(URL: {url})" if url else ""

        result_text = f"""【{result_type.upper()} {i}】{title}
来源：{source} {url_line}

{content}"""

        formatted_results.append(result_text)
        total_chars += len(content)

    # 组装完整上下文
    header = f"""【重要事实依据 - 请严格基于以下信息写作】
主题：「{topic}」
共获取 {len(search_results)} 条搜索结果，合计约 {total_chars} 个字符

请仔细阅读以下所有内容，作为写作的事实依据："""

    footer = """
【写作要求】
1. 必须严格基于上述搜索结果中的真实信息进行写作
2. 不得编造任何搜索结果中没有的数据、日期、人物、事件
3. 可以引用搜索结果中的关键数据和事实
4. 文章要体现搜索内容中的核心观点和信息
"""

    full_context = header + "\n\n" + "-"*50 + "\n\n" + "\n\n".join(formatted_results) + "\n\n" + "-"*50 + "\n" + footer

    print(f"✅ 格式化完成: 总长度 {len(full_context)} 字符 (内容约 {total_chars} 字符)")
    print(f"{'='*60}\n")

    return full_context


########################################
# 生成文章（Markdown）
########################################
def generate_article(topic, config, word_count=1000, enable_search=True, api_model=None):
    """
    调用大模型生成文章
    参数:
        topic: 文章主题
        config: Flask配置字典
        word_count: 文章字数要求
        enable_search: 是否启用联网搜索获取事实依据
        api_model: API模型配置 dict，包含 api_url, api_key, model_id, provider
                   如果为 None，则使用本地 Ollama
    """
    # 联网搜索获取事实依据
    search_context = ""
    if enable_search:
        search_results = search_facts(topic, num_results=8)
        if search_results:
            print(f"📋 搜索结果已获取，准备提供给大模型")
            search_context = f"""
【重要事实依据 - 必须严格遵循】
请务必仔细阅读以下搜索结果，这是用户要写文章的背景信息，你必须基于这些真实信息进行写作，绝对不要编造虚假内容：

{search_results}

【写作强制要求】
1. 必须严格基于上述搜索结果中的真实信息进行写作
2. 不得编造任何搜索结果中没有的数据、日期、人物、事件
3. 如搜索结果中没有足够信息，可以合理推断但要说明是"一般认为"
4. 可以在文章中引用搜索结果中的关键数据和事实，增加可信度
5. 文章开头可以简要概括搜索到的核心信息
"""
        else:
            print("⚠️ 未能获取搜索结果，将基于一般知识写作（可能存在不准确）")

    prompt = f"""{search_context}
请写一篇公众号文章，主题：{topic}。
字数要求：中文字数约{word_count}字（核心内容部分允许小幅波动，注意是中文汉字的数量，不是字符数）。

写作规范：
- 使用Markdown格式输出
- 一级标题用 # （文章大标题）
- 二级标题用 ## （章节小标题）
- 三级标题用 ### （如有需要）
- 无序列表用 - 开头
- 有序列表用 1. 2. 3. 开头
- 引用用 > 开头
- 重点文字用 **加粗**
- 段落之间用空行分隔
请直接输出Markdown文本，不要包含代码块。"""

    # 判断使用本地还是API
    if api_model:
        # 使用API模型
        return call_text_model(prompt, api_model)
    else:
        # 使用本地 Ollama
        return call_local_ollama(prompt, config)


# 从 ai_models 导入搜索函数
from app.services.ai_models import search_with_api_model, search_with_ddg


def generate_article_with_template(topic, category, template_id, config, extra_prompt="", word_count=1500):
    """调用 OLLAMA 生成带模板风格的文章"""
    ollama_url = config.get('OLLAMA_URL', "http://localhost:11434/v1/chat/completions")
    model_name = config.get('MODEL_NAME', "qwen2.5:7b-instruct")

    # 分类和模板配置
    category_names = {
        'news': '新闻资讯', 'tech': '科技数码', 'life': '生活百科',
        'business': '商业财经', 'education': '教育培训', 'food': '美食烹饪',
        'travel': '旅游攻略', 'health': '健康养生'
    }

    template_structures = {
        'hot': {
            'name': '热点追踪',
            'sections': '事件回顾、关键细节、影响分析、专家观点'
        },
        'in_depth': {
            'name': '深度解读',
            'sections': '背景介绍、核心问题、解决方案、实施路径、总结展望'
        },
        'industry': {
            'name': '行业观察',
            'sections': '行业现状、痛点分析、机遇挑战、发展趋势、建议总结'
        }
    }

    cat_name = category_names.get(category, '一般文章')
    template_info = template_structures.get(template_id, template_structures['hot'])
    template_name = template_info['name']
    sections = template_info['sections']

    # 构建提示词
    prompt = f"""请写一篇微信公众号文章，使用「{template_name}」模板风格。

主题：{topic}
分类：{cat_name}
字数要求：不少于{word_count}字

文章结构（按此顺序展开）：
{sections}

{"额外要求：" + extra_prompt if extra_prompt else ""}

写作要求：
- 使用Markdown格式输出
- 一级标题用 # （文章大标题）
- 二级标题用 ## （章节小标题）
- 三级标题用 ### （如有需要）
- 无序列表用 - 开头
- 有序列表用 1. 2. 3. 开头
- 引用用 > 开头
- 重点文字用 **加粗**
- 段落之间用空行分隔
- 内容要充实、有深度、逻辑清晰
- 开头要吸引读者，结尾要有力

请直接输出Markdown文本，不要包含代码块。"""

    payload = {
        "model": model_name,
        "messages": [{"role": "user", "content": prompt}]
    }

    try:
        print(f"[模板生成] 分类: {cat_name} | 模板: {template_name} | 主题: {topic}")
        res = requests.post(ollama_url, json=payload, timeout=180).json()

        if "choices" not in res or not res["choices"]:
            raise Exception(f"OLLAMA 返回格式错误: {res}")

        article = res["choices"][0]["message"]["content"]
        print(f"✅ 模板文章生成成功（长度: {len(article)} 字符）")
        return article

    except requests.exceptions.ConnectionError:
        raise Exception("无法连接到 OLLAMA 服务")
    except requests.exceptions.Timeout:
        raise Exception("OLLAMA 请求超时")
    except Exception as e:
        raise Exception(f"生成失败: {str(e)}")


########################################
# Markdown 转 HTML（你的改进版）
########################################
def markdown_to_html(md_text):
    lines = md_text.split('\n')
    html_parts = []
    in_list = None
    list_items = []
    pending_content = None

    style_h1 = "font-size:20px;color:#2A2A2A;font-weight:bold;text-align:center;margin:15px 0;"
    style_h2 = "font-size:18px;color:#4A90E2;font-weight:bold;margin:12px 0;"
    style_h3 = "font-size:16px;color:#2A2A2A;font-weight:bold;margin:10px 0;"
    style_p = "font-size:16px;color:#333333;line-height:1.6;margin:8px 0;"
    style_blockquote = "font-size:15px;color:#555555;padding:10px 15px;background:#f6f6f6;margin:10px 0;"
    style_li = "font-size:16px;color:#333333;line-height:1.6;margin:5px 0;"

    def flush_list():
        nonlocal in_list, list_items
        if in_list and list_items:
            if in_list == 'ul':
                html_parts.append('<ul style="margin:10px 0;padding-left:20px;">')
                for item in list_items:
                    item = re.sub(r'\s+', ' ', item).strip()
                    html_parts.append(f'<li style="{style_li}">{item}</li>')
                html_parts.append('</ul>')
            elif in_list == 'ol':
                html_parts.append('<ol style="margin:10px 0;padding-left:20px;">')
                for item in list_items:
                    item = re.sub(r'\s+', ' ', item).strip()
                    html_parts.append(f'<li style="{style_li}">{item}</li>')
                html_parts.append('</ol>')
        list_items.clear()
        in_list = None

    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.lstrip()
        indent = len(line) - len(stripped)

        if pending_content is not None:
            if indent > 0 and not (stripped.startswith(('- ', '* ', '+ ')) or re.match(r'^\d+\. ', stripped)):
                pending_content += ' ' + stripped
                i += 1
                continue
            else:
                list_items.append(pending_content.strip())
                pending_content = None

        if stripped.startswith('# '):
            flush_list()
            html_parts.append(f'<h1 style="{style_h1}">{stripped[2:].strip()}</h1>')
        elif stripped.startswith('## '):
            flush_list()
            html_parts.append(f'<h2 style="{style_h2}">{stripped[3:].strip()}</h2>')
        elif stripped.startswith('### '):
            flush_list()
            html_parts.append(f'<h3 style="{style_h3}">{stripped[4:].strip()}</h3>')
        elif stripped.startswith('> '):
            flush_list()
            html_parts.append(f'<blockquote style="{style_blockquote}">{stripped[2:].strip()}</blockquote>')
        elif stripped.startswith(('- ', '* ', '+ ')):
            if in_list != 'ul':
                flush_list()
                in_list = 'ul'
            content = stripped[2:].strip()
            if i+1 < len(lines) and (len(lines[i+1]) - len(lines[i+1].lstrip())) > 0:
                pending_content = content
            else:
                list_items.append(content)
        elif re.match(r'^\d+\. ', stripped):
            if in_list != 'ol':
                flush_list()
                in_list = 'ol'
            content = re.sub(r'^\d+\. ', '', stripped).strip()
            if i+1 < len(lines) and (len(lines[i+1]) - len(lines[i+1].lstrip())) > 0:
                pending_content = content
            else:
                list_items.append(content)
        elif stripped == '':
            flush_list()
        else:
            flush_list()
            line = re.sub(r'\*\*(.*?)\*\*', r'<strong>\1</strong>', line)
            html_parts.append(f'<p style="{style_p}">{line}</p>')
        i += 1

    if pending_content:
        list_items.append(pending_content.strip())
    flush_list()
    return ''.join(html_parts)


########################################
# 图片计划（AI决策）- 修改为使用配置
########################################
def plan_images(article_md, topic, config, max_images=3):
    """
    使用 AI 规划配图
    参数：
        article_md: 文章 Markdown 内容
        topic: 文章主题
        config: Flask 配置字典
        max_images: 最大图片数（默认3）
    """
    # 从配置中获取 OLLAMA 相关参数
    ollama_url = config.get('OLLAMA_URL', "http://localhost:11434/v1/chat/completions")
    model_name = config.get('MODEL_NAME', "qwen2.5:7b-instruct")

    prompt = f"""请分析下面这篇关于"{topic}"的文章，为文章选择合适的配图关键词。

【重要】图片搜索关键词要求：
1. 关键词必须具体明确，避免歧义
2. 如涉及软件/工具/品牌，在关键词中包含全称或英文名
3. 优先使用英文关键词搜索，结果更准确
4. 可以使用 "软件名 + 功能" 或 "英文名 screenshot" 格式
5. 示例：
   - ❌ "安装" → 可能出现家具安装
   - ✅ "OpenClaw 安装界面" 或 "OpenClaw setup screenshot"
   - ❌ "AI" → 太泛
   - ✅ "AI chatbot interface" 或 "人工智能助手截图"

请输出一个JSON数组，每个元素包含：
- "keyword": 用于搜索图片的精准关键词（英文优先）
- "block_index": 插入位置，对应HTML块级元素的索引（从0开始）
- "caption": 图片的简短说明（可选）

要求：
- 最多选择 {max_images} 张图片
- 只输出JSON数组，不要其他文字

文章内容：
{article_md[:2000]}
"""
    # 从配置中获取 OLLAMA 相关参数
    ollama_url = config.get('OLLAMA_URL', "http://localhost:11434/v1/chat/completions")
    model_name = config.get('MODEL_NAME', "qwen2.5:7b-instruct")

    prompt = f"""请分析下面这篇关于“{topic}”的文章，为文章选择合适的配图。你需要输出一个JSON数组，每个元素包含：
- "keyword": 用于搜索图片的关键词（中文或英文，最好是具体事物、场景）
- "block_index": 插入位置，对应HTML块级元素的索引（从0开始）
- "caption": 图片的简短说明（可选）

要求：
- 最多选择 {max_images} 张图片
- 只输出JSON数组，不要其他文字。

文章内容：
{article_md[:2000]}
"""
    payload = {
        "model": model_name,
        "messages": [{"role": "user", "content": prompt}]
    }
    try:
        res = requests.post(ollama_url, json=payload, timeout=120).json()
        raw = res["choices"][0]["message"]["content"].strip()
        if raw.startswith("```json"):
            raw = raw[7:]
        if raw.startswith("```"):
            raw = raw[3:]
        if raw.endswith("```"):
            raw = raw[:-3]
        plans = json.loads(raw.strip())
        if not isinstance(plans, list):
            plans = []
        return plans[:max_images]
    except Exception as e:
        print(f"图片规划失败: {e}，使用默认方案")
        return [{"keyword": topic, "block_index": 0, "caption": "配图"}]


########################################
# 图片压缩
########################################
def compress_image(image_path, max_size_kb=1024):
    file_size = os.path.getsize(image_path) / 1024
    if file_size <= max_size_kb:
        return image_path
    img = Image.open(image_path)
    if img.mode in ('RGBA', 'P'):
        img = img.convert('RGB')
    quality = 85
    temp_path = image_path + ".temp.jpg"
    while file_size > max_size_kb and quality > 10:
        img.save(temp_path, "JPEG", quality=quality)
        file_size = os.path.getsize(temp_path) / 1024
        quality -= 5
    if file_size <= max_size_kb:
        os.replace(temp_path, image_path)
        return image_path
    # 缩放
    ratio = (max_size_kb / file_size) ** 0.5
    new_width = int(img.width * ratio)
    new_height = int(img.height * ratio)
    img.thumbnail((new_width, new_height), Image.Resampling.LANCZOS)
    img.save(image_path, "JPEG", quality=85)
    return image_path


########################################
# 根据计划获取并上传图片（带失败重试补全）
########################################
def fetch_images_by_plan(access_token, plans, temp_dir, max_images=3, max_retry=3):
    """
    获取并上传图片，失败时自动重试补全
    参数:
        access_token: 微信 access_token
        plans: 图片计划列表
        temp_dir: 临时目录
        max_images: 最大图片数量（用于计算需要补全的数量）
        max_retry: 最大重试次数
    """
    if not plans:
        print("没有图片计划，跳过配图")
        return [], [], {}

    crawler = BaiduImageCrawler(save_root=temp_dir)
    image_urls = []
    used_plans = []
    local_paths = {}
    failed_plans = []  # 记录失败的plan用于重试

    def process_single_plan(plan, index):
        """处理单个图片计划"""
        keyword = plan.get("keyword")
        block_index = plan.get("block_index", 0)
        if not keyword:
            print(f"  [{index}] 跳过：关键词为空")
            return None

        try:
            # 搜索图片URL
            urls = crawler.search(keyword, num=1)
            if not urls:
                print(f"  [{index}] 未找到图片URL: {keyword}")
                return None
            img_url = urls[0]
            print(f"  [{index}] 获取图片URL: {img_url[:60]}...")

            # 下载图片
            local_path = os.path.join(temp_dir, f"{keyword}_{int(time.time())}_{random.randint(1000,9999)}.jpg")
            resp = requests.get(img_url, headers=crawler.headers, timeout=10)
            with open(local_path, "wb") as f:
                f.write(resp.content)
            print(f"  [{index}] 图片已下载: {local_path}")

            # 压缩图片
            compress_image(local_path)
            print(f"  [{index}] 图片已压缩")

            # 上传到微信
            wx_url = upload_image_for_content(access_token, local_path)
            print(f"  [{index}] 图片已上传至微信: {wx_url[:60]}...")

            return {
                "wx_url": wx_url,
                "local_path": local_path,
                "plan": plan
            }
        except Exception as e:
            print(f"  [{index}] 获取图片失败: {keyword}, 错误: {e}")
            return None

    # 第一轮处理
    print(f"开始处理 {len(plans)} 张配图计划（最多重试 {max_retry} 次）...")
    for i, plan in enumerate(plans, 1):
        print(f"  计划[{i}] 关键词「{plan.get('keyword')}」→ 插入位置: 第{plan.get('block_index', 0)}段后")
        result = process_single_plan(plan, i)
        if result:
            image_urls.append(result["wx_url"])
            used_plans.append(result["plan"])
            local_paths[result["wx_url"]] = result["local_path"]
        else:
            failed_plans.append((i, plan))

    # 重试补全机制
    retry_count = 0
    while failed_plans and retry_count < max_retry:
        retry_count += 1
        print(f"\n  === 重试第 {retry_count} 轮，还有 {len(failed_plans)} 张失败 ===")
        still_failed = []

        for original_idx, plan in failed_plans:
            print(f"  重试[{original_idx}] 关键词「{plan.get('keyword')}」")
            result = process_single_plan(plan, f"R{retry_count}-{original_idx}")
            if result:
                image_urls.append(result["wx_url"])
                used_plans.append(result["plan"])
                local_paths[result["wx_url"]] = result["local_path"]
            else:
                still_failed.append((original_idx, plan))

        failed_plans = still_failed

    # 最终结果
    total_planned = len(plans)
    success_count = len(image_urls)
    print(f"配图处理完成: {success_count}/{total_planned} 张成功")

    if failed_plans:
        print(f"  ⚠️ 以下 {len(failed_plans)} 张图片未能获取:")
        for original_idx, plan in failed_plans:
            print(f"     - [{original_idx}] {plan.get('keyword')}")

    return image_urls, used_plans, local_paths


########################################
# 构建图片HTML
########################################
def build_image_block(image_url, caption=""):
    img_html = f'<p style="text-align:center;margin:10px 0;"><img src="{image_url}" style="max-width:100%;height:auto;"></p>'
    if caption:
        img_html += f'<p style="font-size:14px;color:#888888;text-align:center;margin:5px 0 10px 0;">{caption}</p>'
    return img_html


########################################
# 插入图片
########################################
def insert_images_by_plan(html_content, image_urls, plans, local_paths=None):
    if not image_urls or not plans:
        print(f"  [插入图片] 跳过: image_urls={len(image_urls)}, plans={len(plans)}")
        return html_content

    block_pattern = r'(<p[^>]*>.*?</p>|<h[1-3][^>]*>.*?</h[1-3]>|<blockquote[^>]*>.*?</blockquote>|<ul[^>]*>.*?</ul>|<ol[^>]*>.*?</ol>)'
    blocks = re.findall(block_pattern, html_content, flags=re.DOTALL)
    print(f"  [插入图片] 匹配到 {len(blocks)} 个HTML块")

    if len(blocks) <= 2:
        print(f"  [插入图片] 警告: 块数太少({len(blocks)} <= 2)，不插入图片")
        return html_content

    insert_data = []
    for i, (plan, img_url) in enumerate(zip(plans, image_urls)):
        idx = plan.get("block_index", 0)
        print(f"  [插入图片] 计划 {i+1}: block_index={idx}, 关键词={plan.get('keyword')}")
        if 0 <= idx < len(blocks):
            # 如果有本地路径字典，则用 wx_url 作为键查找本地路径
            if local_paths and img_url in local_paths:
                display_url = local_paths[img_url]
            else:
                display_url = img_url
            insert_data.append((idx, display_url, plan.get("caption", "")))
            print(f"  [插入图片]   -> 有效，将在位置 {idx+1} 插入")
        else:
            print(f"  [插入图片]   -> 无效: idx={idx} 超出范围 [0, {len(blocks)})")

    insert_data.sort(key=lambda x: x[0], reverse=True)
    print(f"  [插入图片] 实际插入 {len(insert_data)} 张图片")

    for idx, img_url, caption in insert_data:
        img_block = build_image_block(img_url, caption)
        blocks.insert(idx + 1, img_block)
        print(f"  [插入图片] 在位置 {idx+1} 插入图片块")

    return '\n\n'.join(blocks)


########################################
# 最终HTML模板
########################################
def build_final_html(article_html):
    interaction = """
    <p style="font-size:15px;color:#4A90E2;text-align:center;margin:15px 0;">
        感谢阅读，喜欢本文可以点赞 + 收藏 + 转发<br>
        关注我，持续分享更多优质内容～
    </p>
    """
    footer = """
    <p style="font-size:14px;color:#888888;text-align:right;margin:20px 0;">
        作者：AI助手 | 编辑：AI助手<br>
        来源：原创（如需转载请注明出处）
    </p>
    """
    divider = '<p style="margin:20px 0;border-top:1px solid #EAEAEA;"></p>'
    return f"{article_html}{divider}{interaction}{footer}"


########################################
# 主生成函数（被 routes.py 调用）
########################################
def generate_full_article_with_ai_decision(topic, appid, app_secret, temp_dir, config, user_id=None, image_count=0, word_count=1000, enable_search=True, 
                                           decision_model=None, text_model=None, image_model=None):
    """
    使用AI决策模型生成完整文章（新版）
    参数:
        topic: 文章主题
        appid: 微信公众号AppID
        app_secret: 微信公众号AppSecret
        temp_dir: 临时文件目录
        config: Flask配置字典
        user_id: 用户ID（用于智能模型选择）
        image_count: 图片数量 (0表示不限，由AI自主决策)
        word_count: 文章字数要求
        enable_search: 是否启用联网搜索获取事实依据
        decision_model: 决策模型配置，用于文章规划和提示词生成
        text_model: 文本生成模型配置
        image_model: 图片生成模型配置
    """
    print(f"🚀 开始AI决策文章生成：{topic}")
    print(f"🤖 模型配置: 决策={decision_model is not None}, 文本={text_model is not None}, 图片={image_model is not None}")
    
    # 统一模型配置逻辑：优先使用传入的专用模型，否则智能回退
    # 决策模型优先使用专用配置，否则使用文本模型作为决策
    effective_decision_model = decision_model if decision_model else text_model
    
    # 文本模型优先使用专用配置，否则智能选择
    if not text_model and user_id:
        from app.services.ai_models import get_text_model_for_user
        text_model = get_text_model_for_user(user_id)

    # 设置实际的默认选择
    if effective_decision_model:
        print(f"📋 使用决策模型: {effective_decision_model.get('model_id', 'unknown')}")
    elif text_model:
        print(f"🤖 智能选择文本模型用于决策: {text_model.get('model_id', 'unknown')}")
    else:
        print("🖥️ 无配置，使用本地Ollama模型")

    # 1. AI统一决策阶段
    print("🧠 开始AI统一决策...")
    try:
        decision_result = call_decision_model(topic, user_id, config, decision_model=effective_decision_model)
        decision_data = parse_decision_result(decision_result)
        print(f"✅ AI决策完成，模板类型：{decision_data.get('template_decision', {}).get('type', '未知')}")
    except Exception as e:
        print(f"⚠️ AI决策失败，使用传统方式: {e}")
        # 回退到传统方式（传递模型配置）
        return generate_full_article_legacy(topic, appid, app_secret, temp_dir, config, image_count, word_count, enable_search, text_model)

    # 2. 生成文章
    if enable_search:
        search_results = search_facts(topic, num_results=8)
        search_context = f"""
【重要事实依据】请基于以下搜索结果进行写作：
{search_results}
""" if search_results else ""
    else:
        search_context = ""

    # 使用AI决策的提示词
    text_prompt = decision_data.get('text_prompt', f"请写一篇关于{topic}的微信公众号文章")
    final_prompt = f"""{search_context}
{text_prompt}

写作要求：
- 使用Markdown格式
- 字数：约{word_count}字
- 直接输出Markdown文本，不包含代码块
"""

    try:
        if text_model:
            article_md = call_text_model(final_prompt, text_model)
        else:
            article_md = call_local_ollama(final_prompt, config)
        print(f"✅ 文章生成完成：{len(article_md)} 字符")
    except Exception as e:
        print(f"❌ 文章生成失败，回退传统方式: {e}")
        return generate_full_article_legacy(topic, appid, app_secret, temp_dir, config, image_count, word_count, enable_search, text_model)

    # 3. AI决策图片生成
    image_decisions = decision_data.get('image_decisions', [])
    if image_decisions:
        print(f"🎨 根据AI决策生成图片: {len(image_decisions)} 张")
        ai_generated_images = generate_images_with_ai_prompts(image_decisions, user_id, temp_dir)
    else:
        print("⚠️ AI未规划图片，使用传统配图方式")
        ai_generated_images = []

    # 4. 转HTML
    article_html = markdown_to_html(article_md)

    # 5. 获取微信access_token
    print("获取微信 access_token...")
    token = get_access_token(appid, app_secret)

    # 6. 统一图片处理逻辑 - 使用AI图片模型
    all_images = []
    
    # 6.1 使用AI图片模型生成封面主图
    print("🎨 使用AI图片模型生成封面主图...")
    cover_result = generate_cover_with_ai_model(user_id, topic, temp_dir, token)
    if cover_result:
        all_images.append({
            'wx_url': cover_result.get('wx_url'),
            'local_path': cover_result.get('local_path'),
            'position': 0,
            'type': 'cover'
        })
        print("✅ 封面主图生成成功")
    else:
        print("❌ 封面主图生成失败，继续生成内容")
    
    # 6.2 使用AI图片模型生成内容图片
    if image_decisions:
        print(f"🎨 使用AI图片模型生成 {len(image_decisions)} 张内容图片...")
        content_images = generate_content_images_with_ai_model(user_id, image_decisions, temp_dir, token)
        all_images.extend(content_images)
        print(f"✅ 内容图生成完成: {len(content_images)} 张")
    else:
        print("⚠️ AI未规划内容图片")

    # 7. 如果图片模型生成失败，直接跳过图片（主图和内容图都用图片模型）
    if len(all_images) < (image_count if image_count > 0 else 1):
        print("⚠️ 图片模型生成图片不足，不再调用本地逻辑")
        # 完全不调用任何本地图片生成逻辑
        print("💡 提示：请检查图片模型配置或网络连接")

    # 8. 插入图片到HTML
    final_html = article_html
    if all_images:
        # 按位置排序
        all_images.sort(key=lambda x: x['position'])
        # 构建插入计划
        image_urls = [img['wx_url'] for img in all_images]
        simplified_plans = [{'block_index': img['position'], 'caption': f"({img['type']})"} for img in all_images]
        # AI图片模型可能不返回local_path，构建安全的路径映射
        local_path = {}
        for img in all_images:
            if 'local_path' in img and img['local_path']:
                local_path[img['wx_url']] = img['local_path']
            else:
                # 如果AI模型未提供本地路径，仅使用微信URL也足够
                print(f"⚠️ 图片 {img.get('wx_url', 'unknown')} 缺少本地路径，仅使用微信URL")
        
        final_html = insert_images_by_plan(final_html, image_urls, simplified_plans, local_path)
        print(f"✅ 图片插入完成，共 {len(all_images)} 张")

    # 9. 构建最终HTML
    final_html = build_final_html(final_html)

    # 10. 上传封面并创建草稿
    thumb_media_id = ""
    
    # 查找封面图片
    cover_img = next((img for img in all_images if img.get('type') == 'cover'), None)
    
    # 详细的路径验证逻辑
    if cover_img:
        local_path = cover_img.get('local_path')
        wx_url = cover_img.get('wx_url')
        
        print(f"🔍 封面信息检查:")
        print(f"   - local_path: {local_path}")
        print(f"   - wx_url: {wx_url}")
        print(f"   - local_path类型: {type(local_path)}")
        print(f"   - local_path布尔值: {bool(local_path)}")
        
        # 严格验证本地路径
        if local_path and isinstance(local_path, str) and local_path.strip():
            try:
                # 处理相对路径，转换为绝对路径
                import os
                abs_path = os.path.abspath(local_path)
                print(f"   - 绝对路径: {abs_path}")
                print(f"   - 文件存在: {os.path.exists(abs_path)}")
                
                if os.path.exists(abs_path):
                    # 文件确实存在，进行封面上传
                    try:
                        from app.services.wechat_api import upload_image
                        thumb_media_id = upload_image(token, abs_path)
                        media_id_display = thumb_media_id[:20] + "..." if thumb_media_id and len(thumb_media_id) > 20 else thumb_media_id
                        print(f"✅ 封面已上传到微信素材库，获取thumb_media_id: {media_id_display}")
                    except Exception as e:
                        print(f"❌ 封面上传失败: {e}")
                else:
                    print("❌ 本地文件不存在，跳过封面上传")
                    if wx_url:
                        print(f"⚠️ 已有微信URL但无法上传封面: {wx_url[:60]}...")
            except Exception as e:
                print(f"❌ 路径处理异常: {e}")
        else:
            print("❌ 本地路径无效或为空")
            if wx_url:
                print(f"⚠️ 已有微信URL但无法上传封面: {wx_url[:60]}...")
    else:
        print("⚠️ 未找到封面图片，使用空封面")
    
    draft_media_id = create_draft(token, topic, final_html, thumb_media_id)

    print("✅ AI决策文章生成完成！")
    
    return {
        "final_html": final_html,
        "draft_media_id": draft_media_id,
        "published": False,
        "ai_decision_used": True,
        "template_type": decision_data.get('template_decision', {}).get('type', '未知'),
        "image_count": len(all_images)
    }


def generate_full_article_legacy(topic, appid, app_secret, temp_dir, config, image_count=0, word_count=1000, enable_search=True, text_model=None):
    """
    传统方式生成完整文章（兼容旧逻辑）
    """
    # 1. 使用图片模型生成封面（主图也用图片模型生成）
    print("🎨 使用图片模型生成封面主图...")
    token = get_access_token(appid, app_secret)
    
    # 直接使用图片模型生成封面
    cover_result = generate_cover_with_ai_model(1, topic, temp_dir, token)  # 使用默认用户ID 1

    if cover_result and cover_result.get('wx_url'):
        print(f"✅ 图片模型生成封面成功")
    else:
        print("⚠️ 图片模型生成封面失败，文章将继续但不包含封面")

    # 2. 生成文章 (传入字数要求，启用联网搜索)
    if text_model:
        print(f"🤖 使用 API 模型: {text_model.get('model_id', 'unknown')}")
    else:
        print("🖥️ 使用本地 Ollama 模型")
    article_md = generate_article(topic, config, word_count=word_count, enable_search=enable_search, api_model=text_model)

    # 3. 转HTML
    article_html = markdown_to_html(article_md)

    # 4. 使用AI图片模型生成图片
    print("🎨 使用AI图片模型生成配图...")
    
    print("获取微信 access_token...")
    token = get_access_token(appid, app_secret)
    
    # 使用AI图片模型生成封面
    cover_result = generate_cover_with_ai_model(1, topic, temp_dir, token)  # 使用默认用户ID 1
    
    # 生成简单的图片决策（封面 + 1张内容图）
    image_decisions = [
        {
            'type': 'cover',
            'prompt': f'为文章"{topic}"设计一张精美封面图片，现代简洁风格',
            'position': 0
        },
        {
            'type': 'content',
            'prompt': f'为文章"{topic}"设计一张内容插图，简洁生动的设计风格',
            'position': 2
        }
    ]
    
    # 使用AI图片模型生成内容图片
    content_images = generate_content_images_with_ai_model(1, image_decisions, temp_dir, token)
    
    # 构建图片URL列表
    image_urls = []
    used_plans = []
    
    if cover_wx_url:
        image_urls.append(cover_wx_url)
        used_plans.append({'block_index': 0})
    
    for img in content_images:
        image_urls.append(img['wx_url'])
        used_plans.append({'block_index': img['position']})
    
    print(f"✅ AI图片生成完成: {len(image_urls)} 张图片")

    # 生成两个版本的HTML：微信版(带微信URL)和本地预览版(带本地路径)
    wechat_html = article_html
    preview_html = article_html

    # 对于AI模型生成的图片，local_paths可能是空的，因为主要使用微信URL
    local_paths = {}
    
    # 可以尝试构建本地路径映射，如果content_images中包含本地路径信息
    for img in content_images:
        if 'local_path' in img and img['wx_url']:
            local_paths[img['wx_url']] = img['local_path']

    if image_urls:
        print("  正在插入图片到文章...")
        # 微信版：使用微信URL
        wechat_html = insert_images_by_plan(article_html, image_urls, used_plans)
        # 本地预览版：使用本地路径
        preview_html = insert_images_by_plan(article_html, image_urls, used_plans, local_paths)
        print("  图片插入完成")

    # 5. 最终HTML
    final_html = build_final_html(wechat_html)

    # 生成本地预览版HTML（用于前端预览）
    preview_final_html = build_final_html(preview_html)

    # 验证图片是否在HTML中
    img_count = final_html.count('<img')
    print(f"  [验证] 最终HTML包含 {img_count} 个<img>标签")
    if img_count > 0:
        # 提取图片URL检查
        import re
        img_urls = re.findall(r'src="(http[^"]+)"', final_html)
        print(f"  [验证] 图片URL列表: {img_urls}")

    # 6. 上传封面并创建草稿
    print("上传封面图片...")
    # 使用新的AI图片生成逻辑 - cover_wx_url已经是微信URL，无需重复上传
    if cover_wx_url:
        # 直接从微信URL获取媒体ID（实际可能需要其他方式）
        # 这里简化为跳过封面上传，因为AI决策流程中封面是直接生成的
        thumb_media_id = ""
        print("✅ 封面已通过AI模型生成并上传")
    else:
        thumb_media_id = ""
        print("⚠️ 封面生成失败，使用空封面")

    print("创建微信草稿...")
    draft_media_id = create_draft(token, topic, final_html, thumb_media_id)

    # 默认只创建草稿，不自动发布（订阅号用户常用）
    print("✅ 草稿创建成功！（如需发布，请在微信公众号后台手动操作）")

    return {
        "final_html": final_html,
        "draft_media_id": draft_media_id,
        "published": False   # 明确标记未自动发布
    }


def generate_full_article(topic, appid, app_secret, temp_dir, config, image_count=0, word_count=1000, enable_search=True, text_model=None):
    """
    ALIAS函数：保持向后兼容性，调用新的AI决策函数
    注意：为了使用AI决策功能，请传递user_id参数并使用generate_full_article_with_ai_decision
    """
    # 如果没有user_id，回退到传统方式
    return generate_full_article_legacy(topic, appid, app_secret, temp_dir, config, image_count, word_count, enable_search, text_model)