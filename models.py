from sqlalchemy.orm import relationship
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from config import db
from datetime import datetime



class Cliente(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(255), nullable = False)
    email = db.Column(db.String(120), nullable = False, unique = True)
    is_google = db.Column(db.Boolean, default=False)
    senha_hash = db.Column(db.String(255), nullable=True)

    agendamentos = relationship("Agendamento", back_populates="cliente")


    def criptografar_senha(self, senha):
        if not senha or len(senha) < 8:
            raise ValueError ("A senha deve conter pelo menos 8 caracteres.")
        self.senha_hash = generate_password_hash(senha)

    def checar_senha(self,senha):
        if not self.senha_hash:
            return False #Usuário tentando entrar com senha comum
        return check_password_hash(self.senha_hash,senha)
    
    def __repr__(self):
        return f'Cliente {self.nome}'

class Servico(db.Model):
    id = db.Column(db.Integer, primary_key = True)
    nome = db.Column(db.String(100), nullable = False)
    valor = db.Column(db.Numeric(10,2), nullable = False)

    agendamentos = relationship("Agendamento", back_populates="servicos")

class Agendamento(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    cliente_id = db.Column(db.Integer, db.ForeignKey('cliente.id'), nullable=False)
    servico_id = db.Column(db.Integer, db.ForeignKey('servico.id'), nullable=False)
    data_hora = db.Column(db.DateTime, nullable=False)


    cliente = relationship("Cliente", back_populates="agendamentos") 
    servicos = relationship("Servico", back_populates="agendamentos")

class Configuracao(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    horario_inicio = db.Column(db.Time, nullable=False)
    horario_final = db.Column(db.Time, nullable=False)
    inicio_intervalo = db.Column(db.Time, nullable=False)
    final_intervalo = db.Column(db.Time, nullable=False)

class UsuarioAdmin(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(255), nullable = False)
    email = db.Column(db.String(120), nullable = False, unique = True)
    senha_hash = db.Column(db.String(255), nullable=True)

    def criptografar_senha(self, senha):
        if not senha or len(senha) < 8:
            raise ValueError ("A senha deve conter pelo menos 8 caracteres.")
        self.senha_hash = generate_password_hash(senha)

    def checar_senha(self,senha):
        if not self.senha_hash:
            return False #Usuário tentando entrar com senha comum
        return check_password_hash(self.senha_hash,senha)
    
    def __repr__(self):
        return f'UsuarioAdmin {self.nome}'