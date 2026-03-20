from flask import Flask, jsonify
from flask_cors import CORS
from config import conectar_db, db, jwt, mail
from flask_migrate import Migrate
import os
from routes.user import user_bp
from routes.admin import admin_bp
from routes.master import master_bp
import models
app = Flask(__name__)

app.config["JWT_SECRET_KEY"] = os.getenv("JWT_SECRET_KEY")

CORS(app, origins=[
    "http://127.0.0.1:5500",
    "http://localhost:5500",
    "http://127.0.0.1:3000",
    "http://localhost:3000",
], supports_credentials=True)

conectar_db(app)

jwt.init_app(app)
mail.init_app(app)
migrate = Migrate(app, db)

app.register_blueprint(user_bp)
app.register_blueprint(admin_bp)
app.register_blueprint(master_bp)

@app.errorhandler(404)
def not_found(e):
    return jsonify({"erro": "Rota não encontrada."}), 404

@app.errorhandler(500)
def server_error(e):
    return jsonify({"erro": "Erro interno do servidor."}), 500

@app.route('/')
def index():
    return jsonify({"msg": "API da Barbearia SaaS ON"}), 200

if __name__ == "__main__":
    app.run(debug=True)
