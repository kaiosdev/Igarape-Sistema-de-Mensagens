"""
IGARAPE - camada de acesso ao MongoDB.

Este modulo concentra TODAS as operacoes do banco. Cada funcao traz, no
comentario, o requisito do Tema 4 que ela atende (RF01-RF03, RN01-RN03) e a
consulta correspondente da secao 4.2 do documento de especificacao (Q1-Q5).
"""

import os
import time
import uuid
from datetime import datetime, timedelta, timezone

from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.errors import ConnectionFailure, DuplicateKeyError
from pymongo.write_concern import WriteConcern

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://localhost:27017/?replicaSet=rs0")
NOME_BANCO = os.environ.get("MONGO_DB", "igarape")

# RN02: janela em que o autor ainda pode apagar a mensagem para todos.
JANELA_APAGAR = timedelta(minutes=15)

# Tipos aceitos em "tipo". O conteudo varia conforme o tipo (RF01).
TIPOS = ["texto", "imagem", "audio", "documento", "localizacao"]
TIPOS_MIDIA = ["imagem", "audio", "documento"]

_cliente = None


def agora():
    """Instante atual em UTC. O relogio usado nas regras e sempre o do servidor."""
    return datetime.now(timezone.utc)


def conectar(tentativas=30, espera=2):
    """Conecta ao MongoDB, aguardando o banco subir (util no docker compose)."""
    global _cliente
    if _cliente is not None:
        return _cliente
    ultimo_erro = None
    for tentativa in range(1, tentativas + 1):
        try:
            # w=1: replicacao assincrona em todas as escritas. O primario confirma
            # e as replicas recebem depois (prioriza velocidade).
            # tz_aware: as datas voltam com fuso (UTC), e o navegador converte
            # para a hora local.
            cliente = MongoClient(MONGO_URL, serverSelectionTimeoutMS=3000, w=1,
                                  tz_aware=True)
            cliente.admin.command("ping")
            _cliente = cliente
            return _cliente
        except ConnectionFailure as erro:
            ultimo_erro = erro
            print(f"[db] MongoDB ainda nao respondeu ({tentativa}/{tentativas})...")
            time.sleep(espera)
    raise RuntimeError(f"Nao foi possivel conectar ao MongoDB em {MONGO_URL}: {ultimo_erro}")


def banco():
    return conectar()[NOME_BANCO]


# ---------------------------------------------------------------------------
# 5.1 Indices (secao 4.4 do documento)
# ---------------------------------------------------------------------------

def criar_indices():
    bd = banco()

    bd.usuarios.create_index([("telefone", ASCENDING)], unique=True, name="ux_telefone")

    # Q2: lista de conversas do usuario, ordenada por atividade. Indice multichave.
    bd.conversas.create_index(
        [("participantes.usuario_id", ASCENDING), ("ultima_mensagem.ts", DESCENDING)],
        name="ix_conv_user_ts",
    )

    # Q1: abrir conversa e paginar.
    bd.mensagens.create_index(
        [("conversa_id", ASCENDING), ("ts", DESCENDING)], name="ix_msg_conv_ts"
    )

    # Q4 + RNF07: o reenvio da mesma mensagem nao pode duplicar.
    bd.mensagens.create_index(
        [("conversa_id", ASCENDING), ("client_msg_id", ASCENDING)],
        unique=True,
        name="ux_msg_client",
    )

    # Q3: galeria de midias da conversa.
    bd.mensagens.create_index(
        [("conversa_id", ASCENDING), ("tipo", ASCENDING), ("ts", DESCENDING)],
        name="ix_msg_conv_tipo_ts",
    )

    return sorted(bd.mensagens.index_information())


def aplicar_validador():
    """
    RNF03: o esquema e flexivel onde o requisito exige variacao (conteudo) e
    rigoroso onde a aplicacao depende do campo.
    """
    bd = banco()
    for colecao in ("usuarios", "conversas", "mensagens"):
        if colecao not in bd.list_collection_names():
            bd.create_collection(colecao)
    bd.command({
        "collMod": "mensagens",
        "validator": {
            "$jsonSchema": {
                "bsonType": "object",
                "required": ["conversa_id", "client_msg_id", "de", "ts", "tipo", "conteudo"],
                "properties": {
                    "conversa_id": {"bsonType": "string"},
                    "client_msg_id": {"bsonType": "string"},
                    "de": {"bsonType": "string"},
                    "ts": {"bsonType": "date"},
                    "tipo": {"enum": TIPOS},
                    # conteudo: sem schema declarado, varia por tipo (RF01)
                },
            }
        },
        "validationLevel": "moderate",
    })


# ---------------------------------------------------------------------------
# RF02 - criar grupo de conversa
# ---------------------------------------------------------------------------

MAX_PARTICIPANTES = 256


def criar_grupo(nome, criador, membros):
    """
    Os participantes ficam aninhados no documento da conversa. So entram ids de
    usuarios existentes; quem cria vira admin. Devolve o _id do grupo.
    """
    bd = banco()
    ids = [criador] + [u["_id"] for u in bd.usuarios.find(
        {"_id": {"$in": membros, "$ne": criador}}, {"_id": 1})]
    nome = nome.strip()
    if not nome:
        raise ValueError("Informe o nome do grupo.")
    if len(ids) < 2:
        raise ValueError("Escolha pelo menos um participante.")
    if len(ids) > MAX_PARTICIPANTES:
        raise ValueError(f"O grupo aceita ate {MAX_PARTICIPANTES} participantes.")

    momento = agora()
    conversa_id = f"cnv-{uuid.uuid4().hex[:12]}"
    bd.conversas.insert_one({
        "_id": conversa_id,
        "tipo": "grupo",
        "nome": nome[:60],
        "criada_em": momento,
        "participantes": [
            {"usuario_id": u, "papel": "admin" if u == criador else "membro",
             "nao_lidas": 0, "ultima_leitura": momento}
            for u in ids
        ],
        # Faz o grupo novo aparecer no topo da lista (Q2).
        "ultima_mensagem": {"de": criador, "tipo": "texto",
                            "previa": "Grupo criado", "ts": momento},
    })
    return conversa_id


# ---------------------------------------------------------------------------
# RF01 - enviar mensagem (create)
# ---------------------------------------------------------------------------

def enviar_mensagem(conversa_id, de, tipo, conteudo, client_msg_id):
    """
    Grava a mensagem com writeConcern 1 (replicacao assincrona: nao espera as
    replicas) e atualiza a previa da conversa. Se a mensagem for reenviada apos uma
    falha de rede, o indice unico a rejeita e devolvemos a ja gravada (Q4).
    """
    bd = banco()
    documento = {
        "conversa_id": conversa_id,
        "client_msg_id": client_msg_id,
        "de": de,
        "ts": agora(),
        "tipo": tipo,
        "conteudo": conteudo,
        "reacoes": [],
        "status": {"entregue_a": [], "lida_por": []},
        "apagada": None,
    }

    colecao = bd.mensagens.with_options(write_concern=WriteConcern(w=1))
    try:
        resultado = colecao.insert_one(documento)
        documento["_id"] = resultado.inserted_id
        duplicada = False
    except DuplicateKeyError:
        existente = q4_buscar_por_client_id(conversa_id, client_msg_id)
        return existente, True

    # Previa da conversa (Q2) + contador de nao lidas dos outros participantes.
    bd.conversas.update_one(
        {"_id": conversa_id},
        {
            "$set": {
                "ultima_mensagem": {
                    "mensagem_id": documento["_id"],
                    "de": de,
                    "tipo": tipo,
                    "previa": previa_de(tipo, conteudo),
                    "ts": documento["ts"],
                }
            },
            "$inc": {"participantes.$[outro].nao_lidas": 1},
        },
        array_filters=[{"outro.usuario_id": {"$ne": de}}],
    )
    return documento, duplicada


def previa_de(tipo, conteudo):
    """Texto curto exibido na lista de conversas."""
    if tipo == "texto":
        texto = conteudo.get("texto", "")
        return texto[:60]
    if tipo == "imagem":
        return "Imagem"
    if tipo == "audio":
        duracao = conteudo.get("duracao_s")
        return f"Audio ({round(duracao)}s)" if duracao else "Audio"
    if tipo == "documento":
        return conteudo.get("nome_arquivo", "Documento")
    if tipo == "localizacao":
        return conteudo.get("rotulo") or "Localizacao"
    return tipo


# ---------------------------------------------------------------------------
# Q1 - abrir conversa e paginar (RF01.4)
# ---------------------------------------------------------------------------

def q1_mensagens(conversa_id, antes_de=None, limite=50, usuario_id=None):
    """
    Pagina pelo instante da mensagem mais antiga da pagina anterior, e nao por
    skip: com skip, a pagina 20 obrigaria o banco a percorrer e descartar as
    1.000 primeiras mensagens.

    Mensagens apagadas continuam na lista para que a conversa mantenha a ordem
    e exiba "esta mensagem foi apagada".
    """
    filtro = filtro_q1(conversa_id, antes_de, usuario_id)
    cursor = banco().mensagens.find(filtro).sort("ts", DESCENDING).limit(limite)
    return list(cursor)


def filtro_q1(conversa_id, antes_de=None, usuario_id=None):
    filtro = {"conversa_id": conversa_id}
    if antes_de is not None:
        filtro["ts"] = {"$lt": antes_de}
    return sem_ocultas(filtro, usuario_id)


def sem_ocultas(filtro, usuario_id):
    """RN02: omite o que o usuario apagou so para ele."""
    if usuario_id is not None:
        filtro["oculta_para"] = {"$ne": usuario_id}
    return filtro


# ---------------------------------------------------------------------------
# Q2 - lista de conversas do usuario (RF02)
# ---------------------------------------------------------------------------

def pipeline_q2(usuario_id, limite=30):
    return [
        {"$match": {"participantes.usuario_id": usuario_id}},
        {"$sort": {"ultima_mensagem.ts": DESCENDING}},
        {"$limit": limite},
        {
            "$addFields": {
                "eu": {
                    "$arrayElemAt": [
                        {
                            "$filter": {
                                "input": "$participantes",
                                "as": "p",
                                "cond": {"$eq": ["$$p.usuario_id", usuario_id]},
                            }
                        },
                        0,
                    ]
                }
            }
        },
        {
            "$project": {
                "nome": 1,
                "tipo": 1,
                "participantes": 1,
                "ultima_mensagem": 1,
                "nao_lidas": "$eu.nao_lidas",
            }
        },
    ]


def q2_conversas(usuario_id, limite=30):
    conversas = list(banco().conversas.aggregate(pipeline_q2(usuario_id, limite)))
    ajustar_previas(conversas, usuario_id)
    return conversas


def ajustar_previas(conversas, usuario_id):
    """
    A previa gravada na conversa e comum a todos. Quando o usuario apagou a
    ultima mensagem so para ele, monta a previa dele com a anterior visivel,
    sem alterar o documento.
    """
    ultimas = [c["ultima_mensagem"]["mensagem_id"] for c in conversas
               if c.get("ultima_mensagem", {}).get("mensagem_id")]
    ocultas = {m["_id"] for m in banco().mensagens.find(
        {"_id": {"$in": ultimas}, "oculta_para": usuario_id}, {"_id": 1})}
    for c in conversas:
        if c.get("ultima_mensagem", {}).get("mensagem_id") not in ocultas:
            continue
        visiveis = q1_mensagens(c["_id"], limite=1, usuario_id=usuario_id)
        if not visiveis:
            previa = "Sem mensagens"
        elif visiveis[0].get("apagada"):
            previa = "Mensagem apagada"
        else:
            previa = previa_de(visiveis[0]["tipo"], visiveis[0]["conteudo"])
        c["ultima_mensagem"]["previa"] = previa


def total_nao_lidas(usuario_id):
    """Numero exibido no icone do app."""
    resultado = list(
        banco().conversas.aggregate(
            [
                {"$match": {"participantes.usuario_id": usuario_id}},
                {"$unwind": "$participantes"},
                {"$match": {"participantes.usuario_id": usuario_id}},
                {"$group": {"_id": None, "total": {"$sum": "$participantes.nao_lidas"}}},
            ]
        )
    )
    return resultado[0]["total"] if resultado else 0


# ---------------------------------------------------------------------------
# Q3 - galeria de midias (RN01)
# ---------------------------------------------------------------------------

def filtro_q3(conversa_id, usuario_id=None):
    return sem_ocultas({
        "conversa_id": conversa_id,
        "tipo": {"$in": TIPOS_MIDIA},
        "apagada": None,
    }, usuario_id)


def q3_midias(conversa_id, limite=30, usuario_id=None):
    cursor = (
        banco()
        .mensagens.find(filtro_q3(conversa_id, usuario_id))
        .sort("ts", DESCENDING)
        .limit(limite)
    )
    return list(cursor)


# ---------------------------------------------------------------------------
# Q4 - a mensagem ja foi gravada? (RNF07)
# ---------------------------------------------------------------------------

def filtro_q4(conversa_id, client_msg_id):
    return {"conversa_id": conversa_id, "client_msg_id": client_msg_id}


def q4_buscar_por_client_id(conversa_id, client_msg_id):
    return banco().mensagens.find_one(filtro_q4(conversa_id, client_msg_id))


# ---------------------------------------------------------------------------
# Q5 / RN02 - apagar para todos dentro de 15 minutos
# ---------------------------------------------------------------------------

def apagar_para_todos(mensagem_id, usuario_id):
    """
    A regra dos 15 minutos e condicao do proprio updateOne, o que a torna
    atomica: nao ha intervalo entre verificar e apagar, e o relogio e o do
    servidor, nunca o do aparelho.

    Devolve (apagou, motivo).
    """
    limite = agora() - JANELA_APAGAR
    resultado = banco().mensagens.update_one(
        {
            "_id": mensagem_id,
            "de": usuario_id,        # so o autor apaga para todos
            "ts": {"$gte": limite},  # RN02: janela de 15 minutos
            "apagada": None,
        },
        {
            "$set": {
                "apagada": {"em": agora(), "por": usuario_id, "escopo": "todos"},
                "conteudo": {},
            }
        },
    )
    if resultado.modified_count:
        mensagem = banco().mensagens.find_one({"_id": mensagem_id}, {"conversa_id": 1})
        # Troca a previa (Q2) so se a mensagem apagada ainda for a ultima; a
        # condicao no filtro evita sobrescrever uma mensagem mais nova.
        banco().conversas.update_one(
            {"_id": mensagem["conversa_id"],
             "ultima_mensagem.mensagem_id": mensagem_id},
            {"$set": {"ultima_mensagem.previa": "Mensagem apagada"}},
        )
        return True, "apagada"

    # Nao apagou: descobre por que, para dar uma mensagem util na interface.
    mensagem = banco().mensagens.find_one({"_id": mensagem_id})
    if mensagem is None:
        return False, "Mensagem nao encontrada."
    if mensagem.get("apagada"):
        return False, "Esta mensagem ja foi apagada."
    if mensagem["de"] != usuario_id:
        return False, "Apenas o autor pode apagar a mensagem para todos."
    return False, "Fora da janela de 15 minutos: so e possivel apagar no seu aparelho."


def pode_apagar_para_todos(mensagem, usuario_id):
    """Mesma regra da RN02, usada so para decidir se o botao aparece."""
    if mensagem.get("apagada") or mensagem["de"] != usuario_id:
        return False
    ts = mensagem["ts"]
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts >= agora() - JANELA_APAGAR


def apagar_para_mim(mensagem_id, usuario_id):
    """RN02: exclusao local, sem prazo. A mensagem continua para os outros."""
    banco().mensagens.update_one(
        {"_id": mensagem_id}, {"$addToSet": {"oculta_para": usuario_id}}
    )


# ---------------------------------------------------------------------------
# RF03 - reacoes
# ---------------------------------------------------------------------------

def reagir(mensagem_id, usuario_id, emoji):
    """
    Duas sentencas idempotentes, sem leitura seguida de escrita, o que evita a
    anomalia de atualizacao perdida quando duas pessoas reagem ao mesmo tempo.

    1. Cria o emoji ja com o usuario, e so casa se o emoji ainda nao existir.
    2. Acrescenta o usuario a um emoji existente, sem duplicar ($addToSet).
    """
    colecao = banco().mensagens
    criou = colecao.update_one(
        {"_id": mensagem_id, "reacoes.emoji": {"$ne": emoji}},
        {"$push": {"reacoes": {"emoji": emoji, "usuarios": [usuario_id]}}},
    )
    if criou.modified_count == 0:
        colecao.update_one(
            {"_id": mensagem_id, "reacoes.emoji": emoji},
            {"$addToSet": {"reacoes.$.usuarios": usuario_id}},
        )
    return colecao.find_one({"_id": mensagem_id})


def remover_reacao(mensagem_id, usuario_id, emoji):
    colecao = banco().mensagens
    colecao.update_one(
        {"_id": mensagem_id, "reacoes.emoji": emoji},
        {"$pull": {"reacoes.$.usuarios": usuario_id}},
    )
    # Descarta o emoji que ficou sem ninguem.
    colecao.update_one(
        {"_id": mensagem_id}, {"$pull": {"reacoes": {"usuarios": {"$size": 0}}}}
    )
    return colecao.find_one({"_id": mensagem_id})


def alternar_reacao(mensagem_id, usuario_id, emoji):
    mensagem = banco().mensagens.find_one({"_id": mensagem_id})
    if mensagem is None:
        return None
    ja_reagiu = any(
        r["emoji"] == emoji and usuario_id in r.get("usuarios", [])
        for r in mensagem.get("reacoes", [])
    )
    if ja_reagiu:
        return remover_reacao(mensagem_id, usuario_id, emoji)
    return reagir(mensagem_id, usuario_id, emoji)


# ---------------------------------------------------------------------------
# RN03 - status de entrega e leitura, gravado pelo worker (assincrono)
# ---------------------------------------------------------------------------

def marcar_entregue(conversa_id, usuario_id):
    """
    writeConcern 1 = replicacao assincrona: confirma no primario e propaga em
    segundo plano. Perder um "entregue" e tolerado; a RN03 pede que isso nao
    bloqueie a interface.
    """
    colecao = banco().mensagens.with_options(write_concern=WriteConcern(w=1))
    resultado = colecao.update_many(
        {"conversa_id": conversa_id, "de": {"$ne": usuario_id}},
        {"$addToSet": {"status.entregue_a": usuario_id}},
    )
    return resultado.modified_count


def marcar_lida(conversa_id, usuario_id):
    """$addToSet torna a operacao idempotente: a fila pode entregar o mesmo
    evento duas vezes, e marcar "lido" de novo nao muda nada."""
    bd = banco()
    colecao = bd.mensagens.with_options(write_concern=WriteConcern(w=1))
    resultado = colecao.update_many(
        {"conversa_id": conversa_id, "de": {"$ne": usuario_id}},
        {"$addToSet": {"status.lida_por": usuario_id}},
    )
    bd.conversas.update_one(
        {"_id": conversa_id, "participantes.usuario_id": usuario_id},
        {
            "$set": {
                "participantes.$.nao_lidas": 0,
                "participantes.$.ultima_leitura": agora(),
            }
        },
    )
    return resultado.modified_count


# ---------------------------------------------------------------------------
# Consultas auxiliares da interface
# ---------------------------------------------------------------------------

def listar_usuarios():
    return list(banco().usuarios.find().sort("nome", ASCENDING))


def buscar_usuario(usuario_id):
    return banco().usuarios.find_one({"_id": usuario_id})


def buscar_conversa(conversa_id):
    return banco().conversas.find_one({"_id": conversa_id})


def participa(conversa, usuario_id):
    if not conversa:
        return False
    return any(p["usuario_id"] == usuario_id for p in conversa.get("participantes", []))


def mapa_de_nomes():
    return {u["_id"]: u["nome"] for u in banco().usuarios.find({}, {"nome": 1})}


# ---------------------------------------------------------------------------
# Diagnostico: explain() das consultas criticas (secao 4.4)
# ---------------------------------------------------------------------------

def explicar_consultas(conversa_id, usuario_id):
    """
    Executa Q1 a Q5 com explain("executionStats") para demonstrar, ao vivo,
    que cada plano usa IXSCAN (e nao COLLSCAN) e que o numero de documentos
    examinados fica proximo do numero de documentos devolvidos.
    """
    bd = banco()
    saida = []

    def resumir(nome, descricao, indice_esperado, explicacao):
        stats = _procurar(explicacao, "executionStats") or {}
        saida.append(
            {
                "consulta": nome,
                "descricao": descricao,
                "indice_esperado": indice_esperado,
                "estagio": estagio_de(explicacao),
                "indice_usado": indice_de(explicacao),
                "devolvidos": stats.get("nReturned"),
                "examinados": stats.get("totalDocsExamined"),
                "chaves_examinadas": stats.get("totalKeysExamined"),
                "ms": stats.get("executionTimeMillis"),
            }
        )

    resumir(
        "Q1", "50 mensagens mais recentes da conversa", "ix_msg_conv_ts",
        bd.command("explain", {
            "find": "mensagens",
            "filter": filtro_q1(conversa_id),
            "sort": {"ts": -1},
            "limit": 50,
        }, verbosity="executionStats"),
    )

    resumir(
        "Q2", "conversas do usuario, por atividade", "ix_conv_user_ts",
        bd.command("explain", {
            "aggregate": "conversas",
            "pipeline": pipeline_q2(usuario_id),
            "cursor": {},
        }, verbosity="executionStats"),
    )

    resumir(
        "Q3", "galeria de midias da conversa", "ix_msg_conv_tipo_ts",
        bd.command("explain", {
            "find": "mensagens",
            "filter": filtro_q3(conversa_id),
            "sort": {"ts": -1},
            "limit": 30,
        }, verbosity="executionStats"),
    )

    resumir(
        "Q4", "mensagem ja gravada? (reenvio)", "ux_msg_client",
        bd.command("explain", {
            "find": "mensagens",
            "filter": filtro_q4(conversa_id, "cli-0007"),
        }, verbosity="executionStats"),
    )

    uma = bd.mensagens.find_one({"conversa_id": conversa_id})
    resumir(
        "Q5", "pode apagar para todos? (RN02)", "_id_",
        bd.command("explain", {
            "find": "mensagens",
            "filter": {
                "_id": uma["_id"] if uma else None,
                "ts": {"$gte": agora() - JANELA_APAGAR},
            },
        }, verbosity="executionStats"),
    )
    return saida


def _procurar(no, chave):
    """
    Procura a primeira ocorrencia de uma chave em qualquer nivel do explain.

    O formato do explain muda conforme o comando: um find traz queryPlanner no
    topo, enquanto um aggregate pode embrulhar tudo dentro de stages[0].$cursor.
    Percorrer a arvore inteira evita depender desse detalhe.
    """
    if isinstance(no, dict):
        if chave in no:
            return no[chave]
        for valor in no.values():
            achado = _procurar(valor, chave)
            if achado is not None:
                return achado
    elif isinstance(no, list):
        for item in no:
            achado = _procurar(item, chave)
            if achado is not None:
                return achado
    return None


def estagio_de(explicacao):
    """IXSCAN (usou indice) ou COLLSCAN (varreu a colecao)."""
    if _procurar(explicacao, "indexName") is not None:
        return "IXSCAN"
    plano = _procurar(explicacao, "winningPlan")
    if plano is not None and _procurar(plano, "stage") == "COLLSCAN":
        return "COLLSCAN"
    texto = str(explicacao)
    if "IXSCAN" in texto:
        return "IXSCAN"
    if "COLLSCAN" in texto:
        return "COLLSCAN"
    return "?"


def indice_de(explicacao):
    return _procurar(explicacao, "indexName") or "-"
