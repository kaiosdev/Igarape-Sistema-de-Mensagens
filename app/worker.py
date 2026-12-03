"""RN03"""

import queue
import threading
import traceback

from . import db

fila = queue.Queue()
_emitir = None


def publicar(evento):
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
