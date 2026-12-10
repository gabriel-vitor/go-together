"""
Blocos da cadeia.

Um bloco agrupa transações e se prende ao anterior pelo hash: o campo
`anterior` do bloco N é o hash do bloco N-1, e o hash de N cobre TODO o seu
conteúdo (transações inclusive). Alterar uma transação antiga muda o hash do
bloco dela, o que invalida o campo `anterior` do seguinte, e assim por diante
— adulterar o passado exige reescrever a cadeia inteira dali em diante, e
ainda assim as novas versões não teriam as assinaturas do quórum.

Numa rede PERMISSIONADA como a do consórcio, quem dá validade ao bloco não é
prova de trabalho: é a assinatura dos VALIDADORES (os nós das empresas,
listados no bloco gênese). Um bloco só entra na cadeia com pelo menos
`quorum` assinaturas de validadores distintos sobre o seu hash — a maioria
das empresas atesta aquele conteúdo, e um nó sozinho não fabrica história.
"""

import hashlib

from ledger import chaves, transacao

HASH_ZERO = "0" * 64
CAMPOS_HASH = ("indice", "anterior", "timestamp", "proponente",
               "transacoes", "config")


def calcular_hash(bloco: dict) -> str:
    conteudo = {c: bloco.get(c) for c in CAMPOS_HASH}
    return hashlib.sha256(transacao.canonico(conteudo)).hexdigest()


def criar(indice: int, anterior: str, timestamp: int, proponente: str,
          transacoes: list[dict], config: dict | None = None) -> dict:
    bloco = {"indice": int(indice), "anterior": anterior,
             "timestamp": int(timestamp), "proponente": proponente,
             "transacoes": list(transacoes), "config": config,
             "assinaturas": {}}
    bloco["hash"] = calcular_hash(bloco)
    return bloco


def criar_genese(validadores: dict[str, str], regras: dict,
                 timestamp: int) -> dict:
    """Bloco 0: a ATA DE FUNDAÇÃO do consórcio. Carrega os endereços dos nós
    validadores e as regras acordadas (emissão, prazos, retenção, quórum).
    É distribuído junto com o software — quem tem o gênese certo consegue
    validar a cadeia inteira sozinho."""
    return criar(indice=0, anterior=HASH_ZERO, timestamp=timestamp,
                 proponente="genese", transacoes=[],
                 config={"validadores": dict(validadores),
                         "regras": dict(regras)})


def assinar(bloco: dict, empresa: str, privada_hex: str) -> dict:
    """Validador atesta o bloco: assinatura Ed25519 sobre o hash."""
    bloco["assinaturas"][empresa] = chaves.assinar(
        privada_hex, bytes.fromhex(bloco["hash"]))
    return bloco


def assinaturas_validas(bloco: dict, validadores: dict[str, str]) -> set[str]:
    """Empresas validadoras cuja assinatura sobre o hash do bloco confere."""
    confirmadas = set()
    for empresa, assinatura in (bloco.get("assinaturas") or {}).items():
        endereco = validadores.get(empresa)
        if endereco and chaves.verificar(endereco, bytes.fromhex(bloco["hash"]),
                                         assinatura):
            confirmadas.add(empresa)
    return confirmadas
