
from routes.project_routes import project_bp
from routes.conversation_routes import conversation_bp
from routes.knowledge_routes import knowledge_bp
from routes.diagnostics_routes import diagnostics_bp
from routes.chat_routes import chat_bp


def register_routes(app):
    """Register all application route Blueprints."""

    app.register_blueprint(project_bp)
    app.register_blueprint(conversation_bp)
    app.register_blueprint(knowledge_bp)
    app.register_blueprint(diagnostics_bp)
    app.register_blueprint(chat_bp)
