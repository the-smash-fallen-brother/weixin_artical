import requests
import json
import os

def get_access_token(appid, app_secret):
    url = "https://api.weixin.qq.com/cgi-bin/token"
    params = {
        "grant_type": "client_credential",
        "appid": appid,
        "secret": app_secret
    }
    res = requests.get(url, params=params).json()
    if "access_token" not in res:
        raise Exception(f"获取token失败: {res}")
    return res["access_token"]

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
        res = requests.post(url, params=params, files=files).json()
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
    headers = {'Content-Type': 'application/json'}
    res = requests.post(url, params={"access_token": access_token}, data=json_str, headers=headers).json()
    if "media_id" not in res:
        raise Exception(f"草稿创建失败: {res}")
    return res["media_id"]

def publish_article(access_token, media_id):
    url = "https://api.weixin.qq.com/cgi-bin/freepublish/submit"
    payload = {"media_id": media_id}
    json_str = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    headers = {'Content-Type': 'application/json'}
    res = requests.post(url, params={"access_token": access_token}, data=json_str, headers=headers).json()
    if res.get("errcode") != 0:
        raise Exception(f"发布失败: {res}")
    return res