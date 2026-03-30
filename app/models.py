# -*- coding: utf-8 -*-
"""
数据库模型 - User, EmailVerification
"""
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import random
import string

# 创建 db 实例（模块级别）
db = SQLAlchemy()


def get_db():
    """返回 db 实例"""
    return db


class User(db.Model):
    """用户模型"""
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    wechat_appid = db.Column(db.String(50), nullable=True)
    app_secret = db.Column(db.String(100), nullable=True)
    is_verified = db.Column(db.Boolean, default=False)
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
        return {
            'id': self.id,
            'email': self.email,
            'wechat_appid': self.wechat_appid,
            'app_secret': self.app_secret,  # 返回app_secret供前端使用
            'is_verified': self.is_verified,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }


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
    """使用记录模型（限流用）"""
    __tablename__ = 'usage_records'

    id = db.Column(db.Integer, primary_key=True)
    appid = db.Column(db.String(50), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False, index=True)
    count = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @staticmethod
    def can_use(appid, limit=10):
        """检查是否还能使用（每天限制）"""
        today = datetime.utcnow().date()
        record = Usage.query.filter_by(appid=appid, date=today).first()
        if not record:
            return True
        return record.count < limit

    @staticmethod
    def increment(appid):
        """增加使用次数"""
        today = datetime.utcnow().date()
        record = Usage.query.filter_by(appid=appid, date=today).first()
        if record:
            record.count += 1
        else:
            record = Usage(appid=appid, date=today, count=1)
            db.session.add(record)
        db.session.commit()
