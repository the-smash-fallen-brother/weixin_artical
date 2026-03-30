import requests
import json
import os
import random
import re
import time
from PIL import Image
from tools import PremiumCoverGenerator, BaiduImageCrawler, ContentImageGenerator

########################################
# 配置区域
########################################

APP_ID = "wxa278b9683c212f0c"
APP_SECRET = "4e2fa9a295e80ac1247903ea0d9371e3"

OLLAMA_URL = "http://localhost:11434/v1/chat/completions"
MODEL_NAME = "qwen2.5:7b-instruct"

IMAGE_PATH = "cover.png"
IMAGES_DIR = "images"
MAX_INSERT_IMAGES = 3
ENABLE_PUBLISH = True

COVER_CACHE_FILE = "cover_media_id.txt"


########################################
# 获取 access_token
########################################

def get_access_token():
    url = "https://api.weixin.qq.com/cgi-bin/token"
    params = {
        "grant_type": "client_credential",
        "appid": APP_ID,
        "secret": APP_SECRET
    }
    res = requests.get(url, params=params).json()
    if "access_token" not in res:
        raise Exception(f"获取token失败: {res}")
    return res["access_token"]


########################################
# 生成文章（Markdown）
########################################

def generate_article(prompt):
    payload = {
        "model": MODEL_NAME,
        "messages": [
            {
                "role": "user",
                "content": f"""请写一篇公众号文章，主题：{prompt}，不少于800字。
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
    res = requests.post(OLLAMA_URL, json=payload).json()
    article = res["choices"][0]["message"]["content"]
    return article


########################################
# 改进的 Markdown 转 HTML（修复列表问题）
########################################

def markdown_to_html(md_text):
    lines = md_text.split('\n')
    html_parts = []
    in_list = None
    list_items = []
    pending_content = None

    # 微信支持的样式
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
# 模型决策图片计划
########################################

def plan_images(article_md, topic):
    prompt = f"""请分析下面这篇关于“{topic}”的文章，为文章选择合适的配图。你需要输出一个JSON数组，每个元素包含：
- "keyword": 用于搜索图片的关键词（中文或英文，最好是具体事物、场景）
- "block_index": 插入位置，对应HTML块级元素的索引（从0开始）。块级元素包括：<p>, <h1-3>, <blockquote>, <ul>, <ol>。你可以根据文章内容决定在哪个段落之后插入图片，例如第一段后插入索引0，第二段后插入索引1等。
- "caption": 图片的简短说明（可选）

要求：
- 最多选择 {MAX_INSERT_IMAGES} 张图片，不要超过这个数量。
- 关键词应精准反映图片内容，与文章紧密相关。
- 插入位置应选择在内容转折、举例说明、总结或需要视觉辅助的地方。
- 只输出JSON数组，不要其他文字。

文章内容：
{article_md[:2000]}  # 限制长度避免超出模型上下文
"""
    payload = {"model": MODEL_NAME, "messages": [{"role": "user", "content": prompt}]}
    try:
        res = requests.post(OLLAMA_URL, json=payload).json()
        raw = res["choices"][0]["message"]["content"].strip()
        if raw.startswith("```json"):
            raw = raw[7:]
        if raw.startswith("```"):
            raw = raw[3:]
        if raw.endswith("```"):
            raw = raw[:-3]
        raw = raw.strip()
        plans = json.loads(raw)
        if not isinstance(plans, list):
            raise ValueError("输出不是JSON数组")
        plans = plans[:MAX_INSERT_IMAGES]
        return plans
    except Exception as e:
        print(f"图片计划生成失败，将使用默认策略: {e}")
        return [{"keyword": topic, "block_index": 0, "caption": "配图"}]


########################################
# 图片压缩（微信要求 ≤1MB）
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
    else:
        # 若仍过大，缩放尺寸
        ratio = (max_size_kb / file_size) ** 0.5
        new_width = int(img.width * ratio)
        new_height = int(img.height * ratio)
        img.thumbnail((new_width, new_height), Image.Resampling.LANCZOS)
        img.save(image_path, "JPEG", quality=85)
        return image_path


########################################
# 内容图片上传（返回永久 URL）
########################################

def upload_image_for_content(access_token, image_path):
    url = "https://api.weixin.qq.com/cgi-bin/media/uploadimg"
    params = {"access_token": access_token}
    with open(image_path, "rb") as f:
        files = {"media": f}
        resp = requests.post(url, params=params, files=files)
        result = resp.json()
    if "url" not in result:
        raise Exception(f"图片上传失败: {result}")
    return result["url"]


########################################
# 根据计划爬取图片并上传（返回 URL 列表）
########################################

def fetch_images_by_plan(access_token, plans):
    if not os.path.exists(IMAGES_DIR):
        os.makedirs(IMAGES_DIR)
    crawler = BaiduImageCrawler(save_root=IMAGES_DIR)
    image_urls = []
    for plan in plans:
        keyword = plan.get("keyword")
        if not keyword:
            continue
        print(f"正在爬取关键词「{keyword}」的图片...")
        try:
            urls = crawler.search(keyword, num=1)
            if not urls:
                print(f"未找到关键词「{keyword}」的图片")
                continue
            img_url = urls[0]
            # 下载临时文件
            save_dir = os.path.join(IMAGES_DIR, keyword)
            os.makedirs(save_dir, exist_ok=True)
            timestamp = int(time.time() * 1000)
            ext = img_url.split('.')[-1].split('?')[0]
            if ext not in ['jpg', 'jpeg', 'png', 'gif', 'webp']:
                ext = 'jpg'
            filename = f"{keyword}_{timestamp}.{ext}"
            local_path = os.path.join(save_dir, filename)

            resp = requests.get(img_url, headers=crawler.headers, timeout=10)
            with open(local_path, "wb") as f:
                f.write(resp.content)

            # 压缩（确保 ≤1MB）
            compress_image(local_path, max_size_kb=1024)

            # 上传获取 URL
            wx_url = upload_image_for_content(access_token, local_path)
            image_urls.append(wx_url)
            print(f"图片已上传: {wx_url}")

            # 可选：删除本地临时文件
            # os.remove(local_path)

        except Exception as e:
            print(f"处理关键词「{keyword}」失败: {e}")
            continue
    return image_urls


########################################
# 构建图片块（使用 URL）
########################################

def build_image_block(image_url, alt_text="配图", caption=""):
    img_html = f'<p style="text-align:center;margin:10px 0;"><img src="{image_url}" alt="{alt_text}" style="max-width:100%;height:auto;"></p>'
    if caption:
        img_html += f'<p style="font-size:14px;color:#888888;text-align:center;margin:5px 0 10px 0;">{caption}</p>'
    return img_html


########################################
# 按计划插入图片（使用 URL）
########################################

def insert_images_by_plan(html_content, image_urls, plans):
    if not image_urls or not plans:
        return html_content

    block_pattern = r'(<p[^>]*>.*?</p>|<h[1-3][^>]*>.*?</h[1-3]>|<blockquote[^>]*>.*?</blockquote>|<ul[^>]*>.*?</ul>|<ol[^>]*>.*?</ol>)'
    blocks = re.findall(block_pattern, html_content, flags=re.DOTALL)
    if len(blocks) <= 2:
        return html_content

    insert_data = []
    for i, (plan, img_url) in enumerate(zip(plans, image_urls)):
        idx = plan.get("block_index")
        if idx is not None and 0 <= idx < len(blocks):
            insert_data.append((idx, img_url, plan.get("caption", "")))
    insert_data.sort(key=lambda x: x[0], reverse=True)

    for idx, img_url, caption in insert_data:
        img_block = build_image_block(img_url, alt_text="配图", caption=caption)
        blocks.insert(idx + 1, img_block)

    return '\n\n'.join(blocks)


########################################
# 获取封面参数（AI 决策）
########################################

def get_cover_params_from_ai(topic):
    prompt = f"""请根据文章主题“{topic}”，为公众号封面设计一套高级视觉参数。
输出纯JSON，格式如下：
{{
    "bg_color": [R, G, B],
    "card_color": [R, G, B],
    "text_color": [R, G, B],
    "radius": 整数
}}
要求：
- 颜色搭配高级和谐，符合主题调性
- 背景色和卡片色有明显对比
- 只输出JSON，不要有其他文字
"""
    payload = {"model": MODEL_NAME, "messages": [{"role": "user", "content": prompt}]}
    try:
        res = requests.post(OLLAMA_URL, json=payload).json()
        raw = res["choices"][0]["message"]["content"].strip()
        if raw.startswith("```json"):
            raw = raw[7:]
        if raw.endswith("```"):
            raw = raw[:-3]
        raw = raw.strip()
        params = json.loads(raw)
        required = ["bg_color", "card_color", "text_color", "radius"]
        if all(k in params for k in required):
            return params
        else:
            raise ValueError("返回参数不全")
    except Exception as e:
        print(f"获取封面参数失败，使用默认参数: {e}")
        return {"bg_color": [245, 247, 250], "card_color": [255, 255, 255],
                "text_color": [30, 30, 30], "radius": 30}


########################################
# 上传封面（带缓存）
########################################

def upload_image(access_token):
    # 文件大小检查
    file_size = os.path.getsize(IMAGE_PATH) / 1024 / 1024
    if file_size > 2:
        raise Exception(f"封面图片大小 {file_size:.2f}MB 超过 2MB 限制")
    # 格式检查
    if not IMAGE_PATH.lower().endswith(('.png', '.jpg', '.jpeg', '.bmp', '.gif')):
        raise Exception("封面图片格式不支持，请使用 png/jpg/jpeg/bmp/gif")

    if os.path.exists(COVER_CACHE_FILE):
        with open(COVER_CACHE_FILE, "r") as f:
            cached_id = f.read().strip()
            if cached_id:
                print("使用缓存的封面 media_id")
                return cached_id

    url = "https://api.weixin.qq.com/cgi-bin/material/add_material"
    params = {"access_token": access_token, "type": "image"}
    with open(IMAGE_PATH, "rb") as f:
        files = {"media": f}
        res = requests.post(url, params=params, files=files).json()
    if "media_id" not in res:
        raise Exception(f"封面上传失败: {res}")
    media_id = res["media_id"]
    with open(COVER_CACHE_FILE, "w") as f:
        f.write(media_id)
    return media_id


########################################
# 构建完整HTML模板（不含多余标签）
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
    full_html = f"{article_html}{divider}{interaction}{footer}"
    return full_html


########################################
# 创建草稿
########################################

def create_draft(access_token, title, content, thumb_media_id):
    url = "https://api.weixin.qq.com/cgi-bin/draft/add"
    payload = {
        "articles": [{
            "title": title,
            "author": "AI助手",
            "digest": "AI自动生成公众号文章",
            "content": content,
            "thumb_media_id": thumb_media_id,
            "show_cover_pic": 1
        }]
    }
    json_str = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    headers = {'Content-Type': 'application/json'}
    res = requests.post(url, params={"access_token": access_token}, data=json_str, headers=headers).json()
    if "media_id" not in res:
        raise Exception(f"草稿创建失败: {res}")
    return res["media_id"]


########################################
# 发布文章
########################################

def publish_article(access_token, media_id):
    url = "https://api.weixin.qq.com/cgi-bin/freepublish/submit"
    payload = {"media_id": media_id}
    json_str = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    headers = {'Content-Type': 'application/json'}
    res = requests.post(url, params={"access_token": access_token}, data=json_str, headers=headers).json()
    if res.get("errcode") != 0:
        raise Exception(f"发布失败: {res}")
    return res


########################################
# 主流程
########################################

def main():
    topic = input("请输入公众号文章主题：")
    print("AI 正在设计封面风格...")
    cover_params = get_cover_params_from_ai(topic)

    print("生成封面图片...")
    if os.path.exists(COVER_CACHE_FILE):
        os.remove(COVER_CACHE_FILE)
    cover_gen = PremiumCoverGenerator(width=900, height=500)
    cover_gen.create_cover(
        title=topic,
        subtitle="AI 智能生成 | 深度好文",
        bg_color=tuple(cover_params["bg_color"]),
        card_color=tuple(cover_params["card_color"]),
        text_color=tuple(cover_params["text_color"]),
        radius=cover_params["radius"],
        save_path=IMAGE_PATH
    )

    print("生成文章中...")
    article_md = generate_article(topic)

    print("解析Markdown并转换为HTML...")
    article_html = markdown_to_html(article_md)

    print("AI 决策图片关键词及插入位置...")
    plans = plan_images(article_md, topic)

    print("获取 access_token...")
    token = get_access_token()

    print("根据计划爬取百度图片并上传微信...")
    image_urls = fetch_images_by_plan(token, plans)

    if image_urls:
        print(f"获取到 {len(image_urls)} 张配图 URL，按计划插入...")
        article_html = insert_images_by_plan(article_html, image_urls, plans)
    else:
        print("未获取到配图，跳过插入图片步骤")

    print("套用完整模板...")
    final_html = build_final_html(article_html)

    # 本地预览
    with open("output.html", "w", encoding="utf-8") as f:
        f.write(final_html)
    print("HTML已保存至 output.html")

    print("上传封面图片...")
    thumb_media_id = upload_image(token)

    print("创建草稿...")
    draft_media_id = create_draft(token, topic, final_html, thumb_media_id)

    if ENABLE_PUBLISH:
        print("开始发布文章...")
        publish_article(token, draft_media_id)
        print("发布成功 🎉")
    else:
        print("仅生成草稿，未发布")


if __name__ == "__main__":
    main()