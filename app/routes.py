from flask import Blueprint, render_template, request, jsonify, current_app, session
from datetime import datetime
import uuid
import os
import shutil

from app.services.article import generate_full_article, generate_article_with_template, markdown_to_html, build_final_html, plan_images, fetch_images_by_plan, insert_images_by_plan
from app.models import Usage, User

main = Blueprint('main', __name__)


def get_current_user_email():
    """获取当前用户邮箱"""
    # 从session获取
    user_id = session.get('user_id')
    if user_id:
        user = User.query.get(user_id)
        if user:
            return user.email

    # 从请求头Authorization获取
    from flask import request as flask_request
    auth_header = flask_request.headers.get('Authorization', '')
    if auth_header.startswith('Bearer '):
        token = auth_header[7:]
        user = User.query.filter_by(auth_token=token).first()
        if user and user.token_expires_at and user.token_expires_at > datetime.utcnow():
            return user.email
    return None


@main.route('/login')
def login_page():
    """登录页面"""
    return render_template('login.html')


@main.route('/register')
def register_page():
    """注册页面"""
    return render_template('register.html')


@main.route('/guide')
def guide_page():
    """使用教程页面"""
    return render_template('guide.html')


@main.route('/pricing')
def pricing_page():
    """充值页面"""
    return render_template('pricing.html')


@main.route('/template')
def template_page():
    """模板详情页"""
    return render_template('template_detail.html')


@main.route('/workspace')
def workspace_page():
    """工作区页面（付费用户专属）"""
    return render_template('workspace.html')


# 模板预览API
@main.route('/api/template/preview', methods=['POST'])
def template_preview():
    """生成模板预览HTML"""
    data = request.get_json()
    category = data.get('category', 'news')
    template_id = data.get('template_id', 'hot')
    topic = data.get('topic', '')

    # 不同分类的示例主题
    sample_topics = {
        'news': '2024年科技发展趋势分析',
        'tech': 'AI大模型在各行业的应用',
        'life': '如何在忙碌生活中保持健康',
        'business': '创业公司融资攻略',
        'education': '在线教育的未来趋势',
        'food': '家常美食制作教程',
        'travel': '热门旅游目的地推荐',
        'health': '职场压力缓解方法'
    }

    # 不同模板的标题风格
    template_titles = {
        'news': {
            'hot': '🔥 {topic}',
            'in_depth': '{topic}深度解读',
            'industry': '行业观察：{topic}'
        },
        'tech': {
            'hot': '【科技前沿】{topic}',
            'in_depth': '技术解析：{topic}',
            'industry': '科技洞察：{topic}'
        },
        'life': {
            'hot': '💡 {topic}',
            'in_depth': '深度：{topic}',
            'industry': '生活美学：{topic}'
        },
        'business': {
            'hot': '📈 {topic}',
            'in_depth': '商业观察：{topic}',
            'industry': '创业指南：{topic}'
        },
        'education': {
            'hot': '📚 {topic}',
            'in_depth': '教育研究：{topic}',
            'industry': '学术探讨：{topic}'
        },
        'food': {
            'hot': '🍳 {topic}',
            'in_depth': '美食指南：{topic}',
            'industry': '烹饪技巧：{topic}'
        },
        'travel': {
            'hot': '✈️ {topic}',
            'in_depth': '深度游：{topic}',
            'industry': '旅行攻略：{topic}'
        },
        'health': {
            'hot': '💪 {topic}',
            'in_depth': '健康解读：{topic}',
            'industry': '养生之道：{topic}'
        }
    }

    # 不同模板的内容结构
    template_structures = {
        'hot': {
            'sections': [
                {'title': '事件回顾', 'icon': '📰', 'content': '这里是事件的核心内容概述，简要介绍事件的背景和重要性，吸引读者关注。'},
                {'title': '关键细节', 'icon': '🔍', 'content': '详细描述事件的关键细节，包括时间、地点、人物等重要信息。'},
                {'title': '影响分析', 'icon': '📊', 'content': '分析该事件对相关领域的影响，以及未来可能的发展趋势。'},
                {'title': '专家观点', 'icon': '💬', 'content': '引用行业专家或权威人士的观点，为读者提供多元化的视角。'}
            ],
            'style': 'news'
        },
        'in_depth': {
            'sections': [
                {'title': '背景介绍', 'icon': '📖', 'content': '深入介绍主题的背景信息，帮助读者建立完整的认知框架。'},
                {'title': '核心问题', 'icon': '❓', 'content': '分析该主题涉及的核心问题和挑战，提供专业见解。'},
                {'title': '解决方案', 'icon': '✅', 'content': '提供切实可行的解决方案或建议，具有实际参考价值。'},
                {'title': '实施路径', 'icon': '🛤️', 'content': '详细说明具体的实施步骤和方法，步骤清晰可操作。'},
                {'title': '总结展望', 'icon': '🔮', 'content': '总结全文要点，并对未来发展进行合理展望。'}
            ],
            'style': 'magazine'
        },
        'industry': {
            'sections': [
                {'title': '行业现状', 'icon': '🏢', 'content': '客观描述当前行业的发展状况，包括市场规模、竞争格局等。'},
                {'title': '痛点分析', 'icon': '⚠️', 'content': '深入分析行业面临的主要问题和挑战。'},
                {'title': '机遇与挑战', 'icon': '⚖️', 'content': '辩证分析行业发展的机遇和面临的挑战。'},
                {'title': '发展趋势', 'icon': '📈', 'content': '预测行业未来的发展趋势和方向。'},
                {'title': '建议总结', 'icon': '💡', 'content': '为读者提供实用的建议和行动指南。'}
            ],
            'style': 'editorial'
        }
    }

    # 获取模板信息
    actual_topic = topic if topic else sample_topics.get(category, '示例主题')
    title_pattern = template_titles.get(category, template_titles['news']).get(template_id, '{topic}')
    title = title_pattern.format(topic=actual_topic)
    structure = template_structures.get(template_id, template_structures['hot'])

    # 生成预览HTML
    html = generate_template_preview_html(
        title=title,
        category=category,
        template_id=template_id,
        structure=structure,
        actual_topic=actual_topic
    )

    return jsonify({
        "success": True,
        "html": html,
        "title": title
    })


def generate_template_preview_html(title, category, template_id, structure, actual_topic):
    """生成模板预览HTML"""

    # 分类对应的颜色主题
    category_colors = {
        'news': {'primary': '#e74c3c', 'secondary': '#c0392b', 'bg': '#fff5f5'},
        'tech': {'primary': '#3498db', 'secondary': '#2980b9', 'bg': '#f5f9ff'},
        'life': {'primary': '#27ae60', 'secondary': '#1e8449', 'bg': '#f5fff5'},
        'business': {'primary': '#f39c12', 'secondary': '#d68910', 'bg': '#fffef5'},
        'education': {'primary': '#9b59b6', 'secondary': '#8e44ad', 'bg': '#faf5ff'},
        'food': {'primary': '#e67e22', 'secondary': '#d35400', 'bg': '#fffaf5'},
        'travel': {'primary': '#1abc9c', 'secondary': '#16a085', 'bg': '#f5fffa'},
        'health': {'primary': '#e91e63', 'secondary': '#c2185b', 'bg': '#fff5f8'}
    }

    colors = category_colors.get(category, category_colors['news'])

    # 生成文章段落
    sections_html = ""
    for section in structure['sections']:
        sections_html += f"""
        <section class="preview-section">
            <h3>{section['icon']} {section['title']}</h3>
            <p>{section['content']}</p>
            <p style="color: #888; font-size: 14px; margin-top: 10px;">
                在这里，AI将根据您选择的主题「{actual_topic}」自动生成详细内容...
            </p>
        </section>
        """

    # 风格特定的CSS
    style_css = ""
    if structure['style'] == 'magazine':
        style_css = f"""
            .preview-content {{ font-size: 17px; line-height: 1.9; }}
            .preview-section {{ border-left: 4px solid {colors['primary']}; padding-left: 20px; margin: 30px 0; }}
            .preview-section h3 {{ color: {colors['primary']}; font-size: 20px; margin-bottom: 15px; }}
            .preview-section p {{ color: #444; text-indent: 2em; }}
        """
    elif structure['style'] == 'editorial':
        style_css = f"""
            .preview-content {{ font-size: 16px; line-height: 2; }}
            .preview-section {{ margin: 25px 0; padding: 20px; background: {colors['bg']}; border-radius: 8px; }}
            .preview-section h3 {{ color: {colors['secondary']}; font-size: 18px; margin-bottom: 12px; }}
            .preview-section p {{ color: #555; }}
        """
    else:  # news style
        style_css = f"""
            .preview-content {{ font-size: 16px; line-height: 1.8; }}
            .preview-section {{ margin: 20px 0; }}
            .preview-section h3 {{ color: {colors['primary']}; font-size: 18px; padding-bottom: 10px; border-bottom: 1px dashed #ddd; }}
            .preview-section p {{ color: #333; text-indent: 2em; }}
        """

    badge_text = template_id.replace('_', ' ').title()
    
    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
            background: #fafafa;
            padding: 20px;
        }}
        .preview-container {{
            max-width: 680px;
            margin: 0 auto;
            background: white;
            padding: 30px;
            border-radius: 8px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }}
        .preview-header {{
            text-align: center;
            padding-bottom: 20px;
            border-bottom: 2px solid {colors['primary']};
            margin-bottom: 30px;
        }}
        .preview-title {{
            font-size: 24px;
            color: #222;
            font-weight: bold;
            line-height: 1.5;
            margin-bottom: 15px;
        }}
        .preview-meta {{
            color: #999;
            font-size: 14px;
        }}
        .preview-meta span {{
            margin: 0 10px;
        }}
        {style_css}
        .preview-cover-placeholder {{
            width: 100%;
            height: 200px;
            background: linear-gradient(135deg, {colors['primary']}, {colors['secondary']});
            border-radius: 8px;
            display: flex;
            align-items: center;
            justify-content: center;
            color: white;
            font-size: 16px;
            margin-bottom: 30px;
        }}
        .preview-footer {{
            margin-top: 40px;
            padding-top: 20px;
            border-top: 1px solid #eee;
            text-align: center;
            color: #999;
            font-size: 14px;
        }}
        .preview-badge {{
            display: inline-block;
            padding: 5px 15px;
            background: {colors['bg']};
            color: {colors['primary']};
            border-radius: 20px;
            font-size: 12px;
            margin-bottom: 20px;
        }}
    </style>
</head>
<body>
    <div class="preview-container">
        <div class="preview-badge">{badge_text} 模板预览</div>
        <div class="preview-cover-placeholder">
            📷 封面图将在生成时自动插入
        </div>
        <div class="preview-header">
            <h1 class="preview-title">{title}</h1>
            <div class="preview-meta">
                <span>👤 作者</span>
                <span>📅 {datetime.now().strftime('%Y-%m-%d')}</span>
                <span>⏱️ 约5分钟阅读</span>
            </div>
        </div>
        <div class="preview-content">
            {sections_html}
        </div>
        <div class="preview-footer">
            <p>此为模板预览效果 · 实际内容将在生成后填充</p>
        </div>
    </div>
</body>
</html>"""
    return html


# 真实预览生成API - 调用完整生成流程（不创建草稿）
@main.route('/api/generate/preview', methods=['POST'])
def generate_preview():
    """真实生成文章预览（带模板、分类、额外要求）"""
    data = request.get_json()
    topic = data.get('topic', '').strip()
    category = data.get('category', 'news')
    template_id = data.get('template_id', 'hot')
    appid = data.get('appid', '').strip()
    app_secret = data.get('app_secret', '').strip()
    extra_prompt = data.get('extra_prompt', '').strip()
    word_count = data.get('word_count', 1500)
    image_count = data.get('image_count', 3)

    if not topic:
        return jsonify({"error": "请输入文章主题"}), 400

    if not appid or not app_secret:
        return jsonify({"error": "缺少微信公众号凭证"}), 400

    # 限流检查
    email = get_current_user_email()
    can_use, error_msg = Usage.can_use(appid, email or '', current_app.config.get('DAILY_LIMIT', 10))
    if not can_use:
        return jsonify({"error": error_msg}), 429

    request_id = str(uuid.uuid4())
    temp_dir = os.path.join(current_app.root_path, '../instance/temp_images', request_id)
    os.makedirs(temp_dir, exist_ok=True)

    try:
        print(f"[真实预览生成] 主题: {topic} | 分类: {category} | 模板: {template_id}")

        # 1. 生成封面
        from app.services.cover import PremiumCoverGenerator
        cover_gen = PremiumCoverGenerator(900, 500)
        cover_path = os.path.join(temp_dir, "cover.png")
        cover_gen.create_cover(
            title=topic,
            subtitle="AI 智能生成",
            bg_color=(245, 247, 250),
            card_color=(255, 255, 255),
            text_color=(30, 30, 30),
            radius=30,
            save_path=cover_path
        )

        # 2. 生成文章（使用模板）
        article_md = generate_article_with_template(
            topic=topic,
            category=category,
            template_id=template_id,
            config=current_app.config,
            extra_prompt=extra_prompt,
            word_count=int(word_count)
        )

        # 3. 转HTML
        article_html = markdown_to_html(article_md)

        # 4. 获取access_token并处理图片
        from app.services.wechat_api import get_access_token
        token = get_access_token(appid, app_secret)

        # 计划配图
        plans = plan_images(article_md, topic, current_app.config, int(image_count))
        print(f"  规划完成: {len(plans)} 张图片")

        # 下载并上传图片
        image_urls, used_plans = fetch_images_by_plan(token, plans, temp_dir)
        print(f"  成功处理: {len(image_urls)}/{len(plans)} 张图片")

        # 生成两个版本：微信版和预览版
        preview_html = article_html
        if image_urls:
            preview_html = insert_images_by_plan(article_html, image_urls, used_plans)

        # 5. 构建最终HTML
        final_html = build_final_html(preview_html)

        # 保存本地预览
        preview_dir = os.path.join(current_app.root_path, '../static/preview', request_id)
        os.makedirs(preview_dir, exist_ok=True)

        # 复制封面
        if os.path.exists(cover_path):
            shutil.copy(cover_path, os.path.join(preview_dir, "cover.png"))

        # 保存HTML
        preview_html_path = os.path.join(preview_dir, 'index.html')
        with open(preview_html_path, 'w', encoding='utf-8') as f:
            f.write(final_html)

        # 生成封面预览URL
        cover_url = f"/static/preview/{request_id}/cover.png"

        print("[真实预览生成成功]")

        return jsonify({
            "success": True,
            "title": topic,
            "html": final_html,
            "preview_url": f"/static/preview/{request_id}/index.html",
            "cover_url": cover_url,
            "category": category,
            "template": template_id,
            "message": "预览生成成功！"
        })

    except Exception as e:
        import traceback
        print("=== 预览生成失败 ===")
        print(traceback.format_exc())

        error_msg = str(e).lower()
        if "ollama" in error_msg or "connection" in error_msg:
            user_error = "无法连接 OLLAMA 服务，请确认服务已启动"
        else:
            user_error = f"生成失败：{str(e)}"

        return jsonify({"error": user_error}), 500

    finally:
        if os.path.exists(temp_dir):
            shutil.rmtree(temp_dir, ignore_errors=True)


# 发布到草稿API
@main.route('/api/generate/publish', methods=['POST'])
def publish_article():
    """发布文章到草稿箱"""
    data = request.get_json()
    topic = data.get('topic', '').strip()
    category = data.get('category', 'news')
    template_id = data.get('template_id', 'hot')
    appid = data.get('appid', '').strip()
    app_secret = data.get('app_secret', '').strip()
    extra_prompt = data.get('extra_prompt', '').strip()
    word_count = data.get('word_count', 1500)

    if not topic or not appid or not app_secret:
        return jsonify({"error": "缺少必要参数"}), 400

    request_id = str(uuid.uuid4())
    temp_dir = os.path.join(current_app.root_path, '../instance/temp_images', request_id)
    os.makedirs(temp_dir, exist_ok=True)

    try:
        # 调用完整生成流程（包含创建草稿）
        result = generate_full_article(
            topic=topic,
            appid=appid,
            app_secret=app_secret,
            temp_dir=temp_dir,
            config=current_app.config
        )

        print("[发布成功] 草稿已创建")

        return jsonify({
            "success": True,
            "title": topic,
            "draft_media_id": result.get('draft_media_id'),
            "message": "文章已发布到草稿箱，请在微信公众号后台查看"
        })

    except Exception as e:
        return jsonify({"error": f"发布失败：{str(e)}"}), 500

    finally:
        if os.path.exists(temp_dir):
            shutil.rmtree(temp_dir, ignore_errors=True)


@main.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        topic = request.form.get('topic', '').strip()
        appid = request.form.get('appid', '').strip()
        app_secret = request.form.get('app_secret', '').strip()

        if not topic or not appid or not app_secret:
            return jsonify({"error": "请填写文章主题、AppID 和 AppSecret"}), 400

        # 获取用户邮箱进行双重验证
        email = get_current_user_email()

        # 限流检查（邮箱+AppID双重验证）
        can_use, error_msg = Usage.can_use(appid, email or '', current_app.config.get('DAILY_LIMIT', 10))
        if not can_use:
            return jsonify({"error": error_msg}), 429

        request_id = str(uuid.uuid4())
        temp_dir = os.path.join(current_app.root_path, '../instance/temp_images', request_id)
        os.makedirs(temp_dir, exist_ok=True)

        try:
            print(f"[生成开始] 主题: {topic}")
            result = generate_full_article(
                topic=topic,
                appid=appid,
                app_secret=app_secret,
                temp_dir=temp_dir,
                config=current_app.config
            )

            # 只在生成成功后计数
            if email:
                Usage.increment(appid, email)

            print("[生成成功]")

            # 保存本地预览版本（使用本地图片路径）
            preview_dir = os.path.join(current_app.root_path, '../static/preview', request_id)
            os.makedirs(preview_dir, exist_ok=True)

            # 复制图片到预览目录
            import shutil as sh
            for filename in os.listdir(temp_dir):
                if filename.endswith('.jpg') or filename == 'cover.png':
                    sh.copy(os.path.join(temp_dir, filename), os.path.join(preview_dir, filename))

            # 保存本地预览HTML
            local_preview_html = result.get('local_preview_html', result.get('final_html', ''))
            preview_html_path = os.path.join(preview_dir, 'index.html')
            with open(preview_html_path, 'w', encoding='utf-8') as f:
                f.write(local_preview_html)
            print(f"[调试] 本地预览已保存: {preview_html_path}")

            return jsonify({
                "success": True,
                "title": topic,
                "html": result.get('final_html', ''),
                "preview_url": f"/static/preview/{request_id}/index.html",
                "draft_media_id": result.get('draft_media_id'),
                "message": "生成成功！草稿已创建"
            })

        except Exception as e:
            import traceback
            print("=== 生成失败详细错误 ===")
            print(traceback.format_exc())
            print("=" * 40)

            error_msg = str(e).lower()
            if "ollama" in error_msg or "connection" in error_msg:
                user_error = "无法连接 OLLAMA 服务。\n请确认：\n1. ollama serve 已在运行\n2. 模型 qwen2.5:7b-instruct 已下载"
            else:
                user_error = f"生成失败：{str(e)}"

            return jsonify({"error": user_error}), 500

        finally:
            if os.path.exists(temp_dir):
                shutil.rmtree(temp_dir, ignore_errors=True)

    return render_template('index.html')