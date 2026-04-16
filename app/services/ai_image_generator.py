# -*- coding: utf-8 -*-
"""
AI 图片生成器

替代原有的爬虫图片搜索，使用配置的图片生成模型直接生成主图和内容图
"""
import os
import tempfile
from PIL import Image

from app.services.ai_models import (
    call_image_model,
    get_model_for_user
)
from app.services.wechat_api import upload_image_for_content


def generate_cover_with_ai_model(user_id, title, temp_dir, access_token):
    """
    使用AI图片生成模型生成封面主图
    **完全使用图片模型生成，不调用任何本地逻辑**
    
    参数:
        user_id: 用户ID
        title: 文章标题
        temp_dir: 临时目录
        access_token: 微信access_token
        
    返回:
        包含微信图片URL和本地路径的字典，失败返回None
    """
    print(f"🎨 使用图片模型生成封面主图: {title}")
    
    # 获取用户配置的图片生成模型
    image_model = get_model_for_user(user_id, 'generation')
    
    if not image_model:
        print("❌ 用户未配置图片生成模型，无法生成主图")
        return None  # 不调用任何本地逻辑，直接返回None
    
    # 生成封面提示词
    cover_prompt = f"""
    为文章"{title}"设计一张专业、吸引人的封面图片。
    要求：现代设计风格，简洁大方，适合微信公众号文章封面。
    图片尺寸：16:9 比例，高清质量。
    """
    
    try:
        # 直接调用图片生成模型
        image = call_image_model(cover_prompt, image_model, size=(1024, 576))  # 16:9比例
        
        if image:
            # 保存图片
            cover_path = os.path.join(temp_dir, "ai_cover.png")
            image.save(cover_path, "PNG")
            print(f"✅ 图片模型生成封面成功: {cover_path}")
            
            # AI图片生成器只负责生成图片，不上传
            # 上传逻辑由article.py统一处理，避免职责混乱
            return {
                'local_path': cover_path,
                'type': 'cover',
                'position': 0
            }
        else:
            print("❌ 图片模型返回空，主图生成失败")
            return None  # 不调用任何本地逻辑
            
    except Exception as e:
        print(f"❌ 图片模型异常: {e}")
        return None  # 不调用任何本地逻辑


def generate_content_images_with_ai_model(user_id, image_decisions, temp_dir, access_token):
    """
    使用AI图片生成模型生成内容图片
    **完全使用图片模型生成，不调用任何本地逻辑**
    
    参数:
        user_id: 用户ID
        image_decisions: 图片决策列表 [{'type': 'cover'|'content', 'prompt': '', 'position': 0}]
        temp_dir: 临时目录
        access_token: 微信access_token
        
    返回:
        [{'wx_url': '', 'position': 0, 'type': 'content'}], 失败返回空列表
    """
    print(f"🎨 使用图片模型生成 {len(image_decisions)} 张内容图片")
    
    # 获取用户配置的图片生成模型
    image_model = get_model_for_user(user_id, 'generation')
    
    if not image_model:
        print("❌ 用户未配置图片生成模型，无法生成内容图")
        return []  # 不调用任何本地逻辑
    
    generated_images = []
    
    for i, img_decision in enumerate(image_decisions):
        if img_decision.get('type') == 'cover':
            continue  # 封面已经单独处理过
            
        prompt = img_decision.get('prompt', '')
        position = img_decision.get('position', 0)
        
        if not prompt:
            print(f"⚠️ 跳过第 {i+1} 张内容图：提示词为空")
            continue
            
        try:
            # 直接调用图片生成模型
            image = call_image_model(prompt, image_model, size=(800, 600))
            
            if image:
                # 保存图片
                img_path = os.path.join(temp_dir, f"content_{i+1}.png")
                image.save(img_path, "PNG")
                print(f"✅ 图片模型生成内容图{i+1}成功: {img_path}")
                
                # 上传到微信
                wx_url = upload_image_for_content(access_token, img_path)
                print(f"✅ 内容图{i+1}已上传至微信: {wx_url[:60]}...")
                
                generated_images.append({
                    'wx_url': wx_url,
                    'position': position,
                    'type': 'content'
                })
            else:
                print(f"❌ 图片模型返回空，内容图{i+1}失败")
                
        except Exception as e:
            print(f"❌ 图片模型异常，内容图{i+1}失败: {e}")
    
    print(f"✅ 图片模型内容图生成完成: {len(generated_images)}/{len(image_decisions)} 张成功")
    return generated_images


def replace_image_generation_in_article():
    """
    在article.py中替换原有的图片生成逻辑
    这个函数不实际修改，用于标记需要修改的位置
    """
    pass


# 检查是否存在本地备用方案函数
try:
    from app.services.ai_models import generate_cover_with_ai
except ImportError:
    def generate_cover_with_ai(title, temp_dir, access_token):
        """备用本地封面生成函数"""
        print("⚠️ 本地封面生成函数不存在，返回None")
        return None