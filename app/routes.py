from flask import Blueprint, render_template, request, jsonify, current_app, session, make_response, send_file
from datetime import datetime
import uuid
import os
import shutil
import requests
from datetime import datetime
import uuid
import os
import shutil

from app.services.article import generate_full_article_with_ai_decision, generate_full_article
from app.services.wechat_api import (
    get_access_token, get_draft_list, get_draft_detail,
    delete_draft, get_draft_count
)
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


@main.route('/apikey')
def apikey_page():
    """密钥管理页面"""
    return render_template('apikey.html')


@main.route('/workspace')
def workspace_page():
    """工作区页面 - 草稿列表"""
    return render_template('workspace.html')


@main.route('/article/<media_id>')
def article_detail_page(media_id):
    """文章详情页"""
    return render_template('article_detail.html')


# 获取封面图（通过 thumb_media_id 下载到本地）
@main.route('/api/thumb/<thumb_media_id>')
def get_thumb_image(thumb_media_id):
    """获取草稿封面图"""
    appid = request.args.get('appid', '').strip()
    app_secret = request.args.get('appsecret', '').strip()

    if not appid or not app_secret:
        return "缺少凭证", 400

    try:
        # 获取 access_token
        token = get_access_token(appid, app_secret)

        # 调用微信接口获取图片
        url = f"https://api.weixin.qq.com/cgi-bin/material/get_material"
        params = {"access_token": token}
        payload = {"media_id": thumb_media_id}

        import json
        json_str = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        headers = {'Content-Type': 'application/json; charset=utf-8'}
        resp = requests.post(url, params=params, data=json_str, headers=headers)

        # 检查是否返回JSON错误
        content_type = resp.headers.get('Content-Type', '')
        if 'application/json' in content_type:
            data = resp.json()
            if data.get('errcode'):
                return f"获取失败: {data.get('errmsg', '')}", 500

        # 检测图片格式
        image_content = resp.content
        if len(image_content) > 0:
            # 检测PNG (PNG: 89 50 4E 47)
            if image_content[:4] == b'\x89PNG':
                ext = 'png'
                mime_type = 'image/png'
            # 检测JPEG (FF D8 FF)
            elif image_content[:3] == b'\xff\xd8\xff':
                ext = 'jpg'
                mime_type = 'image/jpeg'
            # 检测GIF (47 49 46 38)
            elif image_content[:4] == b'GIF8':
                ext = 'gif'
                mime_type = 'image/gif'
            else:
                ext = 'jpg'
                mime_type = 'image/jpeg'
        else:
            return "图片内容为空", 500

        # 保存到本地
        thumb_dir = os.path.join(current_app.root_path, '../static/thumbs')
        os.makedirs(thumb_dir, exist_ok=True)

        # 检查是否有缓存
        cache_file = os.path.join(thumb_dir, f"{thumb_media_id}.{ext}")
        if os.path.exists(cache_file):
            return send_file(cache_file, mimetype=mime_type)

        # 保存新文件
        with open(cache_file, 'wb') as f:
            f.write(image_content)

        return send_file(cache_file, mimetype=mime_type)

    except Exception as e:
        import traceback
        print(f"获取封面图失败: {traceback.format_exc()}")
        return f"获取失败: {str(e)}", 500


# 代理获取文章内容中的图片
@main.route('/api/content-image')
def get_content_image():
    """获取文章内容中的图片（代理）"""
    appid = request.args.get('appid', '').strip()
    app_secret = request.args.get('appsecret', '').strip()
    img_url = request.args.get('url', '').strip()

    print(f"[代理图片] img_url: {img_url[:100] if img_url else 'None'}...")

    if not appid or not app_secret:
        return "缺少凭证", 400

    if not img_url:
        return "缺少图片URL", 400

    try:
        # 直接代理请求图片（带上 referer 头）
        headers = {
            'Referer': 'https://mp.weixin.qq.com/',
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        resp = requests.get(img_url, headers=headers, timeout=10)
        print(f"[代理图片] 状态码: {resp.status_code}, 类型: {resp.headers.get('Content-Type')}")

        # 根据图片类型返回
        content_type = resp.headers.get('Content-Type', 'image/jpeg')
        return resp.content, 200, {'Content-Type': content_type}

    except Exception as e:
        print(f"代理图片失败: {e}")
        return f"获取失败: {str(e)}", 500


# 草稿箱 API
@main.route('/api/drafts', methods=['GET'])
def get_drafts():
    """获取草稿列表"""
    appid = request.args.get('appid', '').strip()
    app_secret = request.args.get('appsecret', '').strip()
    offset = request.args.get('offset', 0, type=int)
    count = request.args.get('count', 20, type=int)

    if not appid or not app_secret:
        response = make_response(jsonify({"error": "缺少微信公众号凭证"}))
        response.headers['Content-Type'] = 'application/json; charset=utf-8'
        return response, 400

    try:
        token = get_access_token(appid, app_secret)
        drafts = get_draft_list(token, offset, count)

        # 格式化返回数据
        items = []
        for item in drafts.get('item', []):
            articles = item.get('content', {}).get('news_item', [])
            for article in articles:
                # 封面图通过本地接口获取
                thumb_media_id = article.get('thumb_media_id', '')
                thumb_url = f"/api/thumb/{thumb_media_id}?appid={appid}&appsecret={app_secret}"

                items.append({
                    "media_id": item.get('media_id'),
                    "update_time": datetime.fromtimestamp(item.get('update_time', 0)).strftime('%Y-%m-%d %H:%M'),
                    "title": article.get('title', '无标题'),
                    "author": article.get('author', ''),
                    "digest": article.get('digest', ''),
                    "thumb_url": thumb_url,
                    "thumb_media_id": thumb_media_id,
                    "url": article.get('url', ''),
                    "content_source_url": article.get('content_source_url', '')
                })

        response = make_response(jsonify({
            "success": True,
            "total": drafts.get('total_count', 0),
            "item_count": drafts.get('item_count', 0),
            "items": items
        }))
        response.headers['Content-Type'] = 'application/json; charset=utf-8'
        return response

    except Exception as e:
        import traceback
        print("=== API Error ===")
        print(traceback.format_exc())
        response = make_response(jsonify({"error": str(e)}))
        response.headers['Content-Type'] = 'application/json; charset=utf-8'
        return response, 500


@main.route('/api/draft/<media_id>', methods=['GET'])
def get_draft(media_id):
    """获取草稿详情"""
    appid = request.args.get('appid', '').strip()
    app_secret = request.args.get('appsecret', '').strip()

    if not appid or not app_secret:
        response = make_response(jsonify({"error": "缺少微信公众号凭证"}))
        response.headers['Content-Type'] = 'application/json; charset=utf-8'
        return response, 400

    try:
        token = get_access_token(appid, app_secret)
        detail = get_draft_detail(token, media_id)

        # 检查错误
        if detail.get('errcode') and detail.get('errcode') != 0:
            response = make_response(jsonify({"error": detail.get('errmsg', '获取失败')}))
            response.headers['Content-Type'] = 'application/json; charset=utf-8'
            return response, 404

        articles = detail.get('news_item', [])
        if not articles:
            response = make_response(jsonify({"error": "草稿不存在"}))
            response.headers['Content-Type'] = 'application/json; charset=utf-8'
            return response, 404

        article = articles[0]
        content = article.get('content', '')

        # 调试：检查content中是否有图片
        img_count = content.count('<img')
        print(f"[详情API] 内容长度: {len(content)}, 图片数量: {img_count}")

        # 替换内容中的图片URL为代理URL
        import re
        def replace_img_url(match):
            original_url = match.group(1)
            print(f"[详情API] 找到图片URL: {original_url[:80]}...")
            # 编码URL作为参数
            encoded_url = requests.utils.quote(original_url, safe='')
            return f'src="/api/content-image?appid={appid}&appsecret={app_secret}&url={encoded_url}"'

        # 只替换 data-src 为 src
        content = re.sub(r'data-src="([^"]+)"', replace_img_url, content)
        print(f"[详情API] 替换后图片数量: {content.count('<img')}")

        # 封面图通过本地接口获取
        thumb_media_id = article.get('thumb_media_id', '')
        thumb_url = f"/api/thumb/{thumb_media_id}?appid={appid}&appsecret={app_secret}"

        response = make_response(jsonify({
            "success": True,
            "media_id": media_id,
            "title": article.get('title', ''),
            "author": article.get('author', ''),
            "digest": article.get('digest', ''),
            "content": content,
            "thumb_media_id": thumb_media_id,
            "thumb_url": thumb_url,
            "url": article.get('url', ''),
            "content_source_url": article.get('content_source_url', ''),
            "show_cover_pic": article.get('show_cover_pic', 0),
            "need_open_comment": article.get('need_open_comment', 0)
        }))
        response.headers['Content-Type'] = 'application/json; charset=utf-8'
        return response

    except Exception as e:
        response = make_response(jsonify({"error": str(e)}))
        response.headers['Content-Type'] = 'application/json; charset=utf-8'
        return response, 500


@main.route('/api/draft/<media_id>', methods=['DELETE'])
def remove_draft(media_id):
    """删除草稿"""
    appid = request.args.get('appid', '').strip()
    app_secret = request.args.get('appsecret', '').strip()

    if not appid or not app_secret:
        response = make_response(jsonify({"error": "缺少微信公众号凭证"}))
        response.headers['Content-Type'] = 'application/json; charset=utf-8'
        return response, 400

    try:
        token = get_access_token(appid, app_secret)
        delete_draft(token, media_id)
        response = make_response(jsonify({"success": True, "message": "删除成功"}))
        response.headers['Content-Type'] = 'application/json; charset=utf-8'
        return response

    except Exception as e:
        response = make_response(jsonify({"error": str(e)}))
        response.headers['Content-Type'] = 'application/json; charset=utf-8'
        return response, 500


@main.route('/api/draft/count', methods=['GET'])
def draft_count():
    """获取草稿总数"""
    appid = request.args.get('appid', '').strip()
    app_secret = request.args.get('appsecret', '').strip()

    if not appid or not app_secret:
        response = make_response(jsonify({"error": "缺少微信公众号凭证"}))
        response.headers['Content-Type'] = 'application/json; charset=utf-8'
        return response, 400

    try:
        token = get_access_token(appid, app_secret)
        result = get_draft_count(token)
        response = make_response(jsonify({
            "success": True,
            "total": result.get('total_count', 0)
        }))
        response.headers['Content-Type'] = 'application/json; charset=utf-8'
        return response

    except Exception as e:
        response = make_response(jsonify({"error": str(e)}))
        response.headers['Content-Type'] = 'application/json; charset=utf-8'
        return response, 500


# ============ AI模型管理 API ============

def get_current_user_id():
    """获取当前用户ID"""
    # 从session获取
    user_id = session.get('user_id')
    if user_id:
        return user_id

    # 从请求头Authorization获取
    from flask import request as flask_request
    auth_header = flask_request.headers.get('Authorization', '')

    if auth_header.startswith('Bearer '):
        token = auth_header[7:]
        user = User.query.filter_by(auth_token=token).first()
        if user and user.token_expires_at and user.token_expires_at > datetime.utcnow():
            return user.id
    return None


@main.route('/api/models', methods=['GET'])
def get_models():
    """获取用户所有AI模型配置"""
    user_id = get_current_user_id()
    if not user_id:
        return jsonify({"error": "请先登录"}), 401

    model_type = request.args.get('type')  # 可选：text, generation, search

    from app.models import AIModel
    models = AIModel.get_all(user_id, model_type=model_type)

    return jsonify({
        "success": True,
        "models": [m.to_dict() for m in models]
    })


@main.route('/api/models', methods=['POST'])
def create_model():
    """创建AI模型配置"""
    user_id = get_current_user_id()
    if not user_id:
        return jsonify({"error": "请先登录"}), 401

    data = request.get_json() or {}
    name = data.get('name', '').strip()
    model_type = data.get('model_type', 'text').strip()  # text, generation, search
    provider = data.get('provider', '').strip()
    api_url = data.get('api_url', '').strip()
    api_key = data.get('api_key', '').strip()
    model_id = data.get('model_id', '').strip()
    is_default = data.get('is_default', False)

    # 验证model_type
    if model_type not in ['text', 'generation', 'search']:
        model_type = 'text'

    if not name or not provider or not api_url or not api_key or not model_id:
        return jsonify({"error": "缺少必要参数"}), 400

    from app.models import AIModel, db
    import base64

    # 加密存储密钥
    encrypted_key = base64.b64encode(api_key.encode()).decode()

    model = AIModel(
        user_id=user_id,
        name=name,
        model_type=model_type,
        provider=provider,
        api_url=api_url,
        api_key=encrypted_key,
        model_id=model_id,
        is_default=is_default
    )

    # 如果设为默认，先取消其他同类型的默认
    if is_default:
        AIModel.query.filter_by(user_id=user_id, model_type=model_type, is_default=True).update({'is_default': False})

    db.session.add(model)
    db.session.commit()

    return jsonify({
        "success": True,
        "model": model.to_dict()
    })


@main.route('/api/models/<int:model_id>', methods=['PUT'])
def update_model(model_id):
    """更新AI模型配置"""
    user_id = get_current_user_id()
    if not user_id:
        return jsonify({"error": "请先登录"}), 401

    from app.models import AIModel, db
    import base64

    model = AIModel.query.filter_by(id=model_id, user_id=user_id).first()
    if not model:
        return jsonify({"error": "模型不存在"}), 404

    data = request.get_json() or {}
    if 'name' in data:
        model.name = data['name'].strip()
    if 'model_type' in data:
        model.model_type = data['model_type'].strip()
    if 'provider' in data:
        model.provider = data['provider'].strip()
    if 'api_url' in data:
        model.api_url = data['api_url'].strip()
    if 'api_key' in data and data['api_key']:
        model.api_key = base64.b64encode(data['api_key'].encode()).decode()
    if 'model_id' in data:
        model.model_id = data['model_id'].strip()
    if 'is_default' in data:
        if data['is_default']:
            AIModel.query.filter_by(user_id=user_id, model_type=model.model_type, is_default=True).update({'is_default': False})
        model.is_default = data['is_default']
    if 'is_active' in data:
        model.is_active = data['is_active']

    db.session.commit()

    return jsonify({
        "success": True,
        "model": model.to_dict()
    })


@main.route('/api/models/<int:model_id>', methods=['DELETE'])
def delete_model(model_id):
    """删除AI模型配置"""
    user_id = get_current_user_id()
    if not user_id:
        return jsonify({"error": "请先登录"}), 401

    from app.models import AIModel, db

    model = AIModel.query.filter_by(id=model_id, user_id=user_id).first()
    if not model:
        return jsonify({"error": "模型不存在"}), 404

    db.session.delete(model)
    db.session.commit()

    return jsonify({
        "success": True,
        "message": "删除成功"
    })


@main.route('/api/models/<int:model_id>/set-default', methods=['POST'])
def set_default_model(model_id):
    """设为默认模型"""
    user_id = get_current_user_id()
    if not user_id:
        return jsonify({"error": "请先登录"}), 401

    from app.models import AIModel

    model = AIModel.query.filter_by(id=model_id, user_id=user_id).first()
    if not model:
        return jsonify({"error": "模型不存在"}), 404

    model.set_as_default()

    return jsonify({
        "success": True,
        "message": "已设为默认模型"
    })


@main.route('/api/models/<int:model_id>/test', methods=['POST'])
def test_model(model_id):
    """测试API模型连接"""
    user_id = get_current_user_id()
    if not user_id:
        return jsonify({"error": "请先登录"}), 401

    from app.models import AIModel

    model = AIModel.query.filter_by(id=model_id, user_id=user_id).first()
    if not model:
        return jsonify({"error": "模型不存在"}), 404

    api_url = model.api_url
    api_key = model.decrypt_key()
    model_id_str = model.model_id
    provider = model.provider
    model_type = model.model_type

    headers = {"Content-Type": "application/json"}
    if provider in ['openai', 'qwen', 'deepseek', 'zhipu']:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        # 根据模型类型选择测试方式
        if model_type == 'generation':
            # 测试图片生成模型
            from app.services.ai_models import call_image_model
            api_model = {
                'api_url': api_url,
                'api_key': api_key,
                'model_id': model_id_str,
                'provider': provider
            }
            # 使用简单的测试提示词
            test_prompt = "A cute cat sitting on a windowsill, sunny day, photorealistic"
            image = call_image_model(test_prompt, api_model, size=(512, 512))
            if image:
                # 返回图片的 base64 预览
                import base64
                from io import BytesIO
                buffered = BytesIO()
                image.save(buffered, format="PNG")
                img_base64 = base64.b64encode(buffered.getvalue()).decode()
                return jsonify({
                    "success": True,
                    "message": "图片生成成功！",
                    "model_type": "generation",
                    "image": f"data:image/png;base64,{img_base64}"
                })
            else:
                return jsonify({"success": False, "error": "图片生成失败，请检查配置"})

        elif model_type == 'search':
            # 测试搜索API
            from app.services.ai_models import call_search_api
            api_model = {
                'api_url': api_url,
                'api_key': api_key,
                'model_id': model_id_str,
                'provider': provider
            }
            results = call_search_api("人工智能", api_model, max_results=3)
            if results:
                return jsonify({
                    "success": True,
                    "message": f"搜索成功，获得 {len(results)} 条结果",
                    "model_type": "search",
                    "results": results[:3]
                })
            else:
                return jsonify({"success": False, "error": "搜索失败，请检查配置"})

        else:
            # 测试文本模型 (默认)
            if provider == 'anthropic':
                res = requests.post(
                    f"{api_url}/v1/messages",
                    headers={**headers, "x-api-key": api_key, "anthropic-version": "2023-06-01"},
                    json={"model": model_id_str, "max_tokens": 100, "messages": [{"role": "user", "content": "你好，回复'测试成功'即可"}]},
                    timeout=60
                )
                if res.status_code == 200:
                    data = res.json()
                    content = data.get("content", [{}])[0].get("text", "")
                    return jsonify({"success": True, "message": "连接成功", "model_type": "text", "response": content})
            else:
                res = requests.post(
                    f"{api_url}/v1/chat/completions",
                    headers=headers,
                    json={"model": model_id_str, "messages": [{"role": "user", "content": "你好，回复'测试成功'即可"}]},
                    timeout=60
                )

            if res.status_code == 200:
                data = res.json()
                content = ""
                if "choices" in data and data["choices"]:
                    content = data["choices"][0].get("message", {}).get("content", "")
                return jsonify({"success": True, "message": "连接成功", "model_type": "text", "response": content})
            else:
                return jsonify({"success": False, "error": f"HTTP {res.status_code}: {res.text[:200]}"})

    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@main.route('/api/generate', methods=['POST'])
def generate_article():
    """生成文章API - 支持三种AI模型的智能组合"""
    data = request.get_json() or {}

    topic = data.get('topic', '').strip()
    appid = data.get('appid', '').strip()
    app_secret = data.get('appsecret', '').strip()
    image_count = data.get('image_count', 0)  # 0表示不限
    word_count = data.get('word_count', 1000)
    model_config = data.get('model_config', {})  # 新结构：三种模型配置

    if not topic or not appid or not app_secret:
        return jsonify({"error": "缺少必要参数"}), 400

    email = get_current_user_email()

    # 限流检查
    can_use, error_msg = Usage.can_use(appid, email or '', current_app.config.get('DAILY_LIMIT', 10))
    if not can_use:
        return jsonify({"error": error_msg}), 429

    # 智能获取三种模型配置
    from app.models import AIModel
    user_id = get_current_user_id()
    
    # 决策模型配置
    decision_model = None
    decision_model_id = model_config.get('decision_model_id')
    if decision_model_id:
        model = AIModel.query.filter_by(id=decision_model_id, user_id=user_id, is_active=True).first()
        if model:
            decision_model = {
                'provider': model.provider,
                'api_url': model.api_url,
                'api_key': model.decrypt_key(),
                'model_id': model.model_id,
                'name': model.name
            }
    
    # 文本模型配置
    text_model = None
    text_model_id = model_config.get('text_model_id')
    if text_model_id:
        model = AIModel.query.filter_by(id=text_model_id, user_id=user_id, is_active=True).first()
        if model:
            text_model = {
                'provider': model.provider,
                'api_url': model.api_url,
                'api_key': model.decrypt_key(),
                'model_id': model.model_id,
                'name': model.name
            }
    
    # 图片模型配置
    image_model = None
    image_model_id = model_config.get('image_model_id')
    if image_model_id:
        model = AIModel.query.filter_by(id=image_model_id, user_id=user_id, is_active=True).first()
        if model:
            image_model = {
                'provider': model.provider,
                'api_url': model.api_url,
                'api_key': model.decrypt_key(),
                'model_id': model.model_id,
                'name': model.name
            }
    
    print(f"模型配置: 决策={decision_model is not None}, 文本={text_model is not None}, 图片={image_model is not None}")

    request_id = str(uuid.uuid4())
    temp_dir = os.path.join(current_app.root_path, '../instance/temp_images', request_id)
    os.makedirs(temp_dir, exist_ok=True)

    try:
        print(f"[AI决策生成开始] 主题: {topic}, 图片: {image_count}, 字数: {word_count}")
        print(f"使用模型: 决策={decision_model is not None}, 文本={text_model is not None}, 图片={image_model is not None}")
        
        result = generate_full_article_with_ai_decision(
            topic=topic,
            appid=appid,
            app_secret=app_secret,
            temp_dir=temp_dir,
            config=current_app.config,
            user_id=user_id,
            image_count=image_count,
            word_count=word_count,
            # 传递三种模型配置给AI决策函数
            decision_model=decision_model,
            text_model=text_model,
            image_model=image_model
        )

        if email:
            Usage.increment(appid, email)

        # 保存本地预览版本
        preview_dir = os.path.join(current_app.root_path, '../static/preview', request_id)
        os.makedirs(preview_dir, exist_ok=True)

        import shutil as sh
        for filename in os.listdir(temp_dir):
            if filename.endswith('.jpg') or filename == 'cover.png':
                sh.copy(os.path.join(temp_dir, filename), os.path.join(preview_dir, filename))

        local_preview_html = result.get('local_preview_html', result.get('final_html', ''))
        preview_html_path = os.path.join(preview_dir, 'index.html')
        with open(preview_html_path, 'w', encoding='utf-8') as f:
            f.write(local_preview_html)

        preview_url = f'/static/preview/{request_id}/index.html'
        draft_url = f'/article/{result.get("draft_media_id")}?appid={appid}&appsecret={app_secret}'

        response = make_response(jsonify({
            "success": True,
            "request_id": request_id,
            "preview_url": preview_url,
            "draft_media_id": result.get('draft_media_id'),
            "draft_url": draft_url
        }))
        response.headers['Content-Type'] = 'application/json; charset=utf-8'
        return response

    except Exception as e:
        import traceback
        traceback.print_exc()
        response = make_response(jsonify({"error": str(e)}))
        response.headers['Content-Type'] = 'application/json; charset=utf-8'
        return response, 500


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
        user_id = get_current_user_id()

        # 限流检查（邮箱+AppID双重验证）
        can_use, error_msg = Usage.can_use(appid, email or '', current_app.config.get('DAILY_LIMIT', 10))
        if not can_use:
            return jsonify({"error": error_msg}), 429

        request_id = str(uuid.uuid4())
        temp_dir = os.path.join(current_app.root_path, '../instance/temp_images', request_id)
        os.makedirs(temp_dir, exist_ok=True)

        try:
            print(f"[生成开始] 主题: {topic}")
            result = generate_full_article_with_ai_decision(
                topic=topic,
                appid=appid,
                app_secret=app_secret,
                temp_dir=temp_dir,
                config=current_app.config,
                user_id=user_id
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