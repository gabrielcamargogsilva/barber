import os
from dotenv import load_dotenv
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import JWTManager
from flask_mail import Mail
from datetime import timedelta

load_dotenv(override=True)

db = SQLAlchemy()
jwt = JWTManager()
mail = Mail()


def conectar_db(app):
    DATABASE_URL = os.getenv("DATABASE_URL")

    app.config["SQLALCHEMY_DATABASE_URI"] = DATABASE_URL
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    # Configurações do Flask-Mail
    app.config['MAIL_SERVER'] = os.getenv('MAIL_SERVER', 'smtp.gmail.com')
    app.config['MAIL_PORT'] = int(os.getenv('MAIL_PORT', 587))
    app.config['MAIL_USE_TLS'] = os.getenv('MAIL_USE_TLS', 'True') == 'True'
    app.config['MAIL_USERNAME'] = os.getenv('MAIL_USERNAME')
    app.config['MAIL_PASSWORD'] = os.getenv('MAIL_PASSWORD')
    app.config['MAIL_DEFAULT_SENDER'] = os.getenv('MAIL_DEFAULT_SENDER')
    
    # Adicione estas opções para evitar conexões "mortas"
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "pool_pre_ping": True,  # Verifica se a conexão caiu antes de usar
        "pool_recycle": 300,    # Reinicia conexões a cada 5 minutos
        "pool_size": 5,         # Número de conexões fixas
        "max_overflow": 10      # Conexões extras permitidas em pico
    }



    db.init_app(app)