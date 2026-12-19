from flask import Flask, jsonify

from app.config import BaseConfig, load_config
from app.extensions import bcrypt, cors, db, jwt, migrate
from app.utils.errors import register_error_handlers


def create_app(config_name: str | type[BaseConfig] | None = None) -> Flask:
    app = Flask(__name__)
    load_config(app, config_name)

    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    bcrypt.init_app(app)
    cors.init_app(
        app,
        resources={
            r"/api/*": {"origins": app.config["CORS_ALLOWED_ORIGINS"]}
        },
        supports_credentials=True,
    )

    from app.routes.audit import audit_bp
    from app.routes.auth import auth_bp
    from app.routes.claims import claims_bp
    from app.routes.customers import customers_bp
    from app.routes.documents import documents_bp
    from app.routes.notifications import notifications_bp
    from app.routes.payments import payments_bp
    from app.routes.policies import policies_bp
    from app.routes.products import products_bp
    from app.routes.reports import reports_bp
    from app.routes.users import users_bp

    register_error_handlers(app)
    _register_jwt_error_handlers()
    app.register_blueprint(auth_bp)
    app.register_blueprint(audit_bp)
    app.register_blueprint(claims_bp)
    app.register_blueprint(customers_bp)
    app.register_blueprint(documents_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(policies_bp)
    app.register_blueprint(payments_bp)
    app.register_blueprint(products_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(users_bp)

    @app.get("/api/v1/health")
    def health():
        return jsonify({"status": "ok"}), 200

    return app


def _register_jwt_error_handlers() -> None:
    @jwt.unauthorized_loader
    def handle_missing_jwt(_reason: str):
        from app.utils.errors import error_response

        return error_response("unauthorized", "Authentication is required.", 401)

    @jwt.invalid_token_loader
    def handle_invalid_jwt(_reason: str):
        from app.utils.errors import error_response

        return error_response("invalid_token", "The access token is invalid.", 401)

    @jwt.expired_token_loader
    def handle_expired_jwt(_jwt_header, _jwt_payload):
        from app.utils.errors import error_response

        return error_response("expired_token", "The access token has expired.", 401)
