from flask import Blueprint, request, jsonify
from config import db
from models import AdminMaster, Barbearia, UsuarioAdmin, Plano
from flask_jwt_extended import (
    create_access_token, jwt_required,
    verify_jwt_in_request, get_jwt, get_jwt_identity
)
from functools import wraps
from datetime import datetime
import logging
import os
import re

logger = logging.getLogger(__name__)

master_bp = Blueprint('master', __name__)

EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')

# ─── Decorator master_required ────────────────────────────────────────────────

def master_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        verify_jwt_in_request()
        claims = get_jwt()
        if not claims.get('is_master'):
            return jsonify({"erro": "Acesso negado. Requer AdminMaster."}), 403
        return fn(*args, **kwargs)
    return wrapper


# ─── Login do AdminMaster ─────────────────────────────────────────────────────

@master_bp.route('/master/login', methods=['POST'])
def master_login():
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    email = dados.get('email', '').strip().lower()
    senha = dados.get('senha', '')

    if not email or not senha:
        return jsonify({"erro": "Email e senha são obrigatórios."}), 400

    master = AdminMaster.query.filter_by(email=email).first()
    if master and master.checar_senha(senha):
        token = create_access_token(
            identity=str(master.id),
            additional_claims={"is_master": True}
        )
        return jsonify({"token": token, "nome": master.nome}), 200

    return jsonify({"erro": "Credenciais inválidas."}), 401


# ─── Seed: cria o primeiro AdminMaster via chave secreta ─────────────────────
# Rota de uso único para criar o master inicial em produção.
# Protegida pela MASTER_SECRET_KEY do .env.

@master_bp.route('/master/setup', methods=['POST'])
def master_setup():
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    secret = dados.get('master_secret')
    if secret != os.getenv('MASTER_SECRET_KEY'):
        return jsonify({"erro": "Acesso negado."}), 403

    if AdminMaster.query.first():
        return jsonify({"erro": "AdminMaster já existe. Use a rota de login."}), 400

    nome  = dados.get('nome', '').strip()
    email = dados.get('email', '').strip().lower()
    senha = dados.get('senha', '')

    if not nome or not email or not senha:
        return jsonify({"erro": "Nome, email e senha são obrigatórios."}), 400

    if not EMAIL_RE.match(email):
        return jsonify({"erro": "Email inválido."}), 400

    try:
        master = AdminMaster(nome=nome, email=email)
        master.criptografar_senha(senha)

        # Cria os planos padrão se não existirem
        _seed_planos()

        db.session.add(master)
        db.session.commit()
        return jsonify({"msg": f"AdminMaster '{nome}' criado com sucesso!"}), 201
    except ValueError as e:
        return jsonify({"erro": str(e)}), 400
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao criar AdminMaster: %s", e)
        return jsonify({"erro": "Erro interno."}), 500


def _seed_planos():
    """Cria os planos padrão caso ainda não existam."""
    planos_default = [
        {
            "slug": "basic",
            "nome": "Basic",
            "preco": 49.90,
            "limite_agendamentos_mes": None,
            "limite_servicos": None,
            "historico_agendamentos": True,
            "dashboard_faturamento": False,
            "dashboard_clientes": False,
            "dashboard_metricas": False,
            "relatorio_servicos": False,
        },
        {
            "slug": "premium",
            "nome": "Premium",
            "preco": 99.90,
            "limite_agendamentos_mes": None,
            "limite_servicos": None,
            "historico_agendamentos": True,
            "dashboard_faturamento": True,
            "dashboard_clientes": True,
            "dashboard_metricas": True,
            "relatorio_servicos": True,
        },
        {
            "slug": "plus",
            "nome": "Plus",
            "preco": 149.90,
            "limite_agendamentos_mes": None,
            "limite_servicos": None,
            "historico_agendamentos": True,
            "dashboard_faturamento": True,
            "dashboard_clientes": True,
            "dashboard_metricas": True,
            "relatorio_servicos": True,
        },
    ]
    for p in planos_default:
        if not Plano.query.filter_by(slug=p['slug']).first():
            db.session.add(Plano(**p))


# ─── Planos ───────────────────────────────────────────────────────────────────

@master_bp.route('/master/planos', methods=['GET'])
@master_required
def listar_planos():
    planos = Plano.query.filter_by(ativo=True).all()
    return jsonify([p.to_dict() for p in planos]), 200


@master_bp.route('/master/planos', methods=['POST'])
@master_required
def criar_plano():
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    slug = dados.get('slug', '').strip().lower()
    nome = dados.get('nome', '').strip()

    if not slug or not nome:
        return jsonify({"erro": "Slug e nome são obrigatórios."}), 400

    if Plano.query.filter_by(slug=slug).first():
        return jsonify({"erro": f"Plano '{slug}' já existe."}), 400

    try:
        plano = Plano(
            slug=slug,
            nome=nome,
            preco=float(dados.get('preco', 0)),
            limite_agendamentos_mes=dados.get('limite_agendamentos_mes'),
            limite_servicos=dados.get('limite_servicos'),
            historico_agendamentos=dados.get('historico_agendamentos', False),
            dashboard_faturamento=dados.get('dashboard_faturamento', False),
            dashboard_clientes=dados.get('dashboard_clientes', False),
            dashboard_metricas=dados.get('dashboard_metricas', False),
            relatorio_servicos=dados.get('relatorio_servicos', False),
        )
        db.session.add(plano)
        db.session.commit()
        return jsonify({"msg": "Plano criado!", "plano": plano.to_dict()}), 201
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao criar plano: %s", e)
        return jsonify({"erro": "Erro interno."}), 500


@master_bp.route('/master/planos/<int:id>', methods=['PUT'])
@master_required
def editar_plano(id):
    plano = Plano.query.get(id)
    if not plano:
        return jsonify({"erro": "Plano não encontrado."}), 404

    dados = request.get_json() or {}
    campos = [
        'nome', 'preco', 'limite_agendamentos_mes', 'limite_servicos',
        'historico_agendamentos', 'dashboard_faturamento',
        'dashboard_clientes', 'dashboard_metricas', 'relatorio_servicos', 'ativo'
    ]
    for campo in campos:
        if campo in dados:
            setattr(plano, campo, dados[campo])

    try:
        db.session.commit()
        return jsonify({"msg": "Plano atualizado!", "plano": plano.to_dict()}), 200
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao editar plano: %s", e)
        return jsonify({"erro": "Erro interno."}), 500


# ─── Barbearias ───────────────────────────────────────────────────────────────

@master_bp.route('/master/barbearias', methods=['GET'])
@master_required
def listar_barbearias():
    barbearias = Barbearia.query.order_by(Barbearia.criado_em.desc()).all()
    resultado = []
    for b in barbearias:
        resultado.append({
            "id":        b.id,
            "nome":      b.nome,
            "slug":      b.slug,
            "ativo":     b.ativo,
            "plano":     b.plano.nome if b.plano else "-",
            "plano_id":  b.plano_id,
            "criado_em": b.criado_em.strftime('%d/%m/%Y'),
            "total_admins":       len(b.admins),
            "total_clientes":     len(b.clientes),
            "total_agendamentos": len(b.agendamentos),
        })
    return jsonify(resultado), 200


@master_bp.route('/master/barbearias', methods=['POST'])
@master_required
def criar_barbearia():
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    nome     = dados.get('nome', '').strip()
    slug     = dados.get('slug', '').strip().lower().replace(' ', '-')
    plano_id = dados.get('plano_id')

    if not nome or not slug or not plano_id:
        return jsonify({"erro": "Nome, slug e plano_id são obrigatórios."}), 400

    if Barbearia.query.filter_by(slug=slug).first():
        return jsonify({"erro": f"Slug '{slug}' já está em uso."}), 400

    if not Plano.query.get(plano_id):
        return jsonify({"erro": "Plano não encontrado."}), 404

    try:
        barbearia = Barbearia(nome=nome, slug=slug, plano_id=plano_id)
        db.session.add(barbearia)
        db.session.commit()
        return jsonify({
            "msg": f"Barbearia '{nome}' criada com sucesso!",
            "barbearia": {"id": barbearia.id, "nome": barbearia.nome, "slug": barbearia.slug}
        }), 201
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao criar barbearia: %s", e)
        return jsonify({"erro": "Erro interno."}), 500


@master_bp.route('/master/barbearias/<int:id>', methods=['PUT'])
@master_required
def editar_barbearia(id):
    barbearia = Barbearia.query.get(id)
    if not barbearia:
        return jsonify({"erro": "Barbearia não encontrada."}), 404

    dados = request.get_json() or {}

    if 'nome' in dados:
        barbearia.nome = dados['nome'].strip()
    if 'ativo' in dados:
        barbearia.ativo = bool(dados['ativo'])
    if 'plano_id' in dados:
        if not Plano.query.get(dados['plano_id']):
            return jsonify({"erro": "Plano não encontrado."}), 404
        barbearia.plano_id = dados['plano_id']

    try:
        db.session.commit()
        return jsonify({"msg": "Barbearia atualizada!"}), 200
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao editar barbearia: %s", e)
        return jsonify({"erro": "Erro interno."}), 500


@master_bp.route('/master/barbearias/<int:id>', methods=['DELETE'])
@master_required
def deletar_barbearia(id):
    barbearia = Barbearia.query.get(id)
    if not barbearia:
        return jsonify({"erro": "Barbearia não encontrada."}), 404

    try:
        db.session.delete(barbearia)
        db.session.commit()
        return jsonify({"msg": f"Barbearia '{barbearia.nome}' removida."}), 200
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao deletar barbearia: %s", e)
        return jsonify({"erro": "Erro interno."}), 500


# ─── Admins de barbearia ──────────────────────────────────────────────────────

@master_bp.route('/master/barbearias/<int:barbearia_id>/admins', methods=['GET'])
@master_required
def listar_admins_barbearia(barbearia_id):
    if not Barbearia.query.get(barbearia_id):
        return jsonify({"erro": "Barbearia não encontrada."}), 404

    admins = UsuarioAdmin.query.filter_by(barbearia_id=barbearia_id).all()
    return jsonify([
        {"id": a.id, "nome": a.nome, "email": a.email}
        for a in admins
    ]), 200


@master_bp.route('/master/barbearias/<int:barbearia_id>/admins', methods=['POST'])
@master_required
def criar_admin_barbearia(barbearia_id):
    barbearia = Barbearia.query.get(barbearia_id)
    if not barbearia:
        return jsonify({"erro": "Barbearia não encontrada."}), 404

    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Corpo da requisição inválido."}), 400

    nome  = dados.get('nome', '').strip()
    email = dados.get('email', '').strip().lower()
    senha = dados.get('senha', '')

    if not nome or not email or not senha:
        return jsonify({"erro": "Nome, email e senha são obrigatórios."}), 400

    if not EMAIL_RE.match(email):
        return jsonify({"erro": "Email inválido."}), 400

    if UsuarioAdmin.query.filter_by(email=email).first():
        return jsonify({"erro": "Este email já está registrado como administrador."}), 400

    try:
        admin = UsuarioAdmin(nome=nome, email=email, barbearia_id=barbearia_id)
        admin.criptografar_senha(senha)
        db.session.add(admin)
        db.session.commit()
        return jsonify({
            "msg": f"Admin '{nome}' criado para a barbearia '{barbearia.nome}'!",
            "admin": {"id": admin.id, "nome": admin.nome, "email": admin.email}
        }), 201
    except ValueError as e:
        return jsonify({"erro": str(e)}), 400
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao criar admin: %s", e)
        return jsonify({"erro": "Erro interno."}), 500


@master_bp.route('/master/admins/<int:admin_id>', methods=['DELETE'])
@master_required
def remover_admin(admin_id):
    admin = UsuarioAdmin.query.get(admin_id)
    if not admin:
        return jsonify({"erro": "Admin não encontrado."}), 404

    try:
        db.session.delete(admin)
        db.session.commit()
        return jsonify({"msg": f"Admin '{admin.nome}' removido."}), 200
    except Exception as e:
        db.session.rollback()
        logger.error("Erro ao remover admin: %s", e)
        return jsonify({"erro": "Erro interno."}), 500


# ─── Visão geral do sistema ───────────────────────────────────────────────────

@master_bp.route('/master/overview', methods=['GET'])
@master_required
def overview():
    """Retorna métricas globais do sistema para o painel do AdminMaster."""
    total_barbearias = Barbearia.query.count()
    barbearias_ativas = Barbearia.query.filter_by(ativo=True).count()

    planos = Plano.query.filter_by(ativo=True).all()
    distribuicao_planos = []
    for p in planos:
        count = Barbearia.query.filter_by(plano_id=p.id, ativo=True).count()
        distribuicao_planos.append({"plano": p.nome, "total": count})

    return jsonify({
        "total_barbearias":   total_barbearias,
        "barbearias_ativas":  barbearias_ativas,
        "barbearias_inativas": total_barbearias - barbearias_ativas,
        "distribuicao_planos": distribuicao_planos,
    }), 200
