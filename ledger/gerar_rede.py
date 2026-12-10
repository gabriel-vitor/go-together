"""
Gera a REDE do consórcio: o bloco gênese e as chaves dos nós validadores.

    python -m ledger.gerar_rede [--pasta ledger/rede]

Roda UMA única vez na fundação do consórcio. O genesis.json (endereços dos
validadores + regras acordadas) é público e viaja com o repositório: é ele
que permite a qualquer um validar a cadeia. As chaves privadas de cada nó
ficam em chaves/<empresa>.json — num consórcio real cada empresa gerararia e
guardaria a sua; no laboratório elas acompanham o repositório para permitir
subir a mesma rede em qualquer máquina (simplificação documentada no README).
"""

import argparse
import json
import os
import time

from ledger import bloco as modulo_bloco
from ledger import chaves

EMPRESAS = ("vaijunto", "expresso", "rotasul")
REGRAS = {
    "credito_inicial": 50_000,        # 500,00 VJC no cadastro
    "prazo_cancelamento": 12 * 3600,  # antecedência p/ devolução integral
    "retencao_tardia_pct": 30,        # % por trecho retida no cancel. tardio
    "quorum": 2,                      # assinaturas de validadores por bloco
}


def principal() -> None:
    analisador = argparse.ArgumentParser(description=__doc__)
    analisador.add_argument("--pasta", default=os.path.join("ledger", "rede"))
    analisador.add_argument("--forcar", action="store_true",
                            help="sobrescreve uma rede existente")
    argumentos = analisador.parse_args()

    caminho_genese = os.path.join(argumentos.pasta, "genesis.json")
    if os.path.exists(caminho_genese) and not argumentos.forcar:
        raise SystemExit(f"{caminho_genese} já existe — a rede é gerada uma "
                         "única vez (use --forcar para recriar, o que "
                         "INVALIDA qualquer cadeia existente)")

    os.makedirs(os.path.join(argumentos.pasta, "chaves"), exist_ok=True)
    validadores = {}
    for empresa in EMPRESAS:
        privada, endereco = chaves.gerar_par()
        validadores[empresa] = endereco
        with open(os.path.join(argumentos.pasta, "chaves", f"{empresa}.json"),
                  "w", encoding="utf-8") as arquivo:
            json.dump({"empresa": empresa, "privada": privada,
                       "endereco": endereco}, arquivo, indent=2)
        print(f"  {empresa}: {endereco}")

    genese = modulo_bloco.criar_genese(validadores, REGRAS, int(time.time()))
    with open(caminho_genese, "w", encoding="utf-8") as arquivo:
        json.dump(genese, arquivo, indent=2, ensure_ascii=False)
    print(f"gênese gravado em {caminho_genese} (hash {genese['hash'][:16]}...)")


if __name__ == "__main__":
    principal()
