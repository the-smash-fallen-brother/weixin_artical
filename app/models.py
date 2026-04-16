# -*- coding: utf-8 -*-
"""
数据库模型 - User, EmailVerification
"""
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timedelta
import random
import string
import hashlib
import secrets

# 创建 db 实例（模块级别）
db = SQLAlchemy()


def get_db():
    """返回 db 实例"""
    return db


# ============== 充值相关模型 ==============

class Package(db.Model):
    """充值套餐表"""
    __tablename__ = 'packages'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)  # 套餐名称
    description = db.Column(db.String(200), nullable=True)  # 描述
    price = db.Column(db.Float, nullable=False)  # 价格（元）
    credits = db.Column(db.Integer, nullable=False)  # 赠送积分/次数
    days = db.Column(db.Integer, nullable=False)  # 会员天数
    is_active = db.Column(db.Boolean, default=True)  # 是否启用
    sort_order = db.Column(db.Integer, default=0)  # 排序
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description,
            'price': self.price,
            'credits': self.credits,
            'days': self.days,
            'is_active': self.is_active
        }


class Payment(db.Model):
    """支付记录表"""
    __tablename__ = 'payments'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    package_id = db.Column(db.Integer, db.ForeignKey('packages.id'), nullable=True)
    order_no = db.Column(db.String(64), unique=True, nullable=False, index=True)  # 订单号
    amount = db.Column(db.Float, nullable=False)  # 支付金额
    status = db.Column(db.String(20), default='pending')  # pending, paid, expired, cancelled
    payment_method = db.Column(db.String(20), nullable=True)  # alipay, wechat, card
    card_code = db.Column(db.String(32), nullable=True)  # 充值卡密码
    paid_at = db.Column(db.DateTime, nullable=True)  # 支付时间
    expires_at = db.Column(db.DateTime, nullable=True)  # 到期时间
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'order_no': self.order_no,
            'amount': self.amount,
            'status': self.status,
            'paid_at': self.paid_at.isoformat() if self.paid_at else None,
            'expires_at': self.expires_at.isoformat() if self.expires_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }


class Membership(db.Model):
    """会员状态表（基于充值卡加密验证）"""
    __tablename__ = 'memberships'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, unique=True, index=True)
    card_code = db.Column(db.String(32), nullable=True, index=True)  # 激活的充值卡密码
    card_prefix = db.Column(db.String(10), nullable=True)  # 充值卡前缀
    card_type = db.Column(db.String(20), nullable=True)  # 充值卡类型（月卡、季卡、年卡等）
    credits = db.Column(db.Integer, default=0)  # 剩余积分/次数
    total_credits = db.Column(db.Integer, default=0)  # 累计积分
    vip_expires_at = db.Column(db.DateTime, nullable=True)  # VIP到期时间
    verify_token = db.Column(db.String(64), nullable=True, index=True)  # 加密验证token
    verify_signature = db.Column(db.String(64), nullable=True)  # 签名（用于校验）
    is_active = db.Column(db.Boolean, default=True)  # 是否激活
    activated_at = db.Column(db.DateTime, nullable=True)  # 激活时间
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @staticmethod
    def generate_card_code(prefix='VIP', length=16):
        """生成充值卡密码"""
        chars = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'  # 避免易混淆字符
        random_part = ''.join(random.choices(chars, k=length))
        return f"{prefix}-{random_part[:4]}-{random_part[4:8]}-{random_part[8:12]}-{random_part[12:]}"

    @staticmethod
    def generate_verify_token(card_code, user_id, secret_key=''):
        """生成加密验证token
        基于充值卡参数生成：
        - card_code: 充值卡密码
        - user_id: 用户ID
        - secret_key: 服务器密钥
        """
        timestamp = datetime.utcnow().strftime('%Y%m%d')
        raw = f"{card_code}:{user_id}:{secret_key}:{timestamp}"
        return hashlib.sha256(raw.encode()).hexdigest()

    @staticmethod
    def generate_signature(card_code, user_id, token, secret_key=''):
        """生成签名
        用于验证token的合法性
        """
        raw = f"{card_code}:{user_id}:{token}:{secret_key}"
        return hashlib.sha256(raw.encode()).hexdigest()

    @staticmethod
    def verify_signature(card_code, user_id, token, signature, secret_key=''):
        """验证签名"""
        expected = Membership.generate_signature(card_code, user_id, token, secret_key)
        return secrets.compare_digest(expected, signature)

    def is_vip_valid(self):
        """检查VIP是否有效"""
        if not self.is_active:
            return False
        if not self.vip_expires_at:
            return False
        return self.vip_expires_at > datetime.utcnow()

    def can_use_credits(self, count=1):
        """检查是否有足够的积分使用"""
        return self.credits >= count

    def use_credits(self, count=1):
        """使用积分"""
        if self.can_use_credits(count):
            self.credits -= count
            db.session.commit()
            return True
        return False

    def add_credits(self, count):
        """添加积分"""
        self.credits += count
        self.total_credits += count
        db.session.commit()

    def activate_card(self, card_code, card_prefix, card_type, days, credits, secret_key=''):
        """激活充值卡"""
        self.card_code = card_code
        self.card_prefix = card_prefix
        self.card_type = card_type
        self.credits = credits
        self.total_credits += credits

        # 更新VIP到期时间
        if self.vip_expires_at and self.vip_expires_at > datetime.utcnow():
            self.vip_expires_at = self.vip_expires_at + timedelta(days=days)
        else:
            self.vip_expires_at = datetime.utcnow() + timedelta(days=days)

        # 生成验证token和签名
        self.verify_token = self.generate_verify_token(card_code, self.user_id, secret_key)
        self.verify_signature = self.generate_signature(card_code, self.user_id, self.verify_token, secret_key)

        self.is_active = True
        self.activated_at = datetime.utcnow()
        db.session.commit()

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'card_prefix': self.card_prefix,
            'card_type': self.card_type,
            'credits': self.credits,
            'total_credits': self.total_credits,
            'is_vip_valid': self.is_vip_valid(),
            'vip_expires_at': self.vip_expires_at.isoformat() if self.vip_expires_at else None,
            'activated_at': self.activated_at.isoformat() if self.activated_at else None
        }


class User(db.Model):
    """用户模型"""
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    wechat_appid = db.Column(db.String(50), nullable=True)
    app_secret = db.Column(db.String(100), nullable=True)
    is_verified = db.Column(db.Boolean, default=False)
    auth_token = db.Column(db.String(64), nullable=True, index=True)  # 持久化登录token
    token_expires_at = db.Column(db.DateTime, nullable=True)  # token过期时间
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def set_password(self, password):
        """设置密码（哈希存储）"""
        from werkzeug.security import generate_password_hash
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        """验证密码"""
        from werkzeug.security import check_password_hash
        return check_password_hash(self.password_hash, password)

    def to_dict(self):
        """转换为字典"""
        result = {
            'id': self.id,
            'email': self.email,
            'wechat_appid': self.wechat_appid,
            'app_secret': self.app_secret,
            'is_verified': self.is_verified,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }
        # 添加会员状态
        membership = Membership.query.filter_by(user_id=self.id).first()
        if membership:
            result['membership'] = membership.to_dict()
        else:
            result['membership'] = None
        return result


class EmailVerification(db.Model):
    """邮箱验证码模型"""
    __tablename__ = 'email_verifications'

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), nullable=False, index=True)
    code = db.Column(db.String(6), nullable=False)
    purpose = db.Column(db.String(20), default='register')  # register, login, reset
    is_used = db.Column(db.Boolean, default=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @staticmethod
    def generate_code(length=6):
        """生成随机验证码"""
        return ''.join(random.choices(string.digits, k=length))

    @staticmethod
    def get_expiry_time(minutes=10):
        """获取过期时间"""
        from datetime import timedelta
        return datetime.utcnow() + timedelta(minutes=minutes)

    def is_valid(self):
        """检查验证码是否有效"""
        return not self.is_used and datetime.utcnow() < self.expires_at


class Usage(db.Model):
    """使用记录模型（限流用）- 邮箱+AppID双重验证"""
    __tablename__ = 'usage_records'

    id = db.Column(db.Integer, primary_key=True)
    appid = db.Column(db.String(50), nullable=False, index=True)
    email = db.Column(db.String(120), nullable=False, index=True)  # 新增：邮箱字段
    date = db.Column(db.Date, nullable=False, index=True)
    count = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @staticmethod
    def can_use(appid, email, limit=10):
        """检查是否还能使用（每天限制）- 邮箱+AppID双重验证"""
        today = datetime.utcnow().date()

        # 检查 AppID 限制
        appid_record = Usage.query.filter_by(appid=appid, date=today).first()
        if appid_record and appid_record.count >= limit:
            return False, f"该微信公众号今日使用次数已达上限（{limit}次）"

        # 检查邮箱限制（防止批量注册绕过）
        email_record = Usage.query.filter_by(email=email, date=today).first()
        if email_record and email_record.count >= limit:
            return False, f"该账号今日使用次数已达上限（{limit}次）"

        return True, None

    @staticmethod
    def increment(appid, email):
        """增加使用次数（仅在生成成功后调用）"""
        today = datetime.utcnow().date()

        # 更新 AppID 记录
        appid_record = Usage.query.filter_by(appid=appid, date=today).first()
        if appid_record:
            appid_record.count += 1
        else:
            appid_record = Usage(appid=appid, email=email, date=today, count=1)
            db.session.add(appid_record)

        # 更新邮箱记录（如果与 AppID 不在同一条记录）
        email_record = Usage.query.filter_by(email=email, date=today, appid=appid).first()
        if not email_record:
            email_record = Usage.query.filter_by(email=email, date=today).first()
            if email_record:
                email_record.count += 1
            else:
                email_record = Usage(appid=appid, email=email, date=today, count=1)
                db.session.add(email_record)

        db.session.commit()


class ConfigUpdateRecord(db.Model):
    """用户配置修改记录（用于限制修改频率）"""
    __tablename__ = 'config_update_records'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @staticmethod
    def can_update(user_id):
        """检查是否可以修改配置
        限制：每分钟不超过1次，7天内不超过3次
        """
        now = datetime.utcnow()
        one_minute_ago = now - timedelta(minutes=1)
        seven_days_ago = now - timedelta(days=7)

        # 检查最近1分钟是否有修改
        recent = ConfigUpdateRecord.query.filter(
            ConfigUpdateRecord.user_id == user_id,
            ConfigUpdateRecord.created_at >= one_minute_ago
        ).first()

        if recent:
            return False, "修改太频繁，请1分钟后再试"

        # 检查7天内修改次数
        week_records = ConfigUpdateRecord.query.filter(
            ConfigUpdateRecord.user_id == user_id,
            ConfigUpdateRecord.created_at >= seven_days_ago
        ).count()

        if week_records >= 3:
            return False, "7天内修改次数已达上限（3次），请等待"

        return True, None

    @staticmethod
    def record_update(user_id):
        """记录一次修改"""
        record = ConfigUpdateRecord(user_id=user_id)
        db.session.add(record)
        db.session.commit()


class AIModel(db.Model):
    """AI模型配置表"""
    __tablename__ = 'ai_models'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    name = db.Column(db.String(50), nullable=False)  # 模型名称，如 "Qwen2.5-7B"
    model_type = db.Column(db.String(20), nullable=False, default='text')  # 模型类型：text(文本)/generation(图片生成)/search(搜索)
    provider = db.Column(db.String(30), nullable=False)  # 提供商，如 "openai", "anthropic", "qwen"
    api_url = db.Column(db.String(200), nullable=False)  # API地址
    api_key = db.Column(db.String(256), nullable=False)  # API密钥（加密存储）
    model_id = db.Column(db.String(100), nullable=False)  # 模型ID，如 "qwen-turbo"
    is_default = db.Column(db.Boolean, default=False)  # 是否为默认模型
    is_active = db.Column(db.Boolean, default=True)  # 是否启用
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self, include_key=False):
        """转换为字典"""
        result = {
            'id': self.id,
            'name': self.name,
            'model_type': self.model_type,
            'provider': self.provider,
            'api_url': self.api_url,
            'model_id': self.model_id,
            'is_default': self.is_default,
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }
        if include_key:
            result['api_key'] = self.api_key
        else:
            result['api_key'] = None  # 不返回密钥
        return result

    @staticmethod
    def get_default(user_id, model_type='text'):
        """获取用户指定类型的默认模型"""
        model = AIModel.query.filter_by(
            user_id=user_id,
            model_type=model_type,
            is_default=True,
            is_active=True
        ).first()
        if not model:
            # 如果没有默认模型，返回该类型第一个启用的
            model = AIModel.query.filter_by(
                user_id=user_id,
                model_type=model_type,
                is_active=True
            ).first()
        return model

    @staticmethod
    def get_all(user_id, model_type=None):
        """获取用户所有模型，可按类型过滤"""
        query = AIModel.query.filter_by(user_id=user_id)
        if model_type:
            query = query.filter_by(model_type=model_type)
        return query.order_by(AIModel.is_default.desc(), AIModel.created_at.desc()).all()

    def set_as_default(self):
        """设为默认模型"""
        # 取消同类型的其他默认
        AIModel.query.filter_by(
            user_id=self.user_id,
            model_type=self.model_type,
            is_default=True
        ).update({'is_default': False})
        self.is_default = True
        db.session.commit()

    def decrypt_key(self):
        """解密密钥（用于API调用）"""
        # 简单的Base64解码（实际生产应使用更强的加密）
        import base64
        try:
            return base64.b64decode(self.api_key.encode()).decode()
        except:
            return self.api_key
