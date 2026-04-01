import requests
import json
import os

def safe_json_decode(response):
    """安全解析JSON响应，确保使用UTF-8编码"""
    # 先获取原始内容
    content = response.content
    # 用UTF-8解码并解析
    try:
        text = content.decode('utf-8')
    except UnicodeDecodeError:
        text = content.decode('gbk', errors='replace')
    return json.loads(text)


def get_access_token(appid, app_secret):
    url = "https://api.weixin.qq.com/cgi-bin/token"
    params = {
        "grant_type": "client_credential",
        "appid": appid,
        "secret": app_secret
    }
    res = safe_json_decode(requests.get(url, params=params))
    if "access_token" not in res:
        raise Exception(f"获取token失败: {res}")
    return res["access_token"]

def upload_image_for_content(access_token, image_path):
    url = "https://api.weixin.qq.com/cgi-bin/media/uploadimg"
    params = {"access_token": access_token}
    with open(image_path, "rb") as f:
        files = {"media": f}
        resp = requests.post(url, params=params, files=files)
        result = safe_json_decode(resp)
    if "url" not in result:
        raise Exception(f"图片上传失败: {result}")
    return result["url"]

def upload_image(access_token, image_path):
    """
    上传封面图片到微信素材库
    注意：每个请求独立上传，不共享缓存，避免多用户场景下的封面混淆
    """
    # 文件大小检查（微信封面要求 ≤2MB）
    file_size = os.path.getsize(image_path) / 1024 / 1024
    if file_size > 2:
        raise Exception(f"封面图片大小超过 2MB")
    
    # 格式检查
    ext = os.path.splitext(image_path)[1].lower()
    if ext not in ['.png', '.jpg', '.jpeg', '.bmp', '.gif']:
        raise Exception("封面图片格式不支持，请使用 png/jpg/jpeg/bmp/gif")

    url = "https://api.weixin.qq.com/cgi-bin/material/add_material"
    params = {"access_token": access_token, "type": "image"}
    with open(image_path, "rb") as f:
        files = {"media": f}
        res = safe_json_decode(requests.post(url, params=params, files=files))
    if "media_id" not in res:
        raise Exception(f"封面上传失败: {res}")

    return res["media_id"]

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
    headers = {'Content-Type': 'application/json; charset=utf-8'}
    res = safe_json_decode(requests.post(url, params={"access_token": access_token}, data=json_str, headers=headers))
    if "media_id" not in res:
        raise Exception(f"草稿创建失败: {res}")
    return res["media_id"]

def publish_article(access_token, media_id):
    url = "https://api.weixin.qq.com/cgi-bin/freepublish/submit"
    payload = {"media_id": media_id}
    json_str = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    headers = {'Content-Type': 'application/json; charset=utf-8'}
    res = safe_json_decode(requests.post(url, params={"access_token": access_token}, data=json_str, headers=headers))
    if res.get("errcode") != 0:
        raise Exception(f"发布失败: {res}")
    return res


########################################
# 草稿箱管理 API
########################################

def get_draft_count(access_token):
    """获取草稿总数"""
    url = "https://api.weixin.qq.com/cgi-bin/draft/count"
    params = {"access_token": access_token}
    res = safe_json_decode(requests.get(url, params=params))
    if res.get("errcode") and res.get("errcode") != 0:
        raise Exception(f"获取草稿数量失败: {res.get('errmsg', '未知错误')}")
    return res


def get_draft_list(access_token, offset=0, count=20):
    """获取草稿列表"""
    # count 限制在 1-20 之间
    count = max(1, min(20, count))

    url = "https://api.weixin.qq.com/cgi-bin/draft/batchget"
    params = {"access_token": access_token}
    payload = {
        "offset": offset,
        "count": count,
        "no_content": 0  # 0-返回详细内容（包括封面URL）
    }
    json_str = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    headers = {'Content-Type': 'application/json; charset=utf-8'}
    res = safe_json_decode(requests.post(url, params=params, data=json_str, headers=headers))

    # 检查错误
    if res.get("errcode") and res.get("errcode") != 0:
        raise Exception(f"获取草稿列表失败: {res.get('errmsg', '未知错误')}")

    return res


def get_material_detail(access_token, media_id):
    """获取永久素材详情（用于获取封面图URL）"""
    url = "https://api.weixin.qq.com/cgi-bin/material/get_material"
    params = {"access_token": access_token}
    payload = {"media_id": media_id}
    json_str = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    headers = {'Content-Type': 'application/json; charset=utf-8'}
    res = safe_json_decode(requests.post(url, params=params, data=json_str, headers=headers))

    if res.get("errcode") and res.get("errcode") != 0:
        return None  # 找不到时返回 None

    return res


def get_thumb_url(access_token, thumb_media_id):
    """通过 thumb_media_id 获取封面图URL"""
    if not thumb_media_id:
        return None

    try:
        url = "https://api.weixin.qq.com/cgi-bin/material/get_material"
        params = {"access_token": access_token}
        payload = {"media_id": thumb_media_id}
        json_str = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        headers = {'Content-Type': 'application/json; charset=utf-8'}
        resp = requests.post(url, params=params, data=json_str, headers=headers)

        # 尝试解析JSON响应
        content_type = resp.headers.get('Content-Type', '')
        if 'application/json' in content_type:
            data = safe_json_decode(resp)
            if data.get('url'):
                return data.get('url')
            return None
        else:
            # 返回的是图片二进制，不处理
            return None
    except json.JSONDecodeError:
        # 返回的不是JSON，返回 None
        return None
    except Exception as e:
        print(f"获取封面图URL失败: {e}")
        return None


def get_material(access_token, media_id):
    """获取永久素材"""
    return get_material_detail(access_token, media_id)


def get_material_news(access_token, media_id):
    """获取永久图文素材"""
    url = "https://api.weixin.qq.com/cgi-bin/material/get_material"
    params = {"access_token": access_token}
    payload = {"media_id": media_id}
    json_str = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    headers = {'Content-Type': 'application/json; charset=utf-8'}
    res = safe_json_decode(requests.post(url, params=params, data=json_str, headers=headers))

    if res.get("errcode") and res.get("errcode") != 0:
        return None

    return res


def get_draft_detail(access_token, media_id):
    """获取草稿详情"""
    url = "https://api.weixin.qq.com/cgi-bin/draft/get"
    params = {"access_token": access_token}
    payload = {"media_id": media_id}
    json_str = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    headers = {'Content-Type': 'application/json; charset=utf-8'}
    res = safe_json_decode(requests.post(url, params=params, data=json_str, headers=headers))

    # 错误检查（errcode 为 0 表示成功）
    if res.get("errcode") and res.get("errcode") != 0:
        raise Exception(f"获取草稿详情失败: {res.get('errmsg', '未知错误')}")

    return res


def delete_draft(access_token, media_id):
    """删除草稿"""
    url = "https://api.weixin.qq.com/cgi-bin/draft/delete"
    params = {"access_token": access_token}
    payload = {"media_id": media_id}
    json_str = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    headers = {'Content-Type': 'application/json; charset=utf-8'}
    res = safe_json_decode(requests.post(url, params=params, data=json_str, headers=headers))
    if res.get("errcode") and res.get("errcode") != 0:
        raise Exception(f"删除草稿失败: {res.get('errmsg', '未知错误')}")
    return res


def update_draft(access_token, media_id, articles):
    """更新草稿"""
    url = "https://api.weixin.qq.com/cgi-bin/draft/update"
    params = {"access_token": access_token}
    payload = {
        "media_id": media_id,
        "articles": articles
    }
    json_str = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    headers = {'Content-Type': 'application/json; charset=utf-8'}
    res = safe_json_decode(requests.post(url, params=params, data=json_str, headers=headers))
    if res.get("errcode") and res.get("errcode") != 0:
        raise Exception(f"更新草稿失败: {res.get('errmsg', '未知错误')}")
    return res


def get_draft_switch(access_token):
    """获取草稿箱开关状态"""
    url = "https://api.weixin.qq.com/cgi-bin/draft/switch"
    params = {"access_token": access_token}
    res = safe_json_decode(requests.get(url, params=params))
    return res


def set_draft_switch(access_token, status):
    """设置草稿箱开关状态"""
    url = "https://api.weixin.qq.com/cgi-bin/draft/switch"
    params = {"access_token": access_token}
    payload = {"status": status}  # 0-关闭，1-开启
    json_str = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    headers = {'Content-Type': 'application/json; charset=utf-8'}
    res = safe_json_decode(requests.post(url, params=params, data=json_str, headers=headers))
    if res.get("errcode") and res.get("errcode") != 0:
        raise Exception(f"设置草稿箱开关失败: {res.get('errmsg', '未知错误')}")
    return res