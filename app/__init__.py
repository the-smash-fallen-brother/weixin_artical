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
        # 迁移：确保 ai_models 表有 model_type 列
        migrate_ai_models_table()
        print("[OK] Database initialized")

    return app


def migrate_ai_models_table():
    """迁移 ai_models 表，添加 model_type 列（如果不存在）"""
    try:
        from sqlalchemy import inspect
        inspector = inspect(db.engine)
        columns = [col['name'] for col in inspector.get_columns('ai_models')]
        if 'model_type' not in columns:
            db.session.execute(db.text(
                "ALTER TABLE ai_models ADD COLUMN model_type VARCHAR(20) DEFAULT 'text' NOT NULL"
            ))
            db.session.commit()
            print("[Migration] Added model_type column to ai_models")
    except Exception as e:
        print(f"[Migration] Warning: {e}")
        db.session.rollback()
