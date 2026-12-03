"""RN01"""

import io
import os
from pathlib import Path

PASTA = Path(os.environ.get("PASTA_MIDIA", "/dados/midia")).resolve()
PASTA.mkdir(parents=True, exist_ok=True)

BUCKET = os.environ.get("S3_BUCKET")
_s3 = None


def na_nuvem():
    return bool(BUCKET)


def _cliente():
    global _s3
    if _s3 is None:
        import boto3
        from botocore.config import Config
        _s3 = boto3.client(
            "s3",
            endpoint_url=os.environ.get("S3_ENDPOINT") or None,
            region_name=os.environ.get("S3_REGIAO") or "us-east-1",
            config=Config(signature_version="s3v4"),
        )
    return _s3


def salvar(nome, dados, mime):
    campos = {"url": f"/midia/{nome}", "mime": mime, "bytes": len(dados)}
    if na_nuvem():
        _cliente().upload_fileobj(io.BytesIO(dados), BUCKET, nome,
                                  ExtraArgs={"ContentType": mime})
        campos["objeto"] = f"s3://{BUCKET}/{nome}"
    else:
        (PASTA / nome).write_bytes(dados)
    return campos


def url_temporaria(nome):
    return _cliente().generate_presigned_url(
        "get_object", Params={"Bucket": BUCKET, "Key": nome}, ExpiresIn=3600)


def copiar_exemplos():
    origem = Path(__file__).parent / "exemplos"
    if not origem.is_dir():
        return
    mimes = {".svg": "image/svg+xml", ".wav": "audio/wav"}
    for arquivo in origem.iterdir():
        if na_nuvem() or not (PASTA / arquivo.name).exists():
            salvar(arquivo.name, arquivo.read_bytes(),
                   mimes.get(arquivo.suffix, "application/octet-stream"))
