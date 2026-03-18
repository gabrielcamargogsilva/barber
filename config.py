import os
from dotenv import load_dotenv
from flask_sqlalchemy import SQLAlchemy

load_dotenv(override=True)

db = SQLAlchemy()

def conectar_db(app):
    DATABASE_URL = os.getenv("DATABASE_URL")

    app.config["SQLALCHEMY_DATABASE_URI"] = DATABASE_URL
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    
    # Adicione estas opções para evitar conexões "mortas"
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "pool_pre_ping": True,  # Verifica se a conexão caiu antes de usar
        "pool_recycle": 300,    # Reinicia conexões a cada 5 minutos
        "pool_size": 5,         # Número de conexões fixas
        "max_overflow": 10      # Conexões extras permitidas em pico
    }

    db.init_app(app)