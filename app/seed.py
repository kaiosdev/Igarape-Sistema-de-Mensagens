"""
IGARAPE - carga inicial de dados (secao 5.1 do documento).

Cria tres usuarios, duas conversas (uma em grupo e uma individual) e 120
mensagens alternando os cinco tipos, o que ja da volume para exercitar a
paginacao de Q1 e a galeria de Q3.
"""

from datetime import timedelta

from . import db


USUARIOS = [
    {"_id": "usr-0001", "nome": "Edson Silva (Adm)", "telefone": "+5592990000001"},
    {"_id": "usr-0002", "nome": "Gustavo Souza", "telefone": "+5592990000002"},
    {"_id": "usr-0003", "nome": "Marcelo Barros", "telefone": "+5592990000003"},
    {"_id": "usr-0004", "nome": "Kaio Sobral", "telefone": "+5592990000004"},
]

TIPOS_CICLO = ["texto", "imagem", "audio", "texto", "localizacao"]


def conteudo_de(tipo, i):
    if tipo == "texto":
        return {"texto": f"Mensagem de demonstracao numero {i}."}
    if tipo == "imagem":
        # RN01: o arquivo fica fora do banco; aqui vao a URL e os metadados.
        return {
            "url": "/midia/exemplo.svg",
            "mime": "image/svg+xml",
            "largura": 480,
            "altura": 320,
            "bytes": 1024,
            "nome_arquivo": "exemplo.svg",
        }
    if tipo == "audio":
        return {
            "url": "/midia/exemplo.wav",
            "mime": "audio/wav",
            "duracao_s": 1.4,
            "bytes": 22444,
            "nome_arquivo": "exemplo.wav",
        }
    return {"lat": -3.1386, "lon": -58.4449, "rotulo": "ICET/UFAM"}


def semear(forcar=False):
    bd = db.banco()

    if bd.mensagens.count_documents({}) and not forcar:
        print("[seed] Banco ja tem dados; nada a fazer.")
        return False

    if forcar:
        bd.usuarios.delete_many({})
        bd.conversas.delete_many({})
        bd.mensagens.delete_many({})

    bd.usuarios.insert_many(USUARIOS)

    agora = db.agora()

    bd.conversas.insert_one({
        "_id": "cnv-8f3a21",
        "tipo": "grupo",
        "nome": "Turma SI 2026",
        "criada_em": agora - timedelta(days=60),
        "participantes": [
            {"usuario_id": "usr-0001", "papel": "admin",
             "nao_lidas": 0, "ultima_leitura": agora},
            {"usuario_id": "usr-0002", "papel": "membro",
             "nao_lidas": 3, "ultima_leitura": agora - timedelta(minutes=30)},
            {"usuario_id": "usr-0003", "papel": "membro",
             "nao_lidas": 1, "ultima_leitura": agora - timedelta(minutes=10)},
            {"usuario_id": "usr-0004", "papel": "membro",
             "nao_lidas": 0, "ultima_leitura": agora},
        ],
        "ultima_mensagem": {
            "de": "usr-0001", "tipo": "texto",
            "previa": "Mensagem de demonstracao numero 119.",
            "ts": agora - timedelta(minutes=1),
        },
    })

    bd.conversas.insert_one({
        "_id": "cnv-11bb02",
        "tipo": "individual",
        "nome": None,
        "criada_em": agora - timedelta(days=30),
        "participantes": [
            {"usuario_id": "usr-0002", "papel": "membro",
             "nao_lidas": 0, "ultima_leitura": agora},
            {"usuario_id": "usr-0003", "papel": "membro",
             "nao_lidas": 0, "ultima_leitura": agora - timedelta(hours=2)},
        ],
        "ultima_mensagem": {
            "de": "usr-0002", "tipo": "texto",
            "previa": "Combinado, ate amanha.",
            "ts": agora - timedelta(hours=1),
        },
    })

    lote = []
    for i in range(120):
        tipo = TIPOS_CICLO[i % 5]
        lote.append({
            "conversa_id": "cnv-8f3a21",
            "client_msg_id": f"cli-{i:04d}",
            "de": "usr-0001" if i % 2 else "usr-0002",
            "ts": agora - timedelta(minutes=(120 - i)),
            "tipo": tipo,
            "conteudo": conteudo_de(tipo, i),
            "reacoes": [],
            "status": {"entregue_a": [], "lida_por": []},
            "apagada": None,
        })
    lote.append({
        "conversa_id": "cnv-11bb02",
        "client_msg_id": "cli-ind-0001",
        "de": "usr-0002",
        "ts": agora - timedelta(hours=1),
        "tipo": "texto",
        "conteudo": {"texto": "Combinado, ate amanha."},
        "reacoes": [],
        "status": {"entregue_a": ["usr-0003"], "lida_por": ["usr-0003"]},
        "apagada": None,
    })
    bd.mensagens.insert_many(lote)
    # Liga a previa de cada conversa a sua ultima mensagem.
    for mensagem in (lote[-2], lote[-1]):
        bd.conversas.update_one(
            {"_id": mensagem["conversa_id"]},
            {"$set": {"ultima_mensagem.mensagem_id": mensagem["_id"]}},
        )
    print(f"[seed] {len(USUARIOS)} usuarios, 2 conversas e {len(lote)} mensagens.")
    return True
