"""
Transações do ledger.

Toda operação de valor ou de reputação é uma TRANSAÇÃO: um registro assinado
pelo autor, identificado pelo hash SHA-256 do seu conteúdo canônico (JSON com
chaves ordenadas). Mudou um byte, muda o id; assinatura é sobre o id, então
não existe transação "editada" — só uma transação diferente, que precisaria
de nova assinatura do autor.

Tipos:
  emissao        nó validador credita o valor inicial a um usuário recém-cadastrado
  transferencia  movimentação direta de créditos entre dois endereços
  compromisso    passageiro trava os créditos de um itinerário (escrow da reserva)
  liberacao      escrow pago aos motoristas (fim da viagem), tudo-ou-nada
  cancelamento   escrow desfeito pela REGRA DA REDE (devolução/retenção por prazo)
  reputacao      avaliação, denúncia ou ausência, vinculada ao usuário alvo

Valores monetários são INTEIROS em centavos de VJC (a moeda do consórcio),
para não herdar erros de arredondamento do ponto flutuante.

Contra repetição (replay), cada transação carrega um `nonce`: o número de
sequência do autor (1, 2, 3...). O ledger só aceita o próximo da sequência,
então reapresentar uma transação antiga — o gasto duplo mais barato — falha.
"""

import hashlib
import json
import time

from ledger import chaves

CAMPOS = ("tipo", "autor", "nonce", "dados", "timestamp")


def canonico(obj) -> bytes:
    """Serialização canônica: JSON com chaves ordenadas, sem espaços.
    Todos os nós produzem exatamente os mesmos bytes para o mesmo conteúdo —
    pré-requisito para hashes e assinaturas iguais em máquinas diferentes."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def _id_de(tx: dict) -> str:
    return hashlib.sha256(canonico({c: tx[c] for c in CAMPOS})).hexdigest()


def nova(tipo: str, autor: str, nonce: int, dados: dict,
         timestamp: int | None = None) -> dict:
    tx = {"tipo": tipo, "autor": autor, "nonce": int(nonce),
          "dados": dados,
          "timestamp": int(time.time()) if timestamp is None else int(timestamp)}
    tx["id"] = _id_de(tx)
    return tx


def assinar(tx: dict, privada_hex: str) -> dict:
    """Assina o id da transação com a chave privada do AUTOR."""
    tx["assinatura"] = chaves.assinar(privada_hex, bytes.fromhex(tx["id"]))
    return tx


def bem_formada(tx: dict) -> bool:
    """Estrutura íntegra: campos presentes, id correto e assinatura do autor
    válida. (As regras de negócio ficam no estado — ver estado_ledger.py.)"""
    try:
        if any(c not in tx for c in CAMPOS) or "id" not in tx or "assinatura" not in tx:
            return False
        if tx["id"] != _id_de(tx):
            return False
        return chaves.verificar(tx["autor"], bytes.fromhex(tx["id"]),
                                tx["assinatura"])
    except (TypeError, ValueError, KeyError):
        return False
