"""
Programa principal do nó do ledger.

    python -m ledger.servidor_no

Variáveis de ambiente:
    EMPRESA        nome do validador (vaijunto | expresso | rotasul)
    PORTA_LEDGER   porta HTTP do nó (padrão 9000)
    DADOS_LEDGER   pasta da cadeia local (padrão dados/no-<empresa>)
    REDE_LEDGER    pasta com genesis.json e chaves/ (padrão ledger/rede)
    PARES_LEDGER   nós das outras empresas, ex.:
                   expresso=http://127.0.0.1:9001,rotasul=http://127.0.0.1:9002

O gênese e as chaves dos validadores são gerados UMA vez para a rede
(python -m ledger.gerar_rede) e distribuídos com o repositório — quem tem o
gênese consegue auditar a cadeia inteira sozinho.
"""

import json
import os

import uvicorn

from ledger.no import NoLedger
from ledger.rest_ledger import criar_api


def mapa_de_pares(texto: str) -> dict[str, str]:
    mapa = {}
    for parte in (texto or "").split(","):
        parte = parte.strip()
        if parte and "=" in parte:
            nome, url = parte.split("=", 1)
            mapa[nome.strip()] = url.strip()
    return mapa


def principal() -> None:
    empresa = os.environ.get("EMPRESA", "vaijunto").strip().lower()
    porta = int(os.environ.get("PORTA_LEDGER", "9000"))
    dados = os.environ.get("DADOS_LEDGER", os.path.join("dados", f"no-{empresa}"))
    rede = os.environ.get("REDE_LEDGER", os.path.join("ledger", "rede"))

    with open(os.path.join(rede, "genesis.json"), encoding="utf-8") as arquivo:
        genese = json.load(arquivo)
    with open(os.path.join(rede, "chaves", f"{empresa}.json"),
              encoding="utf-8") as arquivo:
        privada = json.load(arquivo)["privada"]

    pares = mapa_de_pares(os.environ.get("PARES_LEDGER", ""))
    no = NoLedger(empresa, dados, genese, privada, pares)
    no.iniciar()
    print(f"[{empresa}] nó do ledger na porta {porta} | altura "
          f"{no.cadeia.altura} | pares: {', '.join(pares) or 'nenhum'}",
          flush=True)
    uvicorn.run(criar_api(no), host="0.0.0.0", port=porta, log_level="warning")


if __name__ == "__main__":
    principal()
