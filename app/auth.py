# -*- coding: utf-8 -*-
"""
用户认证模块 - 注册、登录、邮箱验证
"""
from flask import Blueprint, request, jsonify, session, current_app
from app.models import db, User, EmailVerification
from app.utils.email_service import email_service
import re

auth_bp = Blueprint('auth', __name__, url_prefix='/auth')


def validate_email(email):
    """验证QQ邮箱格式"""
    pattern = r'^[1-9][0-9]{4,10}@qq\.com$'
    return re.match(pattern, email) is not None


def validate_wechat_id(wechat_id):
    """验证微信公众号ID格式 (wx开头)"""
    if not wechat_id:
        return True  # 可选字段
    pattern = r'^wx[a-f0-9]{16}$'
    return re.match(pattern, wechat_id) is not None


@auth_bp.route('/send-code', methods=['POST'])
def send_code():
    """发送验证码（注册或登录时发送）"""
    data = request.get_json() or {}
    email = data.get('email', '').strip().lower()
    
    if not email or not validate_email(email):
        return jsonify({'success': False, 'error': '请输入正确的QQ邮箱'}), 400
    
    # 检查邮箱是否已注册
    existing_user = User.query.filter_by(email=email).first()
    
    # 生成验证码
    code = EmailVerification.generate_code()
    expires_at = EmailVerification.get_expiry_time(minutes=10)
    
    # 创建验证码记录
    verification = EmailVerification(
        email=email,
        code=code,
        purpose='register',
        expires_at=expires_at
    )
    db.session.add(verification)
    db.session.commit()
    
    # 发送验证码邮件
    success, msg = email_service.send_verification_code(email, code, current_app.config)
    
    if success:
        masked_email = email[:3] + '****' + email[email.index('@'):]
        return jsonify({
            'success': True, 
            'message': f'验证码已发送至 {masked_email}'
        }), 200
    else:
        return jsonify({'success': False, 'error': f'邮件发送失败: {msg}'}), 500


@auth_bp.route('/register', methods=['POST'])
def register():
    """用户注册"""
    data = request.get_json() or {}
    
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')
    confirm_password = data.get('confirm_password', '')
    wechat_appid = data.get('wechat_appid', '').strip()
    app_secret = data.get('app_secret', '').strip()
    code = data.get('code', '').strip()
    
    # 验证必填字段
    if not email:
        return jsonify({'success': False, 'error': '请输入QQ邮箱'}), 400
    if not validate_email(email):
        return jsonify({'success': False, 'error': '请输入正确的QQ邮箱格式'}), 400
    if not password:
        return jsonify({'success': False, 'error': '请输入密码'}), 400
    if len(password) < 6:
        return jsonify({'success': False, 'error': '密码至少6位'}), 400
    if password != confirm_password:
        return jsonify({'success': False, 'error': '两次密码不一致'}), 400
    
    # 检查邮箱是否已注册
    existing_user = User.query.filter_by(email=email).first()
    if existing_user and existing_user.is_verified:
        return jsonify({'success': False, 'error': '该邮箱已注册，请直接登录'}), 400
    
    # 验证验证码
    if not code:
        return jsonify({'success': False, 'error': '请输入验证码'}), 400
    
    verification = EmailVerification.query.filter_by(
        email=email, 
        code=code, 
        purpose='register'
    ).order_by(EmailVerification.created_at.desc()).first()
    
    if not verification or not verification.is_valid():
        return jsonify({'success': False, 'error': '验证码错误或已过期'}), 400
    
    # 创建用户
    if existing_user:
        user = existing_user
    else:
        user = User(email=email)
        db.session.add(user)
    
    user.set_password(password)
    user.wechat_appid = wechat_appid if wechat_appid else None
    user.app_secret = app_secret if app_secret else None
    user.is_verified = True
    
    # 标记验证码已使用
    verification.is_used = True
    db.session.commit()
    
    # 创建session
    session['user_id'] = user.id
    session['email'] = user.email
    
    return jsonify({
        'success': True,
        'message': '注册成功！',
        'user': user.to_dict()
    }), 200


@auth_bp.route('/login', methods=['POST'])
def login():
    """用户登录（邮箱+密码）"""
    data = request.get_json() or {}
    
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')
    
    if not email or not password:
        return jsonify({'success': False, 'error': '请输入邮箱和密码'}), 400
    
    if not validate_email(email):
        return jsonify({'success': False, 'error': '邮箱格式错误'}), 400
    
    user = User.query.filter_by(email=email).first()
    
    if not user:
        return jsonify({'success': False, 'error': '用户不存在，请先注册'}), 404
    
    if not user.is_verified:
        return jsonify({'success': False, 'error': '账号未验证，请先完成注册'}), 403
    
    if not user.check_password(password):
        return jsonify({'success': False, 'error': '密码错误'}), 401
    
    # 创建session
    session['user_id'] = user.id
    session['email'] = user.email
    
    return jsonify({
        'success': True,
        'message': '登录成功！',
        'user': user.to_dict()
    }), 200


@auth_bp.route('/logout', methods=['POST'])
def logout():
    """退出登录"""
    session.clear()
    return jsonify({'success': True, 'message': '已退出登录'}), 200


@auth_bp.route('/check-session', methods=['GET'])
def check_session():
    """检查登录状态（用于前端localStorage持久化）"""
    user_id = session.get('user_id')
    if not user_id:
        return jsonify({'success': False, 'logged_in': False}), 200
    
    user = User.query.get(user_id)
    if not user:
        session.clear()
        return jsonify({'success': False, 'logged_in': False}), 200
    
    return jsonify({
        'success': True,
        'logged_in': True,
        'user': user.to_dict()
    }), 200


@auth_bp.route('/profile', methods=['GET'])
def get_profile():
    """获取当前用户信息"""
    user_id = session.get('user_id')
    if not user_id:
        return jsonify({'success': False, 'error': '请先登录'}), 401
    
    user = User.query.get(user_id)
    if not user:
        session.clear()
        return jsonify({'success': False, 'error': '用户不存在'}), 404
    
    return jsonify({
        'success': True,
        'user': user.to_dict()
    }), 200


@auth_bp.route('/update', methods=['POST'])
def update_profile():
    """更新用户信息"""
    user_id = session.get('user_id')
    if not user_id:
        return jsonify({'success': False, 'error': '请先登录'}), 401
    
    user = User.query.get(user_id)
    if not user:
        session.clear()
        return jsonify({'success': False, 'error': '用户不存在'}), 404
    
    data = request.get_json() or {}
    
    # 更新密码
    old_password = data.get('old_password', '')
    new_password = data.get('new_password', '')
    if old_password and new_password:
        if not user.check_password(old_password):
            return jsonify({'success': False, 'error': '原密码错误'}), 400
        if len(new_password) < 6:
            return jsonify({'success': False, 'error': '新密码至少6位'}), 400
        user.set_password(new_password)
    
    # 更新微信配置
    wechat_appid = data.get('wechat_appid', '').strip()
    app_secret = data.get('app_secret', '').strip()
    
    if wechat_appid:
        if not validate_wechat_id(wechat_appid):
            return jsonify({'success': False, 'error': '公众号AppID格式错误'}), 400
        user.wechat_appid = wechat_appid
    
    if app_secret:
        user.app_secret = app_secret
    
    db.session.commit()
    
    return jsonify({
        'success': True,
        'message': '信息更新成功',
        'user': user.to_dict()
    }), 200
