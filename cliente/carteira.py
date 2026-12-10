"""
Carteira do usuário — onde mora a CHAVE PRIVADA.

A chave privada é gerada NO CLIENTE, no registro, e nunca é enviada a
servidor nenhum (nem ao da própria empresa): o servidor conhece apenas o
endereço (chave pública). Toda operação de valor ou reputação é assinada
aqui e viaja já assinada; o servidor da empresa apenas repassa ao nó do
ledger, que verifica a assinatura contra o endereço. Perder o arquivo da
carteira = perder o acesso aos créditos (como em qualquer blockchain).

Arquivos: <VAIJUNTO_CARTEIRAS>/<usuario>@<empresa>.json
(padrão ./carteiras — nos contêineres, um volume compartilhado pelos
clientes da máquina).
"""

import json
import os
import re

from ledger import chaves, transacao

PASTA_PADRAO = "carteiras"


def _caminho(usuario: str, empresa: str) -> str:
    pasta = os.environ.get("VAIJUNTO_CARTEIRAS", PASTA_PADRAO)
    nome = re.sub(r"[^a-zA-Z0-9_.@-]", "_", f"{usuario}@{empresa}.json")
    return os.path.join(pasta, nome)


def carregar(usuario: str, empresa: str) -> dict | None:
    caminho = _caminho(usuario, empresa)
    if not os.path.exists(caminho):
        return None
    with open(caminho, encoding="utf-8") as arquivo:
        return json.load(arquivo)


def criar_ou_carregar(usuario: str, empresa: str) -> dict:
    existente = carregar(usuario, empresa)
    if existente is not None:
        return existente
    privada, endereco = chaves.gerar_par()
    carteira = {"usuario": usuario, "empresa": empresa,
                "privada": privada, "endereco": endereco}
    caminho = _caminho(usuario, empresa)
    os.makedirs(os.path.dirname(caminho) or ".", exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as arquivo:
        json.dump(carteira, arquivo, indent=2)
    return carteira


def montar_tx(carteira: dict, tipo: str, dados: dict, nonce: int) -> dict:
    """Monta e ASSINA uma transação com a chave privada local."""
    return transacao.assinar(
        transacao.nova(tipo, carteira["endereco"], nonce, dados),
        carteira["privada"])


def centavos(valor: float) -> int:
    """Preço em reais (float do catálogo) -> centavos inteiros de VJC."""
    return round(round(float(valor), 2) * 100)


def vjc(valor_centavos: int) -> str:
    return f"{valor_centavos / 100:.2f} VJC"
