# Barbearia SaaS API 💈

Uma API robusta e escalável para gerenciamento de barbearias no modelo SaaS (Software as a Service) com suporte a multi-tenancy.

## 🚀 Funcionalidades

- **Multi-tenancy**: Cada barbearia possui seu próprio isolamento de dados (agendamentos, clientes, serviços, configurações).
- **Planos Dinâmicos**: Gerenciamento de planos (`Basic`, `Premium`, `Plus`) com diferentes permissões e limites.
- **Admin Master**: Painel global para controle de todas as barbearias e planos.
- **Admin de Barbearia**: Gestão completa da operação da barbearia, métricas e faturamento.
- **Agendamentos**: Sistema completo de slots de horários com validação de disponibilidade e intervalo.
- **Segurança**: Autenticação via JWT (JSON Web Tokens) e criptografia de senhas com Werkzeug.
- **Notificações**: Recuperação de senha via e-mail (Flask-Mail).

## 🛠️ Tecnologias

- **Linguagem**: [Python 3.x](https://www.python.org/)
- **Framework Web**: [Flask](https://flask.palletsprojects.com/)
- **Banco de Dados**: [SQLAlchemy](https://www.sqlalchemy.org/) & [PostgreSQL (Supabase)](https://supabase.com/)
- **Migrações**: [Flask-Migrate](https://flask-migrate.readthedocs.io/)
- **Autenticação**: [Flask-JWT-Extended](https://flask-jwt-extended.readthedocs.io/)
- **E-mail**: [Flask-Mail](https://pythonhosted.org/Flask-Mail/)

## ⚙️ Configuração e Instalação

### 1. Clonar o repositório
```bash
git clone https://github.com/gabrielcamargogsilva/barber.git
cd barber
```

### 2. Ambiente Virtual
```bash
python -m venv venv
source venv/bin/activate  # Linux/Mac
venv\Scripts\activate     # Windows
```

### 3. Instalar dependências
```bash
pip install -r requirements.txt
```

### 4. Variáveis de Ambiente (.env)
Crie um arquivo `.env` na raiz do projeto com as seguintes chaves:
```env
DATABASE_URL=seu_postgres_url
JWT_SECRET_KEY=sua_chave_secreta
MAIL_SERVER=smtp.gmail.com
MAIL_PORT=587
MAIL_USE_TLS=True
MAIL_USERNAME=seu_email@gmail.com
MAIL_PASSWORD=sua_senha_de_app
MAIL_DEFAULT_SENDER=seu_email@gmail.com
```

### 5. Banco de Dados e Migrações
```bash
flask db upgrade
```

### 6. Criar Admin Master Inicial
Atualize o arquivo `master_data.json` com suas credenciais e execute:
```bash
python create_master.py
```

## 🏗️ Estrutura do Projeto

- `app.py`: Ponto de entrada da aplicação.
- `models.py`: Definições das tabelas e relacionamentos SQLAlchemy.
- `config.py`: Configurações centrais do Flask e extensões.
- `routes/`:
    - `user.py`: Rotas públicas e para clientes.
    - `admin.py`: Rotas para administradores de barbearias.
    - `master.py`: Rotas de controle global (SaaS).


## Autor
- **Gabriel Camargo Gonçalves Silva**  
  [GitHub](https://github.com/gabrielcamargogsilva)  
  [LinkedIn](https://www.linkedin.com/in/gabriel-camargo-dev/)  
  • gabriel.cgsilva.senai@gmail.com  
  • gabrielcamargogsilva@gmail.com



## 📄 Licença

Este projeto está sob a licença MIT. Veja o arquivo [LICENSE](LICENSE) para mais detalhes.
