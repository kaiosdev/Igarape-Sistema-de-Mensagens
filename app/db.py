"""RF01, RF03, RN01, RN03, Q1, Q5"""

import os
import time
import uuid
from datetime import datetime, timedelta, timezone

from bson.codec_options import CodecOptions, DatetimeConversion
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.errors import ConnectionFailure, DuplicateKeyError, OperationFailure
from pymongo.write_concern import WriteConcern
from werkzeug.security import check_password_hash, generate_password_hash

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://localhost:27017/?replicaSet=rs0")
NOME_BANCO = os.environ.get("MONGO_DB", "igarape")

# RN02
JANELA_APAGAR = timedelta(minutes=15)

# RF01
TIPOS = ["texto", "imagem", "audio", "documento", "localizacao"]
TIPOS_MIDIA = ["imagem", "audio", "documento"]

_cliente = None


def agora():
    return datetime.now(timezone.utc)


def conectar(tentativas=30, espera=2):
    global _cliente
    if _cliente is not None:
        return _cliente
    ultimo_erro = None
    for tentativa in range(1, tentativas + 1):
        try:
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


def criar_indices():
    bd = banco()

    bd.usuarios.create_index([("telefone", ASCENDING)], unique=True, name="ux_telefone")

    # Q2
    bd.conversas.create_index(
        [("participantes.usuario_id", ASCENDING), ("ultima_mensagem.ts", DESCENDING)],
        name="ix_conv_user_ts",
    )

    # Q1
    bd.mensagens.create_index(
        [("conversa_id", ASCENDING), ("ts", DESCENDING)], name="ix_msg_conv_ts"
    )

    # Q4, RNF07
    bd.mensagens.create_index(
        [("conversa_id", ASCENDING), ("client_msg_id", ASCENDING)],
        unique=True,
        name="ux_msg_client",
    )

    # Q3
    bd.mensagens.create_index(
        [("conversa_id", ASCENDING), ("tipo", ASCENDING), ("ts", DESCENDING)],
        name="ix_msg_conv_tipo_ts",
    )

    return sorted(bd.mensagens.index_information())


def aplicar_validador():
    """RNF03"""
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
                    # RF01
                },
            }
        },
        "validationLevel": "moderate",
    })


# RF02

MAX_PARTICIPANTES = 256


def criar_grupo(nome, criador, membros):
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
        # Q2
        "ultima_mensagem": {"de": criador, "tipo": "texto",
                            "previa": "Grupo criado", "ts": momento},
    })
    return conversa_id


def abrir_individual(usuario_id, outro_id):
    bd = banco()
    if usuario_id == outro_id or not buscar_usuario(outro_id):
        raise ValueError("Escolha outra pessoa.")
    existente = bd.conversas.find_one({
        "tipo": "individual",
        "participantes.usuario_id": {"$all": [usuario_id, outro_id]},
    }, {"_id": 1})
    if existente:
        return existente["_id"]
    momento = agora()
    conversa_id = f"cnv-{uuid.uuid4().hex[:12]}"
    bd.conversas.insert_one({
        "_id": conversa_id, "tipo": "individual", "nome": None, "criada_em": momento,
        "participantes": [
            {"usuario_id": u, "papel": "membro", "nao_lidas": 0, "ultima_leitura": momento}
            for u in (usuario_id, outro_id)
        ],
        "ultima_mensagem": {"de": usuario_id, "tipo": "texto",
                            "previa": "Conversa iniciada", "ts": momento},
    })
    return conversa_id


def eh_admin(conversa, usuario_id):
    return bool(conversa) and conversa.get("tipo") == "grupo" and any(
        p["usuario_id"] == usuario_id and p.get("papel") == "admin"
        for p in conversa.get("participantes", []))


def _exigir_admin(conversa_id, usuario_id):
    if not eh_admin(buscar_conversa(conversa_id), usuario_id):
        raise ValueError("Apenas o administrador do grupo pode fazer isso.")


def renomear_grupo(conversa_id, admin_id, nome):
    _exigir_admin(conversa_id, admin_id)
    nome = nome.strip()
    if not nome:
        raise ValueError("Informe o nome do grupo.")
    banco().conversas.update_one({"_id": conversa_id}, {"$set": {"nome": nome[:60]}})


def adicionar_participante(conversa_id, admin_id, novo_id):
    _exigir_admin(conversa_id, admin_id)
    if not buscar_usuario(novo_id):
        raise ValueError("Usuario inexistente.")
    resultado = banco().conversas.update_one(
        {"_id": conversa_id,
         "participantes.usuario_id": {"$ne": novo_id},
         f"participantes.{MAX_PARTICIPANTES - 1}": {"$exists": False}},
        {"$push": {"participantes": {"usuario_id": novo_id, "papel": "membro",
                                     "nao_lidas": 0, "ultima_leitura": agora()}}},
    )
    if not resultado.modified_count:
        raise ValueError("A pessoa ja participa ou o grupo esta cheio.")


def promover_participante(conversa_id, admin_id, alvo_id):
    _exigir_admin(conversa_id, admin_id)
    banco().conversas.update_one(
        {"_id": conversa_id, "participantes.usuario_id": alvo_id},
        {"$set": {"participantes.$.papel": "admin"}})


def remover_participante(conversa_id, admin_id, alvo_id):
    _exigir_admin(conversa_id, admin_id)
    if alvo_id == admin_id:
        raise ValueError("Para sair, use Sair do grupo.")
    banco().conversas.update_one(
        {"_id": conversa_id}, {"$pull": {"participantes": {"usuario_id": alvo_id}}})


def sair_do_grupo(conversa_id, usuario_id):
    bd = banco()
    bd.conversas.update_one(
        {"_id": conversa_id, "tipo": "grupo"},
        {"$pull": {"participantes": {"usuario_id": usuario_id}}})
    bd.conversas.update_one(
        {"_id": conversa_id, "tipo": "grupo", "participantes.0": {"$exists": True},
         "participantes.papel": {"$ne": "admin"}},
        {"$set": {"participantes.0.papel": "admin"}})


SENHA_DEMO = "1234"


def normalizar_telefone(telefone):
    digitos = "".join(c for c in telefone or "" if c.isdigit())
    if len(digitos) in (10, 11):
        digitos = "55" + digitos
    return "+" + digitos


def cadastrar_usuario(nome, telefone, senha):
    nome = (nome or "").strip()
    telefone = normalizar_telefone(telefone)
    if not nome:
        raise ValueError("Informe o nome.")
    if len(telefone) < 13:
        raise ValueError("Informe o telefone com DDD.")
    if len(senha or "") < 4:
        raise ValueError("A senha precisa de pelo menos 4 caracteres.")
    usuario_id = f"usr-{uuid.uuid4().hex[:10]}"
    try:
        banco().usuarios.insert_one({
            "_id": usuario_id, "nome": nome[:60], "telefone": telefone,
            "senha_hash": generate_password_hash(senha)})
    except DuplicateKeyError:
        raise ValueError("Ja existe uma conta com esse telefone.")
    return usuario_id


def autenticar(telefone, senha):
    usuario = banco().usuarios.find_one({"telefone": normalizar_telefone(telefone)})
    if usuario and check_password_hash(usuario.get("senha_hash", ""), senha or ""):
        return usuario["_id"]
    return None


def garantir_senhas():
    bd = banco()
    for u in bd.usuarios.find({"senha_hash": {"$exists": False}}, {"_id": 1}):
        bd.usuarios.update_one(
            {"_id": u["_id"]},
            {"$set": {"senha_hash": generate_password_hash(SENHA_DEMO)}})


# RF01

def enviar_mensagem(conversa_id, de, tipo, conteudo, client_msg_id):
    """Q4"""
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

    # Q2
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


# Q1, RF01

def q1_mensagens(conversa_id, antes_de=None, limite=50, usuario_id=None):
    filtro = filtro_q1(conversa_id, antes_de, usuario_id)
    cursor = banco().mensagens.find(filtro).sort("ts", DESCENDING).limit(limite)
    return list(cursor)


def filtro_q1(conversa_id, antes_de=None, usuario_id=None):
    filtro = {"conversa_id": conversa_id}
    if antes_de is not None:
        filtro["ts"] = {"$lt": antes_de}
    return sem_ocultas(filtro, usuario_id)


def sem_ocultas(filtro, usuario_id):
    """RN02"""
    if usuario_id is not None:
        filtro["oculta_para"] = {"$ne": usuario_id}
    return filtro


# Q2, RF02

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


# Q3, RN01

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


# Q4, RNF07

def filtro_q4(conversa_id, client_msg_id):
    return {"conversa_id": conversa_id, "client_msg_id": client_msg_id}


def q4_buscar_por_client_id(conversa_id, client_msg_id):
    return banco().mensagens.find_one(filtro_q4(conversa_id, client_msg_id))


# Q5, RN02

def apagar_para_todos(mensagem_id, usuario_id):
    limite = agora() - JANELA_APAGAR
    alvo = banco().mensagens.find_one({"_id": mensagem_id}, {"conversa_id": 1})
    admin = bool(alvo) and eh_admin(buscar_conversa(alvo["conversa_id"]), usuario_id)
    filtro = {
        "_id": mensagem_id,
        "ts": {"$gte": limite},
        "apagada": None,
    }
    if not admin:
        filtro["de"] = usuario_id
    resultado = banco().mensagens.update_one(
        filtro,
        {
            "$set": {
                "apagada": {"em": agora(), "por": usuario_id, "escopo": "todos"},
                "conteudo": {},
            }
        },
    )
    if resultado.modified_count:
        mensagem = banco().mensagens.find_one({"_id": mensagem_id}, {"conversa_id": 1})
        # Q2
        banco().conversas.update_one(
            {"_id": mensagem["conversa_id"],
             "ultima_mensagem.mensagem_id": mensagem_id},
            {"$set": {"ultima_mensagem.previa": "Mensagem apagada"}},
        )
        return True, "apagada"

    mensagem = banco().mensagens.find_one({"_id": mensagem_id})
    if mensagem is None:
        return False, "Mensagem nao encontrada."
    if mensagem.get("apagada"):
        return False, "Esta mensagem ja foi apagada."
    if mensagem["de"] != usuario_id and not admin:
        return False, "Apenas o autor ou o administrador do grupo pode apagar para todos."
    return False, "Fora da janela de 15 minutos: so e possivel apagar no seu aparelho."


def pode_apagar_para_todos(mensagem, usuario_id, admin=False):
    """RN02"""
    if mensagem.get("apagada") or (mensagem["de"] != usuario_id and not admin):
        return False
    ts = mensagem["ts"]
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts >= agora() - JANELA_APAGAR


def apagar_para_mim(mensagem_id, usuario_id):
    """RN02"""
    banco().mensagens.update_one(
        {"_id": mensagem_id}, {"$addToSet": {"oculta_para": usuario_id}}
    )


# RF03

def reagir(mensagem_id, usuario_id, emoji):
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


# RN03

def marcar_entregue(conversa_id, usuario_id):
    """RN03"""
    colecao = banco().mensagens.with_options(write_concern=WriteConcern(w=1))
    resultado = colecao.update_many(
        {"conversa_id": conversa_id, "de": {"$ne": usuario_id}},
        {"$addToSet": {"status.entregue_a": usuario_id}},
    )
    return resultado.modified_count


def marcar_lida(conversa_id, usuario_id):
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


def listar_usuarios():
    return list(banco().usuarios.find({}, {"senha_hash": 0}).sort("nome", ASCENDING))


def buscar_usuario(usuario_id):
    return banco().usuarios.find_one({"_id": usuario_id}, {"senha_hash": 0})


def buscar_conversa(conversa_id):
    return banco().conversas.find_one({"_id": conversa_id})


def participa(conversa, usuario_id):
    if not conversa:
        return False
    return any(p["usuario_id"] == usuario_id for p in conversa.get("participantes", []))


def mapa_de_nomes():
    return {u["_id"]: u["nome"] for u in banco().usuarios.find({}, {"nome": 1})}


def explicar_consultas(conversa_id, usuario_id):
    """Q1, Q5"""
    bd = banco()
    saida = []

    def sem_indice(colecao, filtro):
        plano = bd.command("explain", {"find": colecao, "filter": filtro,
                                       "hint": {"$natural": 1}},
                           verbosity="executionStats")
        return (_procurar(plano, "executionStats") or {}).get("totalDocsExamined", 0)

    varredura = {
        "Q1": ("mensagens", filtro_q1(conversa_id)),
        "Q2": ("conversas", {"participantes.usuario_id": usuario_id}),
        "Q3": ("mensagens", filtro_q3(conversa_id)),
        "Q4": ("mensagens", filtro_q4(conversa_id, "cli-0007")),
        "Q5": ("mensagens", {"conversa_id": conversa_id, "client_msg_id": "cli-0119"}),
    }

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
                "sem_indice": sem_indice(*varredura[nome]),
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


def formatos_de_mensagem():
    """RF01"""
    return list(banco().mensagens.aggregate([
        {"$match": {"apagada": None}},
        {"$sort": {"ts": DESCENDING}},
        {"$group": {"_id": "$tipo", "total": {"$sum": 1},
                    "exemplo": {"$first": "$conteudo"}}},
        {"$sort": {"total": DESCENDING}},
    ]))


def situacao_replicas():
    try:
        estado = conectar().admin.command("replSetGetStatus", codec_options=CodecOptions(
            datetime_conversion=DatetimeConversion.DATETIME_AUTO,
            unicode_decode_error_handler="replace"))
    except OperationFailure:
        return {"nome": None, "nos": []}
    primario = next((m for m in estado["members"] if m["stateStr"] == "PRIMARY"), None)
    nos = []
    for m in estado["members"]:
        atraso = None
        if primario and m["stateStr"] == "SECONDARY" and m["health"] == 1:
            atraso = max(0, (primario["optimeDate"] - m["optimeDate"]).total_seconds())
        nos.append({"host": m["name"], "papel": m["stateStr"],
                    "vivo": m["health"] == 1, "atraso_s": atraso})
    return {"nome": estado["set"], "nos": nos}


def derrubar_primario():
    if situacao_replicas()["nome"] != "igarape-local":
        raise ValueError("Disponivel apenas no replica set local de demonstracao.")
    try:
        conectar().admin.command("shutdown", force=True, timeoutSecs=0)
    except ConnectionFailure:
        pass


def _procurar(no, chave):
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
