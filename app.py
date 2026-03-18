from flask import Flask, request, jsonify
from flask_cors import CORS
from config import conectar_db, db
from models import Cliente, Servico, Configuracao, Agendamento, UsuarioAdmin
from flask_jwt_extended import JWTManager, create_access_token, jwt_required, get_jwt_identity
from flask_migrate import Migrate
from datetime import datetime, timedelta, time
import os

app = Flask(__name__)

app.config["JWT_SECRET_KEY"] = os.getenv("JWT_SECRET_KEY")
jwt = JWTManager(app)
CORS(app)
conectar_db(app)
migrate = Migrate(app, db)

@app.route('/')
def listar():
 return "Api ON"

@app.route('/cadastro-admin', methods=['POST'])
def cadastro_admin():
    dados = request.get_json()

    # Validação de segurança: exige uma chave mestra para criar um admin
    admin_secret = dados.get('admin_secret')
    if admin_secret != os.getenv("ADMIN_SECRET_KEY"):
        return jsonify({"erro": "Acesso negado. Chave de criação de administrador inválida."}), 403

    if UsuarioAdmin.query.filter_by(email=dados.get('email')).first():
        return jsonify({"erro": "Este email já está registrado como administrador"}), 400

    try:
       novo_admin = UsuarioAdmin(
          nome = dados.get('nome'),
          email = dados.get('email')
       )

       novo_admin.criptografar_senha(dados.get('senha'))

       db.session.add(novo_admin)
       db.session.commit()

       return jsonify({"msg" : "Administrador criado com sucesso!"}), 201

    except Exception as e:
       return jsonify({"erro" : str(e)}), 400

@app.route('/cadastro', methods=['POST'])
def cadastro():
    dados = request.get_json()
  
    if Cliente.query.filter_by(email=dados.get('email')).first():
        return jsonify({"erro": "Este email já está registrado"}), 400
    
    try:
       novo_cliente = Cliente(
          nome = dados.get('nome'),
          email = dados.get('email')
       )

       novo_cliente.criptografar_senha(dados.get('senha'))

       db.session.add(novo_cliente)
       db.session.commit()

       return jsonify({"msg" : "Usuário criado com sucesso!"}), 201

    except Exception as e:
       return jsonify({"erro" : str(e)}), 400

@app.route('/login', methods=['POST'])
def login():
   dados = request.get_json()

   cliente = Cliente.query.filter_by(email=dados.get('email')).first()

   if cliente and cliente.checar_senha(dados.get('senha')):
      token = create_access_token(identity=str(cliente.id))
      return jsonify({"token": token, "nome" : cliente.nome}), 200
   
   return jsonify ({"erro" : "Credencias inválidas"}), 401

@app.route('/login-admin', methods=['POST'])
def login_admin():
   dados = request.get_json()

   admin = UsuarioAdmin.query.filter_by(email=dados.get('email')).first()

   if admin and admin.checar_senha(dados.get('senha')):
      # Passar uma claim adicional para identificar facilmente que é admin
      token = create_access_token(identity=str(admin.id), additional_claims={"is_admin": True})
      return jsonify({"token": token, "nome" : admin.nome}), 200
   
   return jsonify ({"erro" : "Credenciais inválidas ou você não é um administrador"}), 401



@app.route('/servicos', methods=['GET'])
def listar_servicos():
    servicos = Servico.query.all()
    lista_servicos = []

    for s in servicos:
      lista_servicos.append({
        "id" : s.id,
        "nome" : s.nome,
        "valor" : float(s.valor)
      })

    return jsonify(lista_servicos), 200

@app.route('/login-google', methods=['POST'])
def login_google():
   dados = request.get_json()
   email = dados.get('email')
   nome = dados.get('nome')

   if not email:
      return jsonify({"erro" : "Email é obrigatório"}), 400
   
   cliente = Cliente.query.filter_by(email=email).first()

   if not cliente:
    try:
         cliente = Cliente(
            nome = nome,
            email = email,
            is_google = True
         )
         db.session.add(cliente)
         db.session.commit()
    except Exception as e: 
       return jsonify({"erro" : "Falha ao criar usuário via Google"}), 500
    
    token = create_access_token(identity=str(cliente.id))

    return jsonify({
       "token" : token,
       "nome" : cliente.nome,
       "novo_usuario" : not cliente.senha_hash 
    }), 200
    
@app.route('/agendar', methods=['POST'])
@jwt_required()
def realizar_agendamento():
    dados = request.get_json()

    cliente_id = get_jwt_identity()

    servico_id = dados.get('servico_id')
    data_hora_str = dados.get('data_hora')

    if not data_hora_str or not servico_id:
       return jsonify({"erro" : "Serviço e Data/Hora são obrigatórios"}), 400
    
    try:
        data_agendamento = datetime.strptime(data_hora_str, '%Y-%m-%d %H:%M')
        agora = datetime.now()
        limite_futuro = agora + timedelta(days=30)


        if data_agendamento < agora:
            return jsonify({"erro":"Não é possível agendar uma data ou hora passada"}), 400
       
        if data_agendamento > limite_futuro:
            return jsonify({"erro":f"Você não pode agendar com no máximo 30 dias de antecedência. O limite é {limite_futuro.strftime('%d-%m-%Y')}."}), 400
       
        conflito = Agendamento.query.filter_by(data_hora = data_agendamento).first()
        if conflito:
            return jsonify({"erro": "Este horário já está reservado"}), 409
       
        config = Configuracao.query.first()
        hora_solicitada = data_agendamento.time()

        if config:
            if hora_solicitada < config.horario_inicio or hora_solicitada >= config.horario_final:
                return jsonify({"erro":"A barbearia está fechada este horário"}), 400
          
            if config.inicio_intervalo < data_agendamento <= config.final_intervalo:
                return jsonify({"erro":"O barbeiro está no intervalo"}), 400
          
        novo_agendamento = Agendamento(
        cliente_id = cliente_id,
            servico_id = servico_id,
            data_hora = data_agendamento
        )

        db.session.add(novo_agendamento)
        db.session.commit()

        return jsonify({"msg":"Agendamento realizado com sucesso"}), 201
       
    

    except ValueError:
        return jsonify({"erro":"Formato de data inválido. Use YYYY-MM-DD HH:MM"}), 400
    
@app.route('/horarios-disponiveis', methods=['GET'])
def horarios_disponiveis():
    data_str = request.args.get('data')

    if not data_str:
        return jsonify({"erro":"O parâmetro 'data' é obrigatório."}), 400
   
    try:
        data_escolhida = datetime.strptime(data_str, '%Y-%m-%d').date()
        config = Configuracao.query.first()

        if not config:
           return jsonify({"erro":"Configuração de horários não encontrada."}), 500
        
        horarios_possiveis = []
        atual = datetime.combine(data_escolhida, config.horario_inicio)
        fim = datetime.combine(data_escolhida, config.horario_final)

        while atual < fim:
            if not (config.inicio_intervalo <= atual.time() < config.final_intervalo):
              horarios_possiveis.append(atual)
            atual += timedelta(hours=1)

        agendamentos_dia = Agendamento.query.filter(
           db.func.date(Agendamento.data_hora) == data_escolhida
        ).all()

        horas_ocupadas = [a.data_hora for a in agendamentos_dia]

        agora = datetime.now()
        horarios_livres = [
           h.strftime('%H:%M') for h in horarios_possiveis
           if h not in horas_ocupadas and h > agora
        ]

        return jsonify({
           "data" : data_str,
           "horarios_disponiveis" : horarios_livres
        }), 200
           
    except ValueError:
      return jsonify({"erro":"Formato de data inválido. Use YYYY-MM-DD"}), 400
    

@app.route('/meus-agendamentos', methods=['GET'])
@jwt_required()
def agendamento_usuario():
    cliente_id = get_jwt_identity()

    agendamentos = Agendamento.query.filter_by(cliente_id=cliente_id).order_by(Agendamento.data_hora.asc()).all()

    resultado = []
    for a in agendamentos:
        resultado.append({
            "id": a.id,
            "data_hora": a.data_hora.strftime('%d-%m-%Y %H:%M'),
            "servico" : a.servicos.nome,
            "valor" : float(a.servicos.valor)
        })

    return jsonify(resultado), 200

@app.route('/cancelar-agendamento/<int:agendamento_id>', methods=['DELETE'])
@jwt_required()
def cancelar_agendamento(agendamento_id):
    cliente_id = int(get_jwt_identity())

    agendamento = Agendamento.query.get(agendamento_id)

    if not agendamento:
       return jsonify({"erro":"Agendamento não encontrado"}), 404
    
    if agendamento.cliente_id != cliente_id:
       return jsonify({"erro":"Permissão negada. Este agendamento não te pertence."}), 403
    
    if agendamento.data_hora < datetime.now():
       return jsonify({"erro":"Não pode cancelar um agendamento que já passou."}), 400
    
    try:
       db.session.delete(agendamento)
       db.session.commit()
       return jsonify({"msg":"Agendamento removido com sucesso"}), 200
    except Exception as e:
       db.session.rollback()
       return jsonify({"erro":"Erro ao comunicar com Supabase"}), 500

@app.route('/configurar-horarios', methods=['POST', 'PUT'])
@jwt_required()
def configurar_horarios():
    admin_id = get_jwt_identity()
    admin = UsuarioAdmin.query.get(admin_id)

    if not admin:
        return jsonify({"erro": "Acesso negado. Apenas administradores podem acessar esta rota."}), 403

    dados = request.get_json()
    horario_inicio_str = dados.get('horario_inicio')
    horario_final_str = dados.get('horario_final')
    inicio_intervalo_str = dados.get('inicio_intervalo')
    final_intervalo_str = dados.get('final_intervalo')

    if not all([horario_inicio_str, horario_final_str, inicio_intervalo_str, final_intervalo_str]):
        return jsonify({"erro": "Todos os horários são obrigatórios."}), 400

    try:
        # Tenta converter as strings para objetos de tempo (suporta "HH:MM" e "HH:MM:SS")
        formato = '%H:%M' if len(horario_inicio_str) == 5 else '%H:%M:%S'
        novo_inicio = datetime.strptime(horario_inicio_str, formato).time()
        
        formato = '%H:%M' if len(horario_final_str) == 5 else '%H:%M:%S'
        novo_final = datetime.strptime(horario_final_str, formato).time()

        formato = '%H:%M' if len(inicio_intervalo_str) == 5 else '%H:%M:%S'
        novo_inicio_int = datetime.strptime(inicio_intervalo_str, formato).time()

        formato = '%H:%M' if len(final_intervalo_str) == 5 else '%H:%M:%S'
        novo_final_int = datetime.strptime(final_intervalo_str, formato).time()

        # Cria ou atualiza a configuração
        config = Configuracao.query.first()
        if not config:
            config = Configuracao(
                horario_inicio=novo_inicio,
                horario_final=novo_final,
                inicio_intervalo=novo_inicio_int,
                final_intervalo=novo_final_int
            )
            db.session.add(config)
        else:
            config.horario_inicio = novo_inicio
            config.horario_final = novo_final
            config.inicio_intervalo = novo_inicio_int
            config.final_intervalo = novo_final_int

        db.session.commit()
        return jsonify({"msg": "Configurações de horário salvas com sucesso!"}), 200

    except ValueError:
        return jsonify({"erro": "Formato de hora inválido. Use HH:MM ou HH:MM:SS"}), 400
    except Exception as e:
        db.session.rollback()
        return jsonify({"erro": f"Erro interno: {str(e)}"}), 500

@app.route('/agendamentos-feitos', methods=['GET'])
@jwt_required()
def agendamentos_feitos():
    admin_id = get_jwt_identity()
    admin = UsuarioAdmin.query.get(admin_id)

    # Verifica se o administrador logado realmente existe na tabela UsuarioAdmin
    if not admin:
        return jsonify({"erro": "Acesso negado. Apenas administradores podem acessar esta rota."}), 403

    # Busca todos os agendamentos ordenados por data
    agendamentos = Agendamento.query.order_by(Agendamento.data_hora.asc()).all()

    resultado = []
    for a in agendamentos:
        resultado.append({
            "id": a.id,
            "cliente": a.cliente.nome,
            "email": a.cliente.email,
            "data_hora": a.data_hora.strftime('%d-%m-%Y %H:%M'),
            "servico": a.servicos.nome,
            "valor": float(a.servicos.valor)
        })

    return jsonify(resultado), 200

if __name__ == "__main__":
    app.run(debug=True)
