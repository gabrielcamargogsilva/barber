from flask import Blueprint, request, jsonify
from config import db, mail
from models import Cliente, Servico, Configuracao, Agendamento, UsuarioAdmin, Barbearia
from flask_jwt_extended import create_access_token, jwt_required, get_jwt_identity, get_jwt
from datetime import datetime, timedelta
from flask_mail import Message
from sqlalchemy.exc import IntegrityError
from utils import gerar_codigo
import logging
import re

logger = logging.getLogger(__name__)

user_bp = Blueprint('user', __name__)

EMAIL_RE    = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
TELEFONE_RE = re.compile(r'^\+?[\d\s\(\)\-]{10,20}$')

def _normalizar_telefone(telefone: str) -> str:
    """Remove tudo que não é dígito para armazenar padronizado."""
    return re.sub(r'\D', '', telefone)


# ─── Cadastro ─────────────────────────────────────────────────────────────────

@user_bp.route('/cadastro', methods=['POST'])
def cadastro():
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    nome         = dados.get('nome', '').strip()
    email        = dados.get('email', '').strip().lower()
    senha        = dados.get('senha', '')
    telefone     = dados.get('telefone', '').strip()
    barbearia_id = dados.get('barbearia_id')

    if not nome or not email or not senha or not telefone:
        return jsonify({"erro": "Nome, email, telefone e senha são obrigatórios."}), 400

    if not barbearia_id:
        return jsonify({"erro": "barbearia_id é obrigatório."}), 400

    if not EMAIL_RE.match(email):
        return jsonify({"erro": "Email inválido."}), 400

    if not TELEFONE_RE.match(telefone):
        return jsonify({"erro": "Telefone inválido. Use o formato (11) 99999-9999."}), 400

    telefone_normalizado = _normalizar_telefone(telefone)
    if len(telefone_normalizado) < 10 or len(telefone_normalizado) > 13:
        return jsonify({"erro": "Telefone deve ter entre 10 e 13 dígitos."}), 400

    from models import Barbearia
    if not Barbearia.query.get(barbearia_id):
        return jsonify({"erro": "Barbearia não encontrada."}), 404

    if Cliente.query.filter_by(email=email, barbearia_id=barbearia_id).first():
        return jsonify({"erro": "Este email já está registrado nesta barbearia."}), 400

    if Cliente.query.filter_by(telefone=telefone_normalizado, barbearia_id=barbearia_id).first():
        return jsonify({"erro": "Este telefone já está cadastrado nesta barbearia."}), 400

    try:
        novo_cliente = Cliente(
            nome=nome,
            email=email,
            telefone=telefone_normalizado,
            barbearia_id=barbearia_id
        )
        novo_cliente.criptografar_senha(senha)
        db.session.add(novo_cliente)
        db.session.commit()
        return jsonify({"msg": "Usuário criado com sucesso!"}), 201
    except ValueError as e:
        return jsonify({"erro": str(e)}), 400
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao cadastrar cliente: %s", e)
        return jsonify({"erro": "Erro interno. Tente novamente."}), 500


# ─── Login ────────────────────────────────────────────────────────────────────

@user_bp.route('/login', methods=['POST'])
def login():
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    email = dados.get('email', '').strip().lower()
    senha = dados.get('senha', '')

    if not email or not senha:
        return jsonify({"erro": "Email e senha são obrigatórios."}), 400

    cliente = Cliente.query.filter_by(email=email).first()
    if cliente and cliente.checar_senha(senha):
        token = create_access_token(
            identity=str(cliente.id),
            additional_claims={"barbearia_id": cliente.barbearia_id}
        )
        return jsonify({"token": token, "nome": cliente.nome}), 200

    return jsonify({"erro": "Credenciais inválidas."}), 401


# ─── Login Google ─────────────────────────────────────────────────────────────

@user_bp.route('/login-google', methods=['POST'])
def login_google():
    try:
        from google.oauth2 import id_token
        from google.auth.transport import requests as google_requests
    except ImportError:
        logger.error("google-auth não instalado. Execute: pip install google-auth")
        return jsonify({"erro": "Autenticação Google indisponível no servidor."}), 503

    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    token = dados.get('id_token')
    if not token:
        return jsonify({"erro": "id_token é obrigatório."}), 400

    import os
    GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
    if not GOOGLE_CLIENT_ID:
        logger.error("GOOGLE_CLIENT_ID não definido no .env")
        return jsonify({"erro": "Configuração de autenticação Google ausente."}), 503

    try:
        info = id_token.verify_oauth2_token(
            token,
            google_requests.Request(),
            GOOGLE_CLIENT_ID
        )
    except ValueError as e:
        logger.warning("id_token Google inválido: %s", e)
        return jsonify({"erro": "Token Google inválido ou expirado."}), 401

    email = info.get('email')
    nome  = info.get('name', email)

    if not email:
        return jsonify({"erro": "Token Google não contém email."}), 400

    cliente = Cliente.query.filter_by(email=email).first()
    if not cliente:
        try:
            cliente = Cliente(nome=nome, email=email, is_google=True)
            db.session.add(cliente)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.error("Erro ao criar cliente Google: %s", e)
            return jsonify({"erro": "Erro interno."}), 500

    token_jwt = create_access_token(
        identity=str(cliente.id),
        additional_claims={"barbearia_id": cliente.barbearia_id}
    )
    return jsonify({"token": token_jwt, "nome": cliente.nome}), 200


# ─── Serviços ─────────────────────────────────────────────────────────────────

@user_bp.route('/servicos', methods=['GET'])
def listar_servicos():
    barbearia_id = request.args.get('barbearia_id', type=int)
    if not barbearia_id:
        return jsonify({"erro": "O parâmetro 'barbearia_id' é obrigatório."}), 400
    servicos = Servico.query.filter_by(barbearia_id=barbearia_id).all()
    lista = [{"id": s.id, "nome": s.nome, "valor": float(s.valor)} for s in servicos]
    return jsonify(lista), 200


# ─── Info pública da barbearia ────────────────────────────────────────────────

@user_bp.route('/barbearia/info', methods=['GET'])
def barbearia_info():
    barbearia_id = request.args.get('barbearia_id', type=int)
    slug         = request.args.get('slug', '').strip().lower()

    if barbearia_id:
        barbearia = Barbearia.query.get(barbearia_id)
    elif slug:
        barbearia = Barbearia.query.filter_by(slug=slug).first()
    else:
        return jsonify({"erro": "Informe barbearia_id ou slug."}), 400

    if not barbearia:
        return jsonify({"erro": "Barbearia não encontrada."}), 404

    config = Configuracao.query.filter_by(barbearia_id=barbearia.id).first()

    return jsonify({
        "id":             barbearia.id,
        "nome":           config.nome_barbearia if config and config.nome_barbearia else barbearia.nome,
        "slug":           barbearia.slug,
        "endereco":       config.endereco       if config else None,
        "contato":        config.contato        if config else None,
        "horario_inicio": config.horario_inicio.strftime('%H:%M') if config else None,
        "horario_final":  config.horario_final.strftime('%H:%M')  if config else None,
        "ativo":          barbearia.ativo,
    }), 200


# ─── Agendar ──────────────────────────────────────────────────────────────────

@user_bp.route('/agendar', methods=['POST'])
@jwt_required()
def realizar_agendamento():
    dados = request.get_json()
    
    # 1. Definição correta do barbearia_id
    # Priorizamos o que vem no JWT para evitar que um usuário logado na Barbearia A tente agendar na B manualmente pela URL
    barbearia_id = get_jwt().get('barbearia_id') or request.args.get('barbearia_id', type=int)
    cliente_id = get_jwt_identity()


    barbearia = Barbearia.query.get(barbearia_id)
    if not barbearia or not barbearia.ativo:
        return jsonify({"erro": "Barbearia não encontrada ou temporariamente inativa."}), 400

    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    servico_id = dados.get('servico_id')
    data_hora_str = dados.get('data_hora')

    if not data_hora_str or not servico_id:
        return jsonify({"erro": "Serviço e Data/Hora são obrigatórios."}), 400

    # 3. Validação do Serviço
    if not Servico.query.filter_by(id=servico_id, barbearia_id=barbearia_id).first():
        return jsonify({"erro": "Este serviço não pertence a esta barbearia."}), 404

    try:
        # Conversão da string para objeto datetime
        data_agendamento = datetime.strptime(data_hora_str, '%Y-%m-%d %H:%M')
    except ValueError:
        return jsonify({"erro": "Formato de data inválido. Use YYYY-MM-DD HH:MM"}), 400

    # --- LÓGICA: UM AGENDAMENTO POR DIA ---
    inicio_dia = data_agendamento.replace(hour=0, minute=0, second=0)
    fim_dia = data_agendamento.replace(hour=23, minute=59, second=59)

    ja_agendou = Agendamento.query.filter(
        Agendamento.cliente_id == cliente_id,
        Agendamento.data_hora >= inicio_dia,
        Agendamento.data_hora <= fim_dia,
        Agendamento.status != 'cancelado'
    ).first()

    if ja_agendou:
        return jsonify({"erro": f"Você já possui um agendamento para o dia {data_agendamento.strftime('%d/%m/%Y')}."}), 400

    # --- VALIDAÇÕES DE TEMPO REAL ---
    agora = datetime.now()
    
    # CORREÇÃO: Comparar com 'agora' e não com 'inicio_dia' (evita agendar horas que já passaram no mesmo dia)
    if data_agendamento < agora:
        return jsonify({"erro": "Não é possível agendar um horário que já passou."}), 400

    # CORREÇÃO: Definição da variável limite_futuro antes do uso
    limite_futuro = agora + timedelta(days=30)
    if data_agendamento > limite_futuro:
        return jsonify({"erro": f"Agendamentos permitidos apenas até {limite_futuro.strftime('%d/%m/%Y')}."}), 400

    # --- HORÁRIO DE FUNCIONAMENTO ---
    config = Configuracao.query.filter_by(barbearia_id=barbearia_id).first()
    if config:
        hora_alvo = data_agendamento.time()
        if hora_alvo < config.horario_inicio or hora_alvo >= config.horario_final:
            return jsonify({"erro": "A barbearia está fechada neste horário."}), 400
        
        if config.inicio_intervalo <= hora_alvo < config.final_intervalo:
            return jsonify({"erro": "O barbeiro está em horário de intervalo."}), 400

    # --- CONFLITO DE AGENDA (Outros clientes) ---
    conflito = Agendamento.query.filter_by(
        barbearia_id=barbearia_id,
        data_hora=data_agendamento
    ).filter(Agendamento.status != 'cancelado').first()

    if conflito:
        return jsonify({"erro": "Este horário já foi reservado por outro cliente."}), 409

    # --- SALVAMENTO NO BANCO ---
    try:
        novo_agendamento = Agendamento(
            cliente_id=int(cliente_id),
            servico_id=servico_id,
            barbearia_id=barbearia_id,
            data_hora=data_agendamento,
            status='confirmado' # ou seu status padrão
        )
        db.session.add(novo_agendamento)
        db.session.commit()
        return jsonify({"msg": "Agendamento realizado com sucesso!"}), 201
    except IntegrityError:
        db.session.rollback()
        return jsonify({"erro": "Conflito de integridade. Tente outro horário."}), 409
    except Exception as e:
        db.session.rollback()
        # Se você não tiver logger configurado, use print(e) para debug no terminal
        return jsonify({"erro": "Erro interno ao processar o agendamento."}), 500


@user_bp.route('/horarios-disponiveis', methods=['GET'])
def horarios_disponiveis():
    data_str     = request.args.get('data')
    barbearia_id = request.args.get('barbearia_id', type=int)

    if not data_str:
        return jsonify({"erro": "O parâmetro 'data' é obrigatório."}), 400
    if not barbearia_id:
        return jsonify({"erro": "O parâmetro 'barbearia_id' é obrigatório."}), 400

    try:
        data_escolhida = datetime.strptime(data_str, '%Y-%m-%d').date()
    except ValueError:
        return jsonify({"erro": "Formato de data inválido. Use YYYY-MM-DD"}), 400

    config = Configuracao.query.filter_by(barbearia_id=barbearia_id).first()
    if not config:
        return jsonify({
            "erro": "A configuração da barbearia ainda não foi definida pelo administrador."
        }), 404

    duracao = timedelta(minutes=getattr(config, 'duracao_minutos', None) or 60)

    horarios_possiveis = []
    atual = datetime.combine(data_escolhida, config.horario_inicio)
    fim   = datetime.combine(data_escolhida, config.horario_final)

    while atual < fim:
        hora = atual.time()
        if not (config.inicio_intervalo <= hora < config.final_intervalo):
            horarios_possiveis.append(atual)
        atual += duracao

    agendamentos_dia = Agendamento.query.filter(
        Agendamento.barbearia_id == barbearia_id,
        db.func.date(Agendamento.data_hora) == data_escolhida,
        Agendamento.status.notin_(['cancelado'])
    ).all()
    horas_ocupadas = {a.data_hora for a in agendamentos_dia}

    agora = datetime.now()
    horarios_livres = [
        h.strftime('%H:%M')
        for h in horarios_possiveis
        if h not in horas_ocupadas and h > agora
    ]
    return jsonify({"data": data_str, "horarios_disponiveis": horarios_livres}), 200


# ─── Meus agendamentos ────────────────────────────────────────────────────────

@user_bp.route('/meus-agendamentos', methods=['GET'])
@jwt_required()
def agendamento_usuario():
    cliente_id   = int(get_jwt_identity())
    barbearia_id = get_jwt().get('barbearia_id')
    agendamentos = (
        Agendamento.query
        .filter_by(cliente_id=cliente_id, barbearia_id=barbearia_id)
        .order_by(Agendamento.data_hora.asc())
        .all()
    )
    resultado = [
        {
            "id":        a.id,
            "data_hora": a.data_hora.strftime('%d-%m-%Y %H:%M'),
            "servico":   a.servicos.nome  if a.servicos else "Sem Serviço",
            "valor":     float(a.servicos.valor) if a.servicos else 0.0,
            "status":    str(a.status),
        }
        for a in agendamentos
    ]
    return jsonify(resultado), 200


# ─── Cancelar agendamento ─────────────────────────────────────────────────────

@user_bp.route('/cancelar-agendamento/<int:agendamento_id>', methods=['PATCH'])
@jwt_required()
def cancelar_agendamento(agendamento_id):
    cliente_id   = int(get_jwt_identity())
    barbearia_id = get_jwt().get('barbearia_id')

    agendamento = Agendamento.query.filter_by(
        id=agendamento_id,
        cliente_id=cliente_id,
        barbearia_id=barbearia_id
    ).first()

    if not agendamento:
        return jsonify({"erro": "Agendamento não encontrado."}), 404

    if agendamento.status in ('cancelado', 'concluído'):
        return jsonify({"erro": f"Não é possível cancelar um agendamento '{agendamento.status}'."}), 400

    try:
        agendamento.status = 'cancelado'
        db.session.commit()
        return jsonify({"msg": "Agendamento cancelado com sucesso."}), 200
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao cancelar agendamento %s: %s", agendamento_id, e)
        return jsonify({"erro": "Erro interno."}), 500


# ─── Recuperação de senha ─────────────────────────────────────────────────────

@user_bp.route('/recuperar-senha', methods=['POST'])
def recuperar_senha():
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    email = dados.get('email', '').strip().lower()
    if not email:
        return jsonify({"erro": "Email é obrigatório."}), 400

    cliente = Cliente.query.filter_by(email=email).first()
    if cliente:
        from datetime import timedelta
        codigo  = gerar_codigo()
        expira  = datetime.utcnow() + timedelta(minutes=15)
        cliente.reset_password_code    = codigo
        cliente.reset_password_expires = expira
        try:
            db.session.commit()
            msg = Message(
                subject="Código de recuperação de senha",
                recipients=[email],
                body=f"Seu código de recuperação é: {codigo}\nEle expira em 15 minutos."
            )
            mail.send(msg)
        except Exception as e:
            db.session.rollback()
            logger.error("Erro ao enviar email de recuperação: %s", e)

    # Resposta genérica para não revelar se o email existe
    return jsonify({"msg": "Se o e-mail existir, você receberá o código em breve."}), 200


# ─── Redefinir senha ──────────────────────────────────────────────────────────

@user_bp.route('/redefinir-senha', methods=['POST'])
def redefinir_senha():
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    email      = dados.get('email', '').strip().lower()
    codigo     = dados.get('codigo', '').strip()
    nova_senha = dados.get('nova_senha', '')

    if not email or not codigo or not nova_senha:
        return jsonify({"erro": "Email, código e nova senha são obrigatórios."}), 400

    cliente = Cliente.query.filter_by(email=email).first()
    if not cliente or cliente.reset_password_code != codigo:
        return jsonify({"erro": "Código inválido ou expirado."}), 400

    if cliente.reset_password_expires and datetime.utcnow() > cliente.reset_password_expires:
        return jsonify({"erro": "Código expirado. Solicite um novo."}), 400

    try:
        cliente.criptografar_senha(nova_senha)
        cliente.reset_password_code    = None
        cliente.reset_password_expires = None
        db.session.commit()
        return jsonify({"msg": "Senha redefinida com sucesso!"}), 200
    except ValueError as e:
        return jsonify({"erro": str(e)}), 400
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao redefinir senha: %s", e)
        return jsonify({"erro": "Erro interno."}), 500
