import os
from dotenv import load_dotenv
load_dotenv()

# 获取项目根目录
BASE_DIR = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))

class Config:
    SECRET_KEY = os.urandom(24)
    
    # 使用绝对路径，避免 SQLite 找不到文件
    SQLALCHEMY_DATABASE_URI = f'sqlite:///{os.path.join(BASE_DIR, "instance", "app.db")}'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # 项目配置
    DAILY_LIMIT = 10
    OLLAMA_URL = "http://localhost:11434/v1/chat/completions"
    MODEL_NAME = "qwen2.5:7b-instruct"
    ENABLE_PUBLISH = True
    MAX_INSERT_IMAGES = 3
    
    # 邮件配置 (QQ邮箱SMTP)
    MAIL_SERVER = 'smtp.qq.com'
    MAIL_PORT = 465
    MAIL_USE_SSL = True
    MAIL_USE_TLS = False
    MAIL_USERNAME = os.getenv('MAIL_USERNAME', '2974788441@qq.com')  # QQ邮箱地址
    MAIL_PASSWORD = os.getenv('MAIL_PASSWORD', 'basbwhwjqfhtdeeb')  # QQ邮箱授权码
    MAIL_DEFAULT_SENDER = os.getenv('MAIL_USERNAME', '')
    
    # 验证码配置
    VERIFY_CODE_EXPIRE = 300  # 验证码有效期5分钟