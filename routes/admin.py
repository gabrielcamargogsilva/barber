from flask import Blueprint, request, jsonify
from config import db
from models import Cliente, Servico, Configuracao, Agendamento, UsuarioAdmin, Barbearia
from flask_jwt_extended import (
    create_access_token, jwt_required,
    get_jwt_identity, verify_jwt_in_request, get_jwt
)
from datetime import datetime
from functools import wraps
from sqlalchemy.exc import IntegrityError
import logging
import re

logger = logging.getLogger(__name__)

admin_bp = Blueprint('admin', __name__)

EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
STATUS_VALIDOS = {"confirmado", "pendente", "cancelado", "concluído"}


# ─── Decorators ───────────────────────────────────────────────────────────────

def admin_required(fn):
    """Verifica claim is_admin no JWT."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        verify_jwt_in_request()
        claims = get_jwt()
        if not claims.get('is_admin'):
            return jsonify({"erro": "Acesso negado."}), 403
        return fn(*args, **kwargs)
    return wrapper


def plano_required(feature: str):
    """
    Verifica se o plano da barbearia libera a feature solicitada.
    Deve ser usado depois de @admin_required.
    """
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            claims = get_jwt()
            barbearia_id = claims.get('barbearia_id')
            barbearia = Barbearia.query.get(barbearia_id)
            if not barbearia or not barbearia.tem_permissao(feature):
                return jsonify({
                    "erro": "Seu plano não inclui esta funcionalidade.",
                    "feature": feature,
                    "upgrade_url": "/planos"
                }), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def get_barbearia_id():
    """Extrai barbearia_id do JWT do admin logado."""
    return get_jwt().get('barbearia_id')


# ─── Login de admin ───────────────────────────────────────────────────────────

@admin_bp.route('/login-admin', methods=['POST'])
def login_admin():
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    email = dados.get('email', '').strip().lower()
    senha = dados.get('senha', '')

    if not email or not senha:
        return jsonify({"erro": "Email e senha são obrigatórios."}), 400

    admin = UsuarioAdmin.query.filter_by(email=email).first()
    if admin and admin.checar_senha(senha):
        token = create_access_token(
            identity=str(admin.id),
            additional_claims={
                "is_admin": True,
                "barbearia_id": admin.barbearia_id
            }
        )
        return jsonify({
            "token": token,
            "nome": admin.nome,
            "barbearia_id": admin.barbearia_id,
            "plano": admin.barbearia.plano.slug if admin.barbearia and admin.barbearia.plano else None
        }), 200

    return jsonify({"erro": "Credenciais inválidas."}), 401


# ─── Configuração ─────────────────────────────────────────────────────────────

@admin_bp.route('/admin/configuracao', methods=['GET', 'PUT'])
@admin_required
def admin_configuracao():
    barbearia_id = get_barbearia_id()
    barbearia = Barbearia.query.get(barbearia_id)

    if request.method == 'GET':
        config = Configuracao.query.filter_by(barbearia_id=barbearia_id).first()
        if not config:
            return jsonify({"erro": "Configuração não encontrada."}), 404
        return jsonify({
            "nome_barbearia":   config.nome_barbearia,
            "endereco":         config.endereco,
            "contato":          config.contato,
            "horario_inicio":   config.horario_inicio.strftime('%H:%M'),
            "horario_final":    config.horario_final.strftime('%H:%M'),
            "inicio_intervalo": config.inicio_intervalo.strftime('%H:%M'),
            "final_intervalo":  config.final_intervalo.strftime('%H:%M'),
            "duracao_minutos":  config.duracao_minutos,
            "slug":             barbearia.slug if barbearia else None,
        }), 200

    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    try:
        if 'slug' in dados:
            slug = dados['slug'].strip().lower()

        if not slug:
            return jsonify({"erro": "Slug não pode ser vazio."}), 400

        slug_em_uso = Barbearia.query.filter(
            Barbearia.slug == slug,
            Barbearia.id != barbearia.id
        ).first()

        if slug_em_uso:
            return jsonify({"erro" : "Slug em uso"}), 400

        barbearia.slug = slug

        config = Configuracao.query.filter_by(barbearia_id=barbearia_id).first()

        if not config:
            config = Configuracao(barbearia_id=barbearia_id)
            db.session.add(config)

        if 'nome_barbearia'   in dados: config.nome_barbearia   = dados['nome_barbearia']
        if 'endereco'         in dados: config.endereco         = dados['endereco']
        if 'contato'          in dados: config.contato          = dados['contato']
        if 'duracao_minutos'  in dados: config.duracao_minutos  = int(dados['duracao_minutos'])
        if 'horario_inicio'   in dados: config.horario_inicio   = datetime.strptime(dados['horario_inicio'],   '%H:%M').time()
        if 'horario_final'    in dados: config.horario_final    = datetime.strptime(dados['horario_final'],    '%H:%M').time()
        if 'inicio_intervalo' in dados: config.inicio_intervalo = datetime.strptime(dados['inicio_intervalo'], '%H:%M').time()
        if 'final_intervalo'  in dados: config.final_intervalo  = datetime.strptime(dados['final_intervalo'],  '%H:%M').time()

        db.session.commit()
        return jsonify({"msg": "Configurações atualizadas com sucesso!"}), 200
    except ValueError as e:
        db.session.rollback()
        return jsonify({"erro": f"Formato inválido: {e}"}), 400
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao salvar configuração: %s", e)
        return jsonify({"erro": "Erro interno."}), 500


# ─── Agendamentos ─────────────────────────────────────────────────────────────

@admin_bp.route('/admin/agendamentos', methods=['GET'])
@admin_required
def admin_agendamentos():
    barbearia_id = get_barbearia_id()
    claims       = get_jwt()
    barbearia    = Barbearia.query.get(barbearia_id)

    # Plano FREE: só mostra agendamentos de hoje
    # Planos BASIC/PREMIUM: histórico completo
    query = Agendamento.query.filter_by(barbearia_id=barbearia_id)

    if not barbearia.tem_permissao('historico_agendamentos'):
        hoje = datetime.now().date()
        query = query.filter(db.func.date(Agendamento.data_hora) == hoje)

    agendamentos = query.order_by(Agendamento.data_hora.asc()).all()

    return jsonify([{
        "id":       a.id,
        "cliente":  a.cliente.nome  if a.cliente  else "Desconhecido",
        "email":    a.cliente.email if a.cliente  else "-",
        "data_hora": a.data_hora.strftime('%d-%m-%Y %H:%M'),
        "servico":  a.servicos.nome  if a.servicos else "Sem Serviço",
        "valor":    float(a.servicos.valor) if a.servicos else 0.0,
        "status":   str(a.status),
    } for a in agendamentos]), 200


# ─── Faturamento — PREMIUM ────────────────────────────────────────────────────

@admin_bp.route('/admin/faturamento', methods=['GET'])
@admin_required
@plano_required('dashboard_faturamento')
def admin_faturamento():
    barbearia_id = get_barbearia_id()

    agendamentos = Agendamento.query.filter(
        Agendamento.barbearia_id == barbearia_id,
        Agendamento.status.in_(['confirmado', 'concluído'])
    ).all()

    total = sum(float(a.servicos.valor) for a in agendamentos if a.servicos)

    # Faturamento por mês (últimos 6 meses)
    from collections import defaultdict
    por_mes = defaultdict(float)
    for a in agendamentos:
        chave = a.data_hora.strftime('%Y-%m')
        por_mes[chave] += float(a.servicos.valor) if a.servicos else 0
    faturamento_mensal = [{"mes": k, "total": v} for k, v in sorted(por_mes.items())[-6:]]

    return jsonify({
        "total_faturado":         total,
        "quantidade_agendamentos": len(agendamentos),
        "faturamento_mensal":     faturamento_mensal,
    }), 200


# ─── Métricas de clientes — PREMIUM ──────────────────────────────────────────

@admin_bp.route('/admin/metricas/clientes', methods=['GET'])
@admin_required
@plano_required('dashboard_clientes')
def admin_metricas_clientes():
    barbearia_id = get_barbearia_id()

    total_clientes = Cliente.query.filter_by(barbearia_id=barbearia_id).count()

    # Novos clientes nos últimos 30 dias (via primeiro agendamento)
    from datetime import timedelta
    trinta_dias_atras = datetime.now() - timedelta(days=30)
    novos = db.session.query(db.func.count(db.func.distinct(Agendamento.cliente_id)))\
        .filter(
            Agendamento.barbearia_id == barbearia_id,
            Agendamento.data_hora >= trinta_dias_atras
        ).scalar()

    return jsonify({
        "total_clientes":          total_clientes,
        "novos_ultimos_30_dias":   novos or 0,
    }), 200


# ─── Métricas gerais — PREMIUM ────────────────────────────────────────────────

@admin_bp.route('/admin/metricas', methods=['GET'])
@admin_required
@plano_required('dashboard_metricas')
def admin_metricas():
    barbearia_id = get_barbearia_id()

    agendamentos = Agendamento.query.filter_by(barbearia_id=barbearia_id).all()
    total        = len(agendamentos)
    concluidos   = sum(1 for a in agendamentos if a.status == 'concluído')
    cancelados   = sum(1 for a in agendamentos if a.status == 'cancelado')
    taxa_conclusao = round(concluidos / total * 100, 1) if total else 0

    # Agendamentos de hoje
    hoje  = datetime.now().date()
    hoje_count = sum(1 for a in agendamentos if a.data_hora.date() == hoje)

    return jsonify({
        "total_agendamentos":  total,
        "concluidos":          concluidos,
        "cancelados":          cancelados,
        "taxa_conclusao":      taxa_conclusao,
        "agendamentos_hoje":   hoje_count,
    }), 200


# ─── Relatório de serviços — PREMIUM ─────────────────────────────────────────

@admin_bp.route('/admin/metricas/servicos', methods=['GET'])
@admin_required
@plano_required('relatorio_servicos')
def admin_relatorio_servicos():
    barbearia_id = get_barbearia_id()

    from collections import Counter
    agendamentos = Agendamento.query.filter(
        Agendamento.barbearia_id == barbearia_id,
        Agendamento.status.in_(['confirmado', 'concluído'])
    ).all()

    contagem = Counter(a.servicos.nome for a in agendamentos if a.servicos)
    ranking  = [{"servico": nome, "total": qtd} for nome, qtd in contagem.most_common()]

    return jsonify({"ranking_servicos": ranking}), 200


# ─── Serviços ─────────────────────────────────────────────────────────────────

@admin_bp.route('/admin/servicos', methods=['GET', 'POST'])
@admin_required
def admin_servicos():
    barbearia_id = get_barbearia_id()

    if request.method == 'GET':
        servicos = Servico.query.filter_by(barbearia_id=barbearia_id).all()
        return jsonify([
            {"id": s.id, "nome": s.nome, "valor": float(s.valor)}
            for s in servicos
        ]), 200

    # POST — criar serviço
    barbearia    = Barbearia.query.get(barbearia_id)
    dados        = request.get_json()

    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    nome  = dados.get('nome', '').strip()
    valor = dados.get('valor')

    if not nome:
        return jsonify({"erro": "Nome do serviço é obrigatório."}), 400

    # Verifica limite de serviços do plano
    if barbearia.plano and barbearia.plano.limite_servicos is not None:
        total_atual = Servico.query.filter_by(barbearia_id=barbearia_id).count()
        if total_atual >= barbearia.plano.limite_servicos:
            return jsonify({
                "erro": f"Seu plano permite no máximo {barbearia.plano.limite_servicos} serviço(s).",
                "upgrade_url": "/planos"
            }), 403

    try:
        valor = float(valor)
        if valor <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"erro": "Valor deve ser um número positivo."}), 400

    try:
        servico = Servico(nome=nome, valor=valor, barbearia_id=barbearia_id)
        db.session.add(servico)
        db.session.commit()
        return jsonify({"msg": "Serviço criado!", "id": servico.id}), 201
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao criar serviço: %s", e)
        return jsonify({"erro": "Erro interno."}), 500


@admin_bp.route('/admin/servicos/<int:id>', methods=['PUT', 'DELETE'])
@admin_required
def admin_gerenciar_servico(id):
    barbearia_id = get_barbearia_id()
    servico = Servico.query.filter_by(id=id, barbearia_id=barbearia_id).first()
    if not servico:
        return jsonify({"erro": "Serviço não encontrado."}), 404

    if request.method == 'DELETE':
        try:
            db.session.delete(servico)
            db.session.commit()
            return jsonify({"msg": "Serviço removido."}), 200
        except Exception as e:
            db.session.rollback()
            logger.error("Erro ao deletar serviço %s: %s", id, e)
            return jsonify({"erro": "Erro interno."}), 500

    dados = request.get_json() or {}
    try:
        if 'nome' in dados:
            nome = dados['nome'].strip()
            if not nome:
                return jsonify({"erro": "Nome não pode ser vazio."}), 400
            servico.nome = nome
        if 'valor' in dados:
            valor = float(dados['valor'])
            if valor <= 0:
                return jsonify({"erro": "Valor deve ser positivo."}), 400
            servico.valor = valor
        db.session.commit()
        return jsonify({"msg": "Serviço atualizado!"}), 200
    except (TypeError, ValueError):
        return jsonify({"erro": "Valor inválido."}), 400
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao editar serviço %s: %s", id, e)
        return jsonify({"erro": "Erro interno."}), 500


# ─── Usuários da barbearia ────────────────────────────────────────────────────

@admin_bp.route('/admin/usuario', methods=['GET'])
@admin_required
def admin_listar_usuarios():
    barbearia_id = get_barbearia_id()
    usuarios = Cliente.query.filter_by(barbearia_id=barbearia_id).all()
    return jsonify([
        {"id": u.id, "nome": u.nome, "email": u.email}
        for u in usuarios
    ]), 200


# ─── Cancelar agendamento ─────────────────────────────────────────────────────

@admin_bp.route('/admin/cancelar-agendamento', methods=['PATCH'])
@admin_required
def cancelar_agendamento_admin():
    barbearia_id = get_barbearia_id()
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    agendamento_id = dados.get('agendamento_id')
    if not agendamento_id:
        return jsonify({"erro": "ID do agendamento é obrigatório."}), 400

    agendamento = Agendamento.query.filter_by(id=agendamento_id, barbearia_id=barbearia_id).first()
    if not agendamento:
        return jsonify({"erro": "Agendamento não encontrado."}), 404

    try:
        agendamento.status = "cancelado"
        db.session.commit()
        return jsonify({"msg": "Agendamento cancelado!"}), 200
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao cancelar agendamento %s: %s", agendamento_id, e)
        return jsonify({"erro": "Erro interno."}), 500


# ─── Mudar status ─────────────────────────────────────────────────────────────

@admin_bp.route('/admin/mudar-status', methods=['PATCH'])
@admin_required
def admin_mudar_status():
    barbearia_id = get_barbearia_id()
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    agendamento_id = dados.get('agendamento_id')
    novo_status    = dados.get('status')

    if not agendamento_id or not novo_status:
        return jsonify({"erro": "ID e novo status são obrigatórios."}), 400

    if novo_status not in STATUS_VALIDOS:
        return jsonify({"erro": f"Status inválido. Use: {', '.join(STATUS_VALIDOS)}"}), 400

    agendamento = Agendamento.query.filter_by(id=agendamento_id, barbearia_id=barbearia_id).first()
    if not agendamento:
        return jsonify({"erro": "Agendamento não encontrado."}), 404

    try:
        agendamento.status = novo_status
        db.session.commit()
        return jsonify({"msg": f"Status atualizado para '{novo_status}'."}), 200
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao mudar status %s: %s", agendamento_id, e)
        return jsonify({"erro": "Erro interno."}), 500
