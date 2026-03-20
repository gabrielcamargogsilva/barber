from flask import Blueprint, request, jsonify
from config import db, mail
from models import Cliente, Servico, Configuracao, Agendamento, UsuarioAdmin
from flask_jwt_extended import create_access_token, jwt_required, get_jwt_identity, get_jwt
from datetime import datetime, timedelta
from flask_mail import Message
from sqlalchemy.exc import IntegrityError
from utils import gerar_codigo
import logging
import re

logger = logging.getLogger(__name__)

user_bp = Blueprint('user', __name__)

EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


# ─── Cadastro ─────────────────────────────────────────────────────────────────

@user_bp.route('/cadastro', methods=['POST'])
def cadastro():
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    nome         = dados.get('nome', '').strip()
    email        = dados.get('email', '').strip().lower()
    senha        = dados.get('senha', '')
    barbearia_id = dados.get('barbearia_id')

    # Valida campos obrigatórios
    if not nome or not email or not senha:
        return jsonify({"erro": "Nome, email e senha são obrigatórios."}), 400

    if not barbearia_id:
        return jsonify({"erro": "barbearia_id é obrigatório."}), 400

    if not EMAIL_RE.match(email):
        return jsonify({"erro": "Email inválido."}), 400

    # Email único por barbearia
    from models import Barbearia
    if not Barbearia.query.get(barbearia_id):
        return jsonify({"erro": "Barbearia não encontrada."}), 404

    if Cliente.query.filter_by(email=email, barbearia_id=barbearia_id).first():
        return jsonify({"erro": "Este email já está registrado nesta barbearia."}), 400

    try:
        novo_cliente = Cliente(nome=nome, email=email, barbearia_id=barbearia_id)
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
# FIX: A rota original aceitava qualquer email sem verificação, permitindo
# que qualquer pessoa se passasse por outro usuário.
# A correção exige o id_token do Google e o valida com a biblioteca oficial.
#
# Para usar: instale google-auth  →  pip install google-auth
# Defina GOOGLE_CLIENT_ID no .env com o client ID do seu projeto no Google Cloud.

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
            logger.error("Erro ao criar usuário Google: %s", e)
            return jsonify({"erro": "Erro interno. Tente novamente."}), 500

    jwt_token = create_access_token(identity=str(cliente.id))
    return jsonify({
        "token": jwt_token,
        "nome": cliente.nome,
        "novo_usuario": not cliente.senha_hash,
    }), 200


# ─── Serviços ─────────────────────────────────────────────────────────────────

@user_bp.route('/servicos', methods=['GET'])
def listar_servicos():
    barbearia_id = request.args.get('barbearia_id', type=int)
    query = Servico.query
    if barbearia_id:
        query = query.filter_by(barbearia_id=barbearia_id)
    servicos = query.all()
    lista = [{"id": s.id, "nome": s.nome, "valor": float(s.valor)} for s in servicos]
    return jsonify(lista), 200


# ─── Info pública da barbearia ────────────────────────────────────────────────
# Rota pública — retorna nome, endereço, contato e horários para exibir ao cliente.
# Aceita ?barbearia_id=1 ou ?slug=gois-barber

@user_bp.route('/barbearia/info', methods=['GET'])
def barbearia_info():
    from models import Barbearia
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
        "id":            barbearia.id,
        "nome":          config.nome_barbearia if config and config.nome_barbearia else barbearia.nome,
        "slug":          barbearia.slug,
        "endereco":      config.endereco       if config else None,
        "contato":       config.contato        if config else None,
        "horario_inicio": config.horario_inicio.strftime('%H:%M') if config else None,
        "horario_final":  config.horario_final.strftime('%H:%M')  if config else None,
        "ativo":         barbearia.ativo,
    }), 200


# ─── Agendar ──────────────────────────────────────────────────────────────────

@user_bp.route('/agendar', methods=['POST'])
@jwt_required()
def realizar_agendamento():
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    cliente_id    = get_jwt_identity()
    barbearia_id  = get_jwt().get('barbearia_id')
    servico_id    = dados.get('servico_id')
    data_hora_str = dados.get('data_hora')

    if not data_hora_str or not servico_id:
        return jsonify({"erro": "Serviço e Data/Hora são obrigatórios."}), 400

    if not barbearia_id:
        return jsonify({"erro": "Sessão inválida. Faça login novamente."}), 401

    # Garante que o serviço pertence à barbearia do cliente
    if not Servico.query.filter_by(id=servico_id, barbearia_id=barbearia_id).first():
        return jsonify({"erro": "Serviço não encontrado."}), 404

    try:
        data_agendamento = datetime.strptime(data_hora_str, '%Y-%m-%d %H:%M')
    except ValueError:
        return jsonify({"erro": "Formato de data inválido. Use YYYY-MM-DD HH:MM"}), 400

    agora         = datetime.now()
    limite_futuro = agora + timedelta(days=30)

    if data_agendamento < agora:
        return jsonify({"erro": "Não é possível agendar uma data ou hora passada."}), 400
    if data_agendamento > limite_futuro:
        return jsonify({
            "erro": f"Você não pode agendar com mais de 30 dias de antecedência. "
                    f"O limite é {limite_futuro.strftime('%d-%m-%Y')}."
        }), 400

    # Valida horário de funcionamento usando a config DA barbearia correta
    config = Configuracao.query.filter_by(barbearia_id=barbearia_id).first()
    if config:
        hora = data_agendamento.time()
        if hora < config.horario_inicio or hora >= config.horario_final:
            return jsonify({"erro": "A barbearia está fechada neste horário."}), 400
        if config.inicio_intervalo <= hora < config.final_intervalo:
            return jsonify({"erro": "O barbeiro está no intervalo."}), 400

    # Verifica se o horário ainda está livre (checagem antes de inserir)
    conflito = Agendamento.query.filter_by(
        barbearia_id=barbearia_id,
        data_hora=data_agendamento
    ).filter(Agendamento.status.notin_(['cancelado'])).first()
    if conflito:
        return jsonify({"erro": "Este horário já foi reservado. Escolha outro."}), 409

    # Captura IntegrityError para race condition (dois clientes simultâneos)
    try:
        novo_agendamento = Agendamento(
            cliente_id=int(cliente_id),
            servico_id=servico_id,
            barbearia_id=barbearia_id,
            data_hora=data_agendamento
        )
        db.session.add(novo_agendamento)
        db.session.commit()
        return jsonify({"msg": "Agendamento realizado com sucesso."}), 201
    except IntegrityError:
        db.session.rollback()
        return jsonify({"erro": "Este horário acabou de ser reservado por outro cliente."}), 409
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao criar agendamento: %s", e)
        return jsonify({"erro": "Erro interno. Tente novamente."}), 500


# ─── Horários disponíveis ─────────────────────────────────────────────────────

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

    # Configuração da barbearia correta (não .first() global)
    config = Configuracao.query.filter_by(barbearia_id=barbearia_id).first()
    if not config:
        return jsonify({
            "erro": "A configuração da barbearia ainda não foi definida pelo administrador."
        }), 404

    duracao = timedelta(minutes=getattr(config, 'duracao_minutos', None) or 60)

    # Gera todos os slots possíveis do dia, excluindo intervalo
    horarios_possiveis = []
    atual = datetime.combine(data_escolhida, config.horario_inicio)
    fim   = datetime.combine(data_escolhida, config.horario_final)

    while atual < fim:
        hora = atual.time()
        if not (config.inicio_intervalo <= hora < config.final_intervalo):
            horarios_possiveis.append(atual)
        atual += duracao

    # Horários ocupados: apenas agendamentos ATIVOS da barbearia naquele dia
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
            "id":       a.id,
            "data_hora": a.data_hora.strftime('%d-%m-%Y %H:%M'),
            "servico":  a.servicos.nome  if a.servicos else "Sem Serviço",
            "valor":    float(a.servicos.valor) if a.servicos else 0.0,
            "status":   str(a.status),
        }
        for a in agendamentos
    ]
    return jsonify(resultado), 200


# ─── Cancelar agendamento ─────────────────────────────────────────────────────
# FIX: Método alterado de PUT para PATCH (atualização parcial de status)

@user_bp.route('/cancelar-agendamento/<int:agendamento_id>', methods=['PATCH'])
@jwt_required()
def cancelar_agendamento(agendamento_id):
    cliente_id = int(get_jwt_identity())

    agendamento = Agendamento.query.get(agendamento_id)
    if not agendamento:
        return jsonify({"erro": "Agendamento não encontrado."}), 404

    if agendamento.cliente_id != cliente_id:
        return jsonify({"erro": "Permissão negada. Este agendamento não te pertence."}), 403

    if agendamento.data_hora < datetime.now():
        return jsonify({"erro": "Não é possível cancelar um agendamento que já passou."}), 400

    try:
        agendamento.status = "cancelado"
        db.session.commit()
        return jsonify({"msg": "Agendamento cancelado com sucesso."}), 200
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao cancelar agendamento %s: %s", agendamento_id, e)
        return jsonify({"erro": "Erro interno. Tente novamente."}), 500


# ─── Perfil ───────────────────────────────────────────────────────────────────

@user_bp.route('/perfil', methods=['GET'])
@jwt_required()
def perfil():
    cliente_id = get_jwt_identity()
    cliente = Cliente.query.get(cliente_id)
    if not cliente:
        return jsonify({"erro": "Cliente não encontrado."}), 404
    return jsonify({"id": cliente.id, "nome": cliente.nome, "email": cliente.email}), 200


# ─── Recuperar senha ──────────────────────────────────────────────────────────

@user_bp.route('/recuperar-senha', methods=['POST'])
def recuperar_senha():
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    email = dados.get('email', '').strip().lower()
    if not email:
        return jsonify({"erro": "Email é obrigatório."}), 400

    usuario = (
        Cliente.query.filter_by(email=email).first() or
        UsuarioAdmin.query.filter_by(email=email).first()
    )
    if not usuario:
        # Resposta genérica para não confirmar existência de emails
        return jsonify({"msg": "Se este email estiver cadastrado, você receberá o código em breve."}), 200

    codigo = gerar_codigo()
    usuario.reset_password_code    = codigo
    usuario.reset_password_expires = datetime.now() + timedelta(minutes=15)

    try:
        db.session.commit()
        msg = Message("Código de Recuperação de Senha", recipients=[email])
        msg.body = f"Seu código de recuperação é: {codigo}. Ele expira em 15 minutos."
        mail.send(msg)
        return jsonify({"msg": "Se este email estiver cadastrado, você receberá o código em breve."}), 200
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao enviar recuperação de senha para %s: %s", email, e)
        return jsonify({"erro": "Erro ao processar solicitação. Tente novamente."}), 500


# ─── Redefinir senha ──────────────────────────────────────────────────────────

@user_bp.route('/redefinir-senha', methods=['POST'])
def redefinir_senha():
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    email      = dados.get('email', '').strip().lower()
    codigo     = dados.get('codigo', '').strip()
    nova_senha = dados.get('nova_senha', '')

    if not all([email, codigo, nova_senha]):
        return jsonify({"erro": "Email, código e nova senha são obrigatórios."}), 400

    usuario = (
        Cliente.query.filter_by(email=email).first() or
        UsuarioAdmin.query.filter_by(email=email).first()
    )
    if not usuario:
        return jsonify({"erro": "Usuário não encontrado."}), 404

    if usuario.reset_password_code != codigo:
        return jsonify({"erro": "Código inválido."}), 400

    if datetime.now() > usuario.reset_password_expires:
        return jsonify({"erro": "Código expirado."}), 400

    try:
        usuario.criptografar_senha(nova_senha)
        usuario.reset_password_code    = None
        usuario.reset_password_expires = None
        db.session.commit()
        return jsonify({"msg": "Senha redefinida com sucesso!"}), 200
    except ValueError as e:
        return jsonify({"erro": str(e)}), 400
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao redefinir senha para %s: %s", email, e)
        return jsonify({"erro": "Erro interno. Tente novamente."}), 500
