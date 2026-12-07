from flask import Flask

from src.config import Config


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    from src.routes.employee import bp as employee_bp

    app.register_blueprint(employee_bp)
    return app
