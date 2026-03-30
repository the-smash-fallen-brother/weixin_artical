from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from app.config import Config
import os

# 从 models 导入 db 实例
from app.models import db


def create_app():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    app = Flask(__name__,
                template_folder=os.path.join(base_dir, 'templates'),
                static_folder=os.path.join(base_dir, 'static'))

    app.config.from_object(Config)

    db.init_app(app)

    print("项目根目录:", base_dir)
    print("模板文件夹路径:", app.template_folder)

    # 注册蓝图
    from app.routes import main
    from app.auth import auth_bp
    app.register_blueprint(main)
    app.register_blueprint(auth_bp, url_prefix='/auth')

    # 创建数据库表
    with app.app_context():
        db.create_all()
        print("[OK] Database initialized")

    return app
