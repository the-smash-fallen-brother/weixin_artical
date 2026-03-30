"""
邮件服务模块 - QQ邮箱验证码发送
"""
import smtplib
import random
import string
from email.mime.text import MIMEText
from email.header import Header
from datetime import datetime, timedelta


class EmailService:
    """QQ邮箱服务类"""
    
    # 验证码存储 {email: {code: 'xxx', expire_time: datetime, verify_count: 0}}
    _verification_codes = {}
    
    @classmethod
    def generate_code(cls, length=6):
        """生成6位数字验证码"""
        return ''.join(random.choices(string.digits, k=length))
    
    @classmethod
    def send_verification_code(cls, email, code=None, config=None):
        """
        发送验证码邮件
        
        Args:
            email: 目标邮箱地址
            code: 验证码（可选，如果不提供则自动生成）
            config: Flask配置对象（可选）
            
        Returns:
            tuple: (success: bool, message: str)
        """
        try:
            # 从配置获取邮件设置
            if config:
                mail_server = config.get('MAIL_SERVER', 'smtp.qq.com')
                mail_port = config.get('MAIL_PORT', 465)
                mail_use_ssl = config.get('MAIL_USE_SSL', True)
                mail_username = config.get('MAIL_USERNAME')
                mail_password = config.get('MAIL_PASSWORD')
            else:
                # 如果没有传入config，尝试从flask获取
                from flask import current_app
                mail_server = current_app.config.get('MAIL_SERVER', 'smtp.qq.com')
                mail_port = current_app.config.get('MAIL_PORT', 465)
                mail_use_ssl = current_app.config.get('MAIL_USE_SSL', True)
                mail_username = current_app.config.get('MAIL_USERNAME')
                mail_password = current_app.config.get('MAIL_PASSWORD')
            
            if not mail_username or not mail_password:
                return False, "邮件服务未配置，请联系管理员"
            
            # 生成验证码（如果未提供）
            if not code:
                code = cls.generate_code()
            
            # 设置邮件内容
            subject = "公众号智作 - 邮箱验证码"
            body = f"""
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <style>
        .container {{ max-width: 500px; margin: 0 auto; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }}
        .header {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); padding: 30px; text-align: center; color: white; border-radius: 10px 10px 0 0; }}
        .content {{ background: #f8f9fa; padding: 30px; border-radius: 0 0 10px 10px; }}
        .code {{ font-size: 32px; font-weight: bold; color: #667eea; letter-spacing: 8px; text-align: center; margin: 20px 0; }}
        .tip {{ color: #666; font-size: 14px; margin-top: 20px; }}
        .footer {{ text-align: center; color: #999; font-size: 12px; margin-top: 30px; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h2>公众号智作</h2>
            <p>AI 一键生成微信公众号文章</p>
        </div>
        <div class="content">
            <p>您好！</p>
            <p>感谢您注册公众号智作，您的邮箱验证码为：</p>
            <div class="code">{code}</div>
            <p class="tip">
                验证码有效期为10分钟<br>
                请勿将验证码泄露给他人<br>
                如非本人操作，请忽略此邮件
            </p>
        </div>
        <div class="footer">
            <p>本邮件由系统自动发送，请勿直接回复</p>
        </div>
    </div>
</body>
</html>
"""
            
            # 创建邮件
            msg = MIMEText(body, 'html', 'utf-8')
            msg['From'] = mail_username  # QQ邮箱只接受邮箱地址
            msg['To'] = email
            msg['Subject'] = Header(subject, 'utf-8')
            
            # 连接SMTP服务器并发送
            if mail_use_ssl:
                with smtplib.SMTP_SSL(mail_server, mail_port) as server:
                    server.login(mail_username, mail_password)
                    server.sendmail(mail_username, [email], msg.as_string())
            else:
                with smtplib.SMTP(mail_server, mail_port) as server:
                    server.starttls()
                    server.login(mail_username, mail_password)
                    server.sendmail(mail_username, [email], msg.as_string())
            
            return True, "验证码已发送，请查收邮件"
            
        except smtplib.SMTPAuthenticationError:
            return False, "邮件服务器认证失败，请检查邮箱配置"
        except smtplib.SMTPException as e:
            return False, f"邮件发送失败: {str(e)}"
        except Exception as e:
            return False, f"发送异常: {str(e)}"
    
    @classmethod
    def verify_code(cls, email, code):
        """验证邮箱验证码"""
        if email not in cls._verification_codes:
            return False, "验证码不存在，请重新获取"
        
        record = cls._verification_codes[email]
        
        if record.get('verified'):
            return False, "该验证码已使用，请重新获取"
        
        if datetime.now() > record['expire_time']:
            del cls._verification_codes[email]
            return False, "验证码已过期，请重新获取"
        
        if record['code'] != code:
            return False, "验证码错误"
        
        record['verified'] = True
        return True, "验证码正确"
    
    @classmethod
    def is_verified(cls, email):
        """检查邮箱是否已通过验证"""
        if email not in cls._verification_codes:
            return False
        record = cls._verification_codes[email]
        return record.get('verified', False) and datetime.now() <= record['expire_time']


# 导出实例
email_service = EmailService()
