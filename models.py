from sqlalchemy.orm import relationship
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from config import db


# ─── Mixin de senha ───────────────────────────────────────────────────────────
# Compartilhado entre Cliente, UsuarioAdmin e AdminMaster para evitar duplicação.

class SenhaMixin:
    senha_hash             = db.Column(db.String(255), nullable=True)
    reset_password_code    = db.Column(db.String(6),   nullable=True)
    reset_password_expires = db.Column(db.DateTime,    nullable=True)

    def criptografar_senha(self, senha):
        if not senha or len(senha) < 8:
            raise ValueError("A senha deve conter pelo menos 8 caracteres.")
        self.senha_hash = generate_password_hash(senha)

    def checar_senha(self, senha):
        if not self.senha_hash:
            return False
        return check_password_hash(self.senha_hash, senha)


# ─── Plano ────────────────────────────────────────────────────────────────────
# Define o que cada barbearia pode acessar no sistema.
# As permissões são verificadas nas rotas antes de retornar dados.
#
# Funcionalidades por plano:
#
#   FREE
#     - Até 30 agendamentos/mês
#     - Ver agendamentos do dia
#     - Cancelar agendamentos
#     - Gerenciar 1 serviço
#
#   BASIC
#     - Agendamentos ilimitados
#     - Ver todos os agendamentos (histórico)
#     - Cancelar e mudar status de agendamentos
#     - Gerenciar serviços (ilimitado)
#     - Configurar horários da barbearia
#
#   PREMIUM
#     - Tudo do BASIC +
#     - Dashboard de faturamento (total, por período)
#     - Métricas de novos clientes
#     - Taxa de conclusão de agendamentos
#     - Relatório de serviços mais populares
#     - Histórico completo de clientes

# Planos disponíveis: basic, premium, plus
# basic   — agendamentos ilimitados, histórico completo, sem dashboard
# premium — tudo do basic + dashboard de faturamento e métricas
# plus    — tudo do premium (plano máximo, para expansão futura)
PLANOS = {
    'basic': {
        'nome':                  'Basic',
        'limite_agendamentos':   None,
        'limite_servicos':       None,
        'historico_agendamentos': True,
        'dashboard_faturamento': False,
        'dashboard_clientes':    False,
        'dashboard_metricas':    False,
        'relatorio_servicos':    False,
    },
    'premium': {
        'nome':                  'Premium',
        'limite_agendamentos':   None,
        'limite_servicos':       None,
        'historico_agendamentos': True,
        'dashboard_faturamento': True,
        'dashboard_clientes':    True,
        'dashboard_metricas':    True,
        'relatorio_servicos':    True,
    },
    'plus': {
        'nome':                  'Plus',
        'limite_agendamentos':   None,
        'limite_servicos':       None,
        'historico_agendamentos': True,
        'dashboard_faturamento': True,
        'dashboard_clientes':    True,
        'dashboard_metricas':    True,
        'relatorio_servicos':    True,
    },
}


class Plano(db.Model):
    """
    Definição dos planos disponíveis no sistema.
    Criados pelo AdminMaster via painel ou seed inicial.
    """
    __tablename__ = 'plano'

    id    = db.Column(db.Integer, primary_key=True)
    slug  = db.Column(db.String(50), nullable=False, unique=True)  # 'basic', 'premium', 'plus'
    nome  = db.Column(db.String(100), nullable=False)              # 'Free', 'Basic', 'Premium'
    preco = db.Column(db.Numeric(10, 2), nullable=False, default=0) # Preço mensal em R$
    ativo = db.Column(db.Boolean, default=True, nullable=False)

    # Limites e permissões
    limite_agendamentos_mes  = db.Column(db.Integer,  nullable=True)   # None = ilimitado
    limite_servicos          = db.Column(db.Integer,  nullable=True)   # None = ilimitado
    historico_agendamentos   = db.Column(db.Boolean,  default=False, nullable=False)
    dashboard_faturamento    = db.Column(db.Boolean,  default=False, nullable=False)
    dashboard_clientes       = db.Column(db.Boolean,  default=False, nullable=False)
    dashboard_metricas       = db.Column(db.Boolean,  default=False, nullable=False)
    relatorio_servicos       = db.Column(db.Boolean,  default=False, nullable=False)

    barbearias = relationship("Barbearia", back_populates="plano")

    def to_dict(self):
        return {
            "id":    self.id,
            "slug":  self.slug,
            "nome":  self.nome,
            "preco": float(self.preco),
            "permissoes": {
                "limite_agendamentos_mes": self.limite_agendamentos_mes,
                "limite_servicos":         self.limite_servicos,
                "historico_agendamentos":  self.historico_agendamentos,
                "dashboard_faturamento":   self.dashboard_faturamento,
                "dashboard_clientes":      self.dashboard_clientes,
                "dashboard_metricas":      self.dashboard_metricas,
                "relatorio_servicos":      self.relatorio_servicos,
            }
        }

    def __repr__(self):
        return f'<Plano {self.slug}>'


# ─── AdminMaster ──────────────────────────────────────────────────────────────
# Dono do sistema SaaS. Visibilidade e controle sobre todas as barbearias.
# Pode: criar/desativar barbearias, criar admins, trocar planos.

class AdminMaster(SenhaMixin, db.Model):
    __tablename__ = 'admin_master'

    id    = db.Column(db.Integer, primary_key=True)
    nome  = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String(120), nullable=False, unique=True)

    def __repr__(self):
        return f'<AdminMaster {self.email}>'


# ─── Barbearia ────────────────────────────────────────────────────────────────
# Cada barbearia é um tenant independente. Todos os dados operacionais
# referenciam barbearia_id — dados de tenants diferentes nunca se cruzam.

class Barbearia(db.Model):
    __tablename__ = 'barbearia'

    id        = db.Column(db.Integer, primary_key=True)
    nome      = db.Column(db.String(255), nullable=False)
    slug      = db.Column(db.String(100), nullable=False, unique=True)  # ex: "gois-barber"
    ativo     = db.Column(db.Boolean,  default=True,  nullable=False)
    plano_id  = db.Column(db.Integer,  db.ForeignKey('plano.id'), nullable=False)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    plano        = relationship("Plano",        back_populates="barbearias")
    admins       = relationship("UsuarioAdmin", back_populates="barbearia", cascade="all, delete-orphan")
    clientes     = relationship("Cliente",      back_populates="barbearia", cascade="all, delete-orphan")
    servicos     = relationship("Servico",      back_populates="barbearia", cascade="all, delete-orphan")
    agendamentos = relationship("Agendamento",  back_populates="barbearia", cascade="all, delete-orphan")
    configuracao = relationship("Configuracao", back_populates="barbearia", uselist=False, cascade="all, delete-orphan")

    def tem_permissao(self, feature: str) -> bool:
        """Verifica se o plano atual libera determinada feature."""
        if not self.plano:
            return False
        return bool(getattr(self.plano, feature, False))

    def __repr__(self):
        return f'<Barbearia {self.slug} plano={self.plano_id}>'


# ─── UsuarioAdmin ─────────────────────────────────────────────────────────────
# Admin de UMA barbearia. O JWT inclui barbearia_id para que todas as rotas
# filtrem automaticamente os dados pelo tenant correto.

class UsuarioAdmin(SenhaMixin, db.Model):
    __tablename__ = 'usuario_admin'

    id           = db.Column(db.Integer, primary_key=True)
    nome         = db.Column(db.String(255), nullable=False)
    email        = db.Column(db.String(120), nullable=False, unique=True)
    barbearia_id = db.Column(db.Integer, db.ForeignKey('barbearia.id'), nullable=False)

    barbearia = relationship("Barbearia", back_populates="admins")

    def __repr__(self):
        return f'<UsuarioAdmin {self.email} barbearia={self.barbearia_id}>'


# ─── Cliente ──────────────────────────────────────────────────────────────────
# O mesmo email pode ser cliente em barbearias diferentes (UniqueConstraint
# composto garante isso sem bloquear).

class Cliente(SenhaMixin, db.Model):
    __tablename__ = 'cliente'

    id           = db.Column(db.Integer, primary_key=True)
    nome         = db.Column(db.String(255), nullable=False)
    email        = db.Column(db.String(120), nullable=False)
    is_google    = db.Column(db.Boolean, default=False)
    telefone     = db.Column(db.String(20), nullable=True)
    barbearia_id = db.Column(db.Integer, db.ForeignKey('barbearia.id'), nullable=False)

    barbearia    = relationship("Barbearia",   back_populates="clientes")
    agendamentos = relationship("Agendamento", back_populates="cliente")

    __table_args__ = (
        db.UniqueConstraint('email', 'barbearia_id', name='uq_cliente_email_barbearia'),
    )

    def __repr__(self):
        return f'<Cliente {self.nome} barbearia={self.barbearia_id}>'


# ─── Servico ──────────────────────────────────────────────────────────────────

class Servico(db.Model):
    __tablename__ = 'servico'

    id           = db.Column(db.Integer, primary_key=True)
    nome         = db.Column(db.String(100), nullable=False)
    valor        = db.Column(db.Numeric(10, 2), nullable=False)
    barbearia_id = db.Column(db.Integer, db.ForeignKey('barbearia.id'), nullable=False)

    barbearia    = relationship("Barbearia",   back_populates="servicos")
    agendamentos = relationship("Agendamento", back_populates="servicos")

    def __repr__(self):
        return f'<Servico {self.nome} barbearia={self.barbearia_id}>'


# ─── Agendamento ──────────────────────────────────────────────────────────────

class Agendamento(db.Model):
    __tablename__ = 'agendamento'

    id           = db.Column(db.Integer, primary_key=True)
    cliente_id   = db.Column(db.Integer, db.ForeignKey('cliente.id'),   nullable=False)
    servico_id   = db.Column(db.Integer, db.ForeignKey('servico.id'),   nullable=False)
    barbearia_id = db.Column(db.Integer, db.ForeignKey('barbearia.id'), nullable=False)
    data_hora    = db.Column(db.DateTime, nullable=False)
    status       = db.Column(
        db.Enum('confirmado', 'pendente', 'cancelado', 'concluído', name='agendamento_status'),
        nullable=False,
        default='pendente'
    )

    barbearia = relationship("Barbearia",  back_populates="agendamentos")
    cliente   = relationship("Cliente",    back_populates="agendamentos")
    servicos  = relationship("Servico",    back_populates="agendamentos")

    # Horário único por barbearia — race condition resolvida no nível do banco
    __table_args__ = (
        db.UniqueConstraint('barbearia_id', 'data_hora', name='uq_agendamento_barbearia_horario'),
    )

    def __repr__(self):
        return f'<Agendamento {self.id} barbearia={self.barbearia_id} {self.data_hora}>'


# ─── Configuracao ─────────────────────────────────────────────────────────────
# Uma configuração por barbearia (unique=True no barbearia_id).

class Configuracao(db.Model):
    __tablename__ = 'configuracao'

    id               = db.Column(db.Integer, primary_key=True)
    barbearia_id     = db.Column(db.Integer, db.ForeignKey('barbearia.id'), nullable=False, unique=True)
    nome_barbearia   = db.Column(db.String(255), nullable=True)
    endereco         = db.Column(db.String(255), nullable=True)
    contato          = db.Column(db.String(50),  nullable=True)
    horario_inicio   = db.Column(db.Time, nullable=False)
    horario_final    = db.Column(db.Time, nullable=False)
    inicio_intervalo = db.Column(db.Time, nullable=False)
    final_intervalo  = db.Column(db.Time, nullable=False)
    duracao_minutos  = db.Column(db.Integer, default=60, nullable=False)  # slots de agendamento
    # URL pública de agendamento exibida no painel do admin.
    # Gerada automaticamente com base no slug da barbearia,
    # mas pode ser sobrescrita manualmente se necessário.
    url_agendamento  = db.Column(db.String(500), nullable=True)

    barbearia = relationship("Barbearia", back_populates="configuracao")

    def __repr__(self):
        return f'<Configuracao barbearia={self.barbearia_id}>'
