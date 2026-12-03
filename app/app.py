"""RF02"""

import os
import uuid
from pathlib import Path

from bson import ObjectId
from bson.errors import InvalidId
from flask import (
    Flask, abort, jsonify, redirect, render_template, request,
    send_from_directory, session, url_for,
)
from flask_socketio import SocketIO, join_room
from werkzeug.utils import secure_filename

from . import armazenamento, db, seed, worker

EXTENSOES = {
    "imagem": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"},
    "audio": {".ogg", ".mp3", ".m4a", ".wav", ".webm"},
    "documento": {".pdf", ".txt", ".csv", ".zip", ".docx", ".xlsx", ".pptx"},
}
LIMITE_UPLOAD = 16 * 1024 * 1024

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "igarape-poc")
app.config["MAX_CONTENT_LENGTH"] = LIMITE_UPLOAD
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")


def mensagem_para_json(mensagem, usuario_id, admin=None):
    if admin is None:
        admin = db.eh_admin(db.buscar_conversa(mensagem["conversa_id"]), usuario_id)
    apagada = mensagem.get("apagada")
    return {
        "id": str(mensagem["_id"]),
        "conversa_id": mensagem["conversa_id"],
        "de": mensagem["de"],
        "ts": mensagem["ts"].isoformat(),
        "tipo": mensagem["tipo"],
        "conteudo": {} if apagada else mensagem.get("conteudo", {}),
        "reacoes": [
            {"emoji": r["emoji"], "total": len(r.get("usuarios", [])),
             "eu": usuario_id in r.get("usuarios", [])}
            for r in mensagem.get("reacoes", [])
        ],
        "status": mensagem.get("status", {"entregue_a": [], "lida_por": []}),
        "apagada": bool(apagada),
        "minha": mensagem["de"] == usuario_id,
        "pode_apagar": db.pode_apagar_para_todos(mensagem, usuario_id, admin),
    }


def usuario_atual():
    return session.get("usuario_id")


def exige_login():
    usuario_id = usuario_atual()
    if not usuario_id:
        abort(401)
    return usuario_id


def publicar_status(tipo, conversa_id, usuario_id):
    """RN03"""
    worker.publicar({"tipo": tipo, "conversa_id": conversa_id, "usuario_id": usuario_id})


def sala_do_usuario(usuario_id):
    return f"usuario:{usuario_id}"


def salas_dos_participantes(conversa_id):
    return [sala_do_usuario(p["usuario_id"])
            for p in db.buscar_conversa(conversa_id)["participantes"]]


def exige_participante(conversa_id, usuario_id):
    conversa = db.buscar_conversa(conversa_id)
    if not db.participa(conversa, usuario_id):
        abort(403)
    return conversa


def para_object_id(valor):
    try:
        return ObjectId(valor)
    except (InvalidId, TypeError):
        abort(400, "Identificador de mensagem invalido.")


@app.route("/")
def inicio():
    if not usuario_atual():
        return redirect(url_for("login"))
    return redirect(url_for("conversas"))


@app.route("/login", methods=["GET", "POST"])
def login():
    erro = None
    if request.method == "POST":
        usuario_id = db.autenticar(request.form.get("telefone"), request.form.get("senha"))
        if usuario_id:
            session.clear()
            session["usuario_id"] = usuario_id
            return redirect(url_for("conversas"))
        erro = "Telefone ou senha incorretos."
    demo = [u for u in db.listar_usuarios() if u["_id"].startswith("usr-000")]
    return render_template("login.html", usuarios=demo, erro=erro,
                           senha_demo=db.SENHA_DEMO)


@app.route("/cadastro", methods=["GET", "POST"])
def cadastro():
    erro = None
    if request.method == "POST":
        try:
            usuario_id = db.cadastrar_usuario(
                request.form.get("nome"), request.form.get("telefone"),
                request.form.get("senha"))
            session.clear()
            session["usuario_id"] = usuario_id
            return redirect(url_for("conversas"))
        except ValueError as e:
            erro = str(e)
    return render_template("cadastro.html", erro=erro)


@app.route("/sair")
def sair():
    session.clear()
    return redirect(url_for("login"))


def lista_lateral(usuario_id):
    """Q2"""
    conversas = db.q2_conversas(usuario_id)
    # RN03
    for c in conversas:
        if c.get("nao_lidas"):
            publicar_status("entregue", c["_id"], usuario_id)
    return {
        "conversas": conversas,
        "total_nao_lidas": db.total_nao_lidas(usuario_id),
    }


@app.route("/conversas")
def conversas():
    usuario_id = exige_login()
    return render_template(
        "conversas.html",
        usuario=db.buscar_usuario(usuario_id),
        nomes=db.mapa_de_nomes(),
        **lista_lateral(usuario_id),
    )


@app.route("/grupo/novo", methods=["GET", "POST"])
def novo_grupo():
    """RF02"""
    usuario_id = exige_login()
    erro = None
    if request.method == "POST":
        try:
            conversa_id = db.criar_grupo(
                request.form.get("nome", ""), usuario_id,
                request.form.getlist("membros"),
            )
            return redirect(url_for("conversa", conversa_id=conversa_id))
        except ValueError as e:
            erro = str(e)
    return render_template(
        "grupo.html",
        usuario=db.buscar_usuario(usuario_id),
        outros=[u for u in db.listar_usuarios() if u["_id"] != usuario_id],
        nomes=db.mapa_de_nomes(),
        erro=erro,
        **lista_lateral(usuario_id),
    )


@app.route("/conversa/<conversa_id>")
def conversa(conversa_id):
    usuario_id = exige_login()
    conversa = exige_participante(conversa_id, usuario_id)
    return render_template(
        "chat.html",
        usuario=db.buscar_usuario(usuario_id),
        conversa=conversa,
        admin=db.eh_admin(conversa, usuario_id),
        nomes=db.mapa_de_nomes(),
        **lista_lateral(usuario_id),
    )


@app.route("/conversa/nova", methods=["POST"])
def nova_conversa():
    usuario_id = exige_login()
    try:
        conversa_id = db.abrir_individual(usuario_id, request.form.get("outro"))
    except ValueError as e:
        abort(400, str(e))
    return redirect(url_for("conversa", conversa_id=conversa_id))


def tirar_da_sala(conversa_id, usuario_id):
    sala = sala_do_usuario(usuario_id)
    for sid, _ in list(socketio.server.manager.get_participants("/", sala)):
        socketio.server.leave_room(sid, conversa_id, namespace="/")
    socketio.emit("removido_do_grupo", {"conversa_id": conversa_id}, to=sala)


@app.route("/conversa/<conversa_id>/grupo", methods=["GET", "POST"])
def gerir_grupo(conversa_id):
    usuario_id = exige_login()
    conversa = exige_participante(conversa_id, usuario_id)
    if conversa["tipo"] != "grupo":
        abort(404)
    erro = None
    if request.method == "POST":
        acao = request.form.get("acao")
        alvo = request.form.get("alvo")
        try:
            if acao == "renomear":
                db.renomear_grupo(conversa_id, usuario_id, request.form.get("nome", ""))
            elif acao == "adicionar":
                db.adicionar_participante(conversa_id, usuario_id, alvo)
            elif acao == "promover":
                db.promover_participante(conversa_id, usuario_id, alvo)
            elif acao == "remover":
                db.remover_participante(conversa_id, usuario_id, alvo)
                tirar_da_sala(conversa_id, alvo)
            elif acao == "sair":
                db.sair_do_grupo(conversa_id, usuario_id)
                tirar_da_sala(conversa_id, usuario_id)
                return redirect(url_for("conversas"))
            else:
                abort(400)
            return redirect(url_for("gerir_grupo", conversa_id=conversa_id))
        except ValueError as e:
            erro = str(e)
    dentro = {p["usuario_id"] for p in conversa["participantes"]}
    return render_template(
        "gerir_grupo.html",
        usuario=db.buscar_usuario(usuario_id),
        conversa=conversa,
        admin=db.eh_admin(conversa, usuario_id),
        fora=[u for u in db.listar_usuarios() if u["_id"] not in dentro],
        nomes=db.mapa_de_nomes(),
        erro=erro,
        **lista_lateral(usuario_id),
    )


@app.route("/conversa/<conversa_id>/midias")
def midias(conversa_id):
    usuario_id = exige_login()
    conversa = exige_participante(conversa_id, usuario_id)
    return render_template(
        "midias.html",
        usuario=db.buscar_usuario(usuario_id),
        conversa=conversa,
        midias=[mensagem_para_json(m, usuario_id) for m in db.q3_midias(conversa_id, usuario_id=usuario_id)],
        nomes=db.mapa_de_nomes(),
        **lista_lateral(usuario_id),
    )


@app.route("/diagnostico")
def diagnostico():
    usuario_id = exige_login()
    try:
        linhas = db.explicar_consultas("cnv-8f3a21", usuario_id)
        erro = None
    except Exception as e:
        linhas, erro = [], str(e)
    return render_template(
        "diagnostico.html",
        usuario=db.buscar_usuario(usuario_id),
        linhas=linhas,
        erro=erro,
        formatos=db.formatos_de_mensagem(),
        replicas=db.situacao_replicas(),
        nuvem=armazenamento.BUCKET,
        indices={
            "mensagens": sorted(db.banco().mensagens.index_information()),
            "conversas": sorted(db.banco().conversas.index_information()),
            "usuarios": sorted(db.banco().usuarios.index_information()),
        },
    )


@app.route("/midia/<path:nome>")
def servir_midia(nome):
    # RN01
    if armazenamento.na_nuvem():
        return redirect(armazenamento.url_temporaria(nome))
    return send_from_directory(armazenamento.PASTA, nome)


@app.get("/api/replicas")
def api_replicas():
    exige_login()
    try:
        return jsonify(db.situacao_replicas())
    except Exception:
        return jsonify({"nome": "eleicao", "nos": []}), 503


@app.post("/api/replicas/derrubar-primario")
def api_derrubar_primario():
    exige_login()
    if request.remote_addr != "127.0.0.1":
        abort(403)
    try:
        db.derrubar_primario()
    except ValueError as e:
        return jsonify({"erro": str(e)}), 409
    return "", 202


@app.get("/api/conversa/<conversa_id>/mensagens")
def api_mensagens(conversa_id):
    """Q1"""
    usuario_id = exige_login()
    exige_participante(conversa_id, usuario_id)

    antes_de = request.args.get("antes_de")
    corte = None
    if antes_de:
        from datetime import datetime
        corte = datetime.fromisoformat(antes_de)

    mensagens = db.q1_mensagens(conversa_id, antes_de=corte, limite=50,
                                usuario_id=usuario_id)
    mensagens.reverse()

    # RN03
    publicar_status("entregue", conversa_id, usuario_id)

    return jsonify({
        "mensagens": [mensagem_para_json(m, usuario_id) for m in mensagens],
        "tem_mais": len(mensagens) == 50,
    })


@app.post("/api/conversa/<conversa_id>/entregue")
def api_entregue(conversa_id):
    """RN03"""
    usuario_id = exige_login()
    exige_participante(conversa_id, usuario_id)
    publicar_status("entregue", conversa_id, usuario_id)
    return "", 202


@app.post("/api/conversa/<conversa_id>/lida")
def api_lida(conversa_id):
    """RN03"""
    usuario_id = exige_login()
    exige_participante(conversa_id, usuario_id)
    publicar_status("lida", conversa_id, usuario_id)
    return "", 202


@app.post("/api/conversa/<conversa_id>/mensagens")
def api_enviar(conversa_id):
    """RF01"""
    usuario_id = exige_login()
    exige_participante(conversa_id, usuario_id)

    tipo = request.form.get("tipo", "texto")
    if tipo not in db.TIPOS:
        abort(400, f"Tipo invalido: {tipo}")

    # RNF07, Q4
    client_msg_id = request.form.get("client_msg_id") or str(uuid.uuid4())

    if tipo == "texto":
        texto = (request.form.get("texto") or "").strip()
        if not texto:
            abort(400, "Mensagem vazia.")
        conteudo = {"texto": texto}

    elif tipo == "localizacao":
        try:
            conteudo = {
                "lat": float(request.form["lat"]),
                "lon": float(request.form["lon"]),
                "rotulo": (request.form.get("rotulo") or "").strip() or None,
            }
        except (KeyError, ValueError):
            abort(400, "Coordenadas invalidas.")

    else:
        conteudo = salvar_midia(tipo)

    mensagem, duplicada = db.enviar_mensagem(
        conversa_id, usuario_id, tipo, conteudo, client_msg_id
    )
    carga = mensagem_para_json(mensagem, usuario_id)

    if not duplicada:
        for p in db.buscar_conversa(conversa_id)["participantes"]:
            if p["usuario_id"] != usuario_id:
                socketio.emit("mensagem_recebida", {"conversa_id": conversa_id},
                              room=sala_do_usuario(p["usuario_id"]))
        # RF02
        socketio.emit("mensagem_nova", {"conversa_id": conversa_id, "mensagem": carga},
                      to=[conversa_id, sala_do_usuario(usuario_id)])
    return jsonify({"mensagem": carga, "duplicada": duplicada})


def salvar_midia(tipo):
    """RN01"""
    arquivo = request.files.get("arquivo")
    if arquivo is None or not arquivo.filename:
        abort(400, "Nenhum arquivo enviado.")

    nome_original = secure_filename(arquivo.filename)
    extensao = Path(nome_original).suffix.lower()
    if extensao not in EXTENSOES[tipo]:
        abort(400, f"Extensao {extensao or '(vazia)'} nao aceita para {tipo}.")

    nome_destino = f"{uuid.uuid4().hex}{extensao}"
    conteudo = armazenamento.salvar(
        nome_destino, arquivo.read(), arquivo.mimetype or "application/octet-stream")
    conteudo["nome_arquivo"] = nome_original
    if tipo == "audio" and request.form.get("duracao_s"):
        try:
            conteudo["duracao_s"] = round(float(request.form["duracao_s"]), 1)
        except ValueError:
            pass
    if tipo == "imagem":
        for campo in ("largura", "altura"):
            if request.form.get(campo):
                try:
                    conteudo[campo] = int(float(request.form[campo]))
                except ValueError:
                    pass
    return conteudo


@app.post("/api/mensagem/<mensagem_id>/reacao")
def api_reagir(mensagem_id):
    """RF03"""
    usuario_id = exige_login()
    oid = para_object_id(mensagem_id)

    mensagem = db.banco().mensagens.find_one({"_id": oid})
    if mensagem is None:
        abort(404)
    exige_participante(mensagem["conversa_id"], usuario_id)

    emoji = (request.form.get("emoji") or "").strip()
    if not emoji:
        abort(400, "Emoji vazio.")

    atualizada = db.alternar_reacao(oid, usuario_id, emoji)
    socketio.emit(
        "mensagem_alterada",
        {"conversa_id": mensagem["conversa_id"], "mensagem_id": mensagem_id},
        room=mensagem["conversa_id"],
    )
    return jsonify({"mensagem": mensagem_para_json(atualizada, usuario_id)})


@app.post("/api/mensagem/<mensagem_id>/apagar")
def api_apagar(mensagem_id):
    """RN02"""
    usuario_id = exige_login()
    oid = para_object_id(mensagem_id)

    mensagem = db.banco().mensagens.find_one({"_id": oid})
    if mensagem is None:
        abort(404)
    exige_participante(mensagem["conversa_id"], usuario_id)

    apagou, motivo = db.apagar_para_todos(oid, usuario_id)
    if apagou:
        socketio.emit(
            "mensagem_alterada",
            {"conversa_id": mensagem["conversa_id"], "mensagem_id": mensagem_id},
            to=[mensagem["conversa_id"], *salas_dos_participantes(mensagem["conversa_id"])],
        )
    return jsonify({"apagou": apagou, "motivo": motivo}), (200 if apagou else 409)


@app.post("/api/mensagem/<mensagem_id>/apagar-para-mim")
def api_apagar_para_mim(mensagem_id):
    """RN02"""
    usuario_id = exige_login()
    oid = para_object_id(mensagem_id)

    mensagem = db.banco().mensagens.find_one({"_id": oid})
    if mensagem is None:
        abort(404)
    exige_participante(mensagem["conversa_id"], usuario_id)

    db.apagar_para_mim(oid, usuario_id)
    socketio.emit(
        "mensagem_alterada",
        {"conversa_id": mensagem["conversa_id"], "mensagem_id": mensagem_id},
        room=sala_do_usuario(usuario_id),
    )
    return jsonify({"apagou": True})


@app.get("/api/mensagem/<mensagem_id>")
def api_mensagem(mensagem_id):
    usuario_id = exige_login()
    oid = para_object_id(mensagem_id)
    mensagem = db.banco().mensagens.find_one({"_id": oid})
    if mensagem is None or usuario_id in mensagem.get("oculta_para", []):
        abort(404)
    exige_participante(mensagem["conversa_id"], usuario_id)
    return jsonify({"mensagem": mensagem_para_json(mensagem, usuario_id)})


# RF02

@socketio.on("connect")
def ao_conectar():
    usuario_id = session.get("usuario_id")
    if usuario_id:
        join_room(sala_do_usuario(usuario_id))


@socketio.on("entrar")
def ao_entrar(dados):
    conversa_id = (dados or {}).get("conversa_id")
    usuario_id = session.get("usuario_id")
    if not conversa_id or not usuario_id:
        return
    if db.participa(db.buscar_conversa(conversa_id), usuario_id):
        join_room(conversa_id)


def emitir_status(conversa_id, carga):
    salas = [conversa_id]
    if carga["tipo"] == "lida":
        salas.append(sala_do_usuario(carga["usuario_id"]))
    socketio.emit("status_atualizado", carga, to=salas)


def preparar():
    armazenamento.copiar_exemplos()
    db.conectar()
    db.aplicar_validador()
    db.criar_indices()
    seed.semear()
    db.garantir_senhas()
    worker.iniciar(emitir=emitir_status)


preparar()


if __name__ == "__main__":
    socketio.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)),
                 allow_unsafe_werkzeug=True)
