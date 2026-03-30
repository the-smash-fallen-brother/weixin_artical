from flask import Blueprint, render_template, request, jsonify, current_app
import uuid
import os
import shutil

from app.services.article import generate_full_article
from app.models import Usage

main = Blueprint('main', __name__)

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

@main.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        topic = request.form.get('topic', '').strip()
        appid = request.form.get('appid', '').strip()
        app_secret = request.form.get('app_secret', '').strip()

        if not topic or not appid or not app_secret:
            return jsonify({"error": "请填写文章主题、AppID 和 AppSecret"}), 400

        # 限流检查（目前总是通过）
        if not Usage.can_use(appid, current_app.config.get('DAILY_LIMIT', 10)):
            return jsonify({"error": "今日使用次数已达上限，请明天再试"}), 429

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

            Usage.increment(appid)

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