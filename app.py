from flask import Flask, request, jsonify
from flask_cors import CORS
from config import conectar_db, db
from models import Cliente, Servico, Configuracao, Agendamento
from flask_jwt_extended import JWTManager, create_access_token, jwt_required, get_jwt_identity
from datetime import datetime, timedelta, time
import os

app = Flask(__name__)

app.config["JWT_SECRET_KEY"] = os.getenv("JWT_SECRET_KEY")
jwt = JWTManager(app)
CORS(app)
conectar_db(app)

@app.route('/')
def listar():
 return "Api ON"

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


@app.route('/servicos', methods=['GET'])
def listar_servicos():
    servicos = Servico.query.all()
    lista_servicos = []

    for s in servicos:
      listar_servicos.append({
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
@jwt_required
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
            return jsonify({"erro":f"Você não pode agendar com no máximo 30 dias de antecedência. O limite é {limite_futuro.strptime('%d-%m-%Y')}."}), 400
       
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
    
       
   
   



if __name__ == "__main__":
    app.run(debug=True)
