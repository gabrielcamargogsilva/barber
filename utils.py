import secrets
import string

def gerar_codigo(tamanho=6):
    return ''.join(secrets.choice(string.digits) for _ in range(tamanho))
