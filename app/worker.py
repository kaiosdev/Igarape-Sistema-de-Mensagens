"""
IGARAPE - worker de status (RN03).

A RN03 exige que o status de leitura seja atualizado de forma assincrona, sem
bloquear a interface nem a thread principal do chat. Na arquitetura descrita no
documento, o evento passa por uma fila Redis e e consumido por um processo
separado. Nesta prova de conceito a fila e uma Queue em memoria e o consumidor
e uma thread daemon: menos pecas para instalar, mesmo comportamento observavel
(quem envia nao espera a gravacao do status).
"""

import queue
import threading
import traceback

from . import db

fila = queue.Queue()
_emitir = None   # funcao injetada pelo app.py para avisar o navegador


def publicar(evento):
    """Chamado pelo caminho de envio. Retorna imediatamente."""
    fila.put(evento)


def _consumir():
    while True:
        evento = fila.get()
        try:
            tipo = evento.get("tipo")
            conversa_id = evento.get("conversa_id")
            usuario_id = evento.get("usuario_id")

            if tipo == "entregue":
                alteradas = db.marcar_entregue(conversa_id, usuario_id)
            elif tipo == "lida":
                alteradas = db.marcar_lida(conversa_id, usuario_id)
            else:
                alteradas = 0

            if alteradas and _emitir is not None:
                _emitir(conversa_id, {
                    "tipo": tipo,
                    "usuario_id": usuario_id,
                    "conversa_id": conversa_id,
                })
        except Exception:
            # Um evento com problema nao pode derrubar o worker.
            traceback.print_exc()
        finally:
            fila.task_done()


def iniciar(emitir=None):
    global _emitir
    _emitir = emitir
    thread = threading.Thread(target=_consumir, name="worker-status", daemon=True)
    thread.start()
    print("[worker] consumidor de status iniciado")
    return thread
