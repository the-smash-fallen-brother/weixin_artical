import os
import json
import requests
import re
import time
from PIL import Image

from app.services.cover import PremiumCoverGenerator
from app.services.image import BaiduImageCrawler
from app.services.wechat_api import get_access_token, upload_image_for_content, upload_image, create_draft, publish_article


########################################
# 生成文章（Markdown）
########################################
def generate_article(topic, config):
    """调用 OLLAMA 生成文章"""
    # 使用 .get() 方法安全获取配置，支持字典式访问
    ollama_url = config.get('OLLAMA_URL', "http://localhost:11434/v1/chat/completions")
    model_name = config.get('MODEL_NAME', "qwen2.5:7b-instruct")

    payload = {
        "model": model_name,
        "messages": [
            {
                "role": "user",
                "content": f"""请写一篇公众号文章，主题：{topic}，不少于800字。
要求：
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
            }
        ]
    }

    try:
        print(f"正在调用 OLLAMA → URL: {ollama_url} | 模型: {model_name}")
        res = requests.post(ollama_url, json=payload, timeout=120).json()

        if "choices" not in res or not res["choices"]:
            raise Exception(f"OLLAMA 返回格式错误: {res}")

        article = res["choices"][0]["message"]["content"]
        print("✅ OLLAMA 文章生成成功（长度: {} 字符）".format(len(article)))
        return article

    except requests.exceptions.ConnectionError:
        raise Exception("无法连接到 OLLAMA 服务。请确认 ollama serve 已运行，且地址为 http://localhost:11434")
    except requests.exceptions.Timeout:
        raise Exception("OLLAMA 请求超时，可能是模型正在加载或资源不足")
    except Exception as e:
        raise Exception(f"OLLAMA 调用失败: {str(e)}")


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
# 根据计划获取并上传图片
########################################
def fetch_images_by_plan(access_token, plans, temp_dir):
    if not plans:
        print("没有图片计划，跳过配图")
        return [], [], {}
    crawler = BaiduImageCrawler(save_root=temp_dir)
    image_urls = []
    used_plans = []
    local_paths = {}  # 微信URL -> 本地路径 的映射
    print(f"开始处理 {len(plans)} 张配图计划...")
    for i, plan in enumerate(plans, 1):
        keyword = plan.get("keyword")
        block_index = plan.get("block_index", 0)
        if not keyword:
            print(f"  [{i}] 跳过：关键词为空")
            continue
        print(f"  [{i}] 关键词「{keyword}」→ 插入位置: 第{block_index}段后")
        try:
            urls = crawler.search(keyword, num=1)
            if not urls:
                print(f"  [{i}] 未找到图片URL")
                continue
            img_url = urls[0]
            print(f"  [{i}] 获取图片URL: {img_url[:60]}...")
            local_path = os.path.join(temp_dir, f"{keyword}_{int(time.time())}.jpg")
            resp = requests.get(img_url, headers=crawler.headers, timeout=10)
            with open(local_path, "wb") as f:
                f.write(resp.content)
            print(f"  [{i}] 图片已下载: {local_path}")
            compress_image(local_path)
            print(f"  [{i}] 图片已压缩")
            wx_url = upload_image_for_content(access_token, local_path)
            print(f"  [{i}] 图片已上传至微信: {wx_url[:60]}...")
            image_urls.append(wx_url)
            used_plans.append(plan)
            local_paths[wx_url] = local_path  # 保存映射关系
        except Exception as e:
            print(f"  [{i}] 获取图片失败: {keyword}, 错误: {e}")
            continue
    print(f"配图处理完成: {len(image_urls)}/{len(plans)} 张成功")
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
            # 如果有本地路径，则使用本地路径（用于预览）
            display_url = local_paths[i] if local_paths and i < len(local_paths) else img_url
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
def generate_full_article(topic, appid, app_secret, temp_dir, config):
    # 1. 生成封面
    cover_gen = PremiumCoverGenerator(900, 500)
    cover_path = os.path.join(temp_dir, "cover.png")
    cover_gen.create_cover(
        title=topic,
        subtitle="AI 智能生成 | 深度好文",
        bg_color=(245, 247, 250),
        card_color=(255, 255, 255),
        text_color=(30, 30, 30),
        radius=30,
        save_path=cover_path
    )
    print(f"✅ 高级封面已生成：{cover_path}")

    # 2. 生成文章
    print("正在生成文章内容...")
    article_md = generate_article(topic, config)

    # 3. 转HTML
    article_html = markdown_to_html(article_md)

    # 4. 图片计划 + 爬取上传
    print("正在规划配图...")
    max_images = config.get('MAX_INSERT_IMAGES', 3)
    plans = plan_images(article_md, topic, config, max_images)
    print(f"  规划完成: {len(plans)} 张图片")
    for i, plan in enumerate(plans):
        print(f"    [{i+1}] 关键词: {plan.get('keyword')}, 插入位置: {plan.get('block_index')}")

    print("获取微信 access_token...")
    token = get_access_token(appid, app_secret)

    print("正在下载并上传配图...")
    image_urls, used_plans = fetch_images_by_plan(token, plans, temp_dir)
    print(f"  成功处理: {len(image_urls)}/{len(plans)} 张图片")

    # 生成两个版本的HTML：微信版(带微信URL)和本地预览版(带本地路径)
    wechat_html = article_html
    preview_html = article_html

    if image_urls:
        print("  正在插入图片到文章...")
        # 微信版：使用微信URL
        wechat_html = insert_images_by_plan(article_html, image_urls, used_plans)
        # 本地预览版：使用本地路径
        preview_html = insert_images_by_plan(article_html, image_urls, used_plans, use_local_paths=True)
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
    thumb_media_id = upload_image(token, cover_path)

    print("创建微信草稿...")
    draft_media_id = create_draft(token, topic, final_html, thumb_media_id)

    # 默认只创建草稿，不自动发布（订阅号用户常用）
    print("✅ 草稿创建成功！（如需发布，请在微信公众号后台手动操作）")

    return {
        "final_html": final_html,
        "draft_media_id": draft_media_id,
        "published": False   # 明确标记未自动发布
    }