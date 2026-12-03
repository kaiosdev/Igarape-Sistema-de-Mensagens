"""Uso: python scripts/replicaset.py iniciar | status | parar"""

import glob
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from pymongo import MongoClient
from pymongo.errors import PyMongoError

NOME = "igarape-local"
PORTAS = [int(p) for p in os.environ.get("RS_PORTAS", "27021,27022,27023").split(",")]
PASTA = Path(os.environ.get("RS_PASTA")
             or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "igarape-rs")
URL = ("mongodb://" + ",".join(f"127.0.0.1:{p}" for p in PORTAS)
       + f"/?replicaSet={NOME}")


def achar_mongod():
    caminho = os.environ.get("MONGOD") or shutil.which("mongod")
    if caminho:
        return caminho
    instalados = sorted(glob.glob("C:/Program Files/MongoDB/Server/*/bin/mongod.exe"))
    if not instalados:
        sys.exit("mongod nao encontrado. Defina a variavel MONGOD com o caminho.")
    return instalados[-1]


def no(porta, espera=1500):
    return MongoClient(f"mongodb://127.0.0.1:{porta}/?directConnection=true",
                       serverSelectionTimeoutMS=espera)


def de_pe(porta):
    try:
        no(porta).admin.command("ping")
        return True
    except PyMongoError:
        return False


def iniciar():
    mongod = achar_mongod()
    extra = {}
    if os.name == "nt":
        extra["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        extra["start_new_session"] = True

    for porta in PORTAS:
        if de_pe(porta):
            continue
        dados = PASTA / str(porta)
        dados.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(
            [mongod, "--replSet", NOME, "--port", str(porta), "--bind_ip", "127.0.0.1",
             "--dbpath", str(dados), "--logpath", str(PASTA / f"{porta}.log")],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **extra)
        print(f"no {porta} iniciando...")

    for porta in PORTAS:
        no(porta, 60000).admin.command("ping")

    try:
        no(PORTAS[0]).admin.command("replSetInitiate", {
            "_id": NOME,
            "members": [{"_id": i, "host": f"127.0.0.1:{p}"} for i, p in enumerate(PORTAS)],
        })
        print("replica set criado")
    except PyMongoError as erro:
        if "already initialized" not in str(erro):
            raise

    MongoClient(URL, serverSelectionTimeoutMS=60000).admin.command("ping")
    status()
    print("\nPara a aplicacao usar este conjunto (PowerShell):")
    print(f'  $env:MONGO_URL="{URL}"')


def status():
    for porta in PORTAS:
        if not de_pe(porta):
            print(f"{porta}: desligado")
            continue
        info = no(porta).admin.command("hello")
        print(f"{porta}: {'PRIMARIO' if info.get('isWritablePrimary') else 'secundario'}")


def parar():
    for porta in PORTAS:
        try:
            no(porta).admin.command("shutdown", force=True)
        except PyMongoError:
            pass
        print(f"{porta}: desligado")


if __name__ == "__main__":
    comando = sys.argv[1] if len(sys.argv) > 1 else "iniciar"
    {"iniciar": iniciar, "status": status, "parar": parar}[comando]()
