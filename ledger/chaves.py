"""
Identidade e assinatura digital (Ed25519).

Cada participante (passageiro, motorista ou nó de empresa) possui um par de
chaves: a PRIVADA assina as suas operações e nunca sai de quem a gerou; a
PÚBLICA é o próprio "endereço" do participante no ledger (64 caracteres
hexadecimais). Qualquer nó verifica a autoria de uma operação com o endereço,
sem segredo compartilhado — é isso que impede gastar créditos alheios,
reservar em nome de outro ou avaliar se passando por quem não viajou.

A biblioteca `cryptography` entra só nas primitivas (gerar/assinar/verificar),
uso liberado pelo enunciado; todo o resto do ledger é implementação própria.
"""

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)


def gerar_par() -> tuple[str, str]:
    """Gera (chave_privada_hex, endereco). O endereço É a chave pública."""
    privada = Ed25519PrivateKey.generate()
    privada_hex = privada.private_bytes(
        Encoding.Raw, PrivateFormat.Raw, NoEncryption()).hex()
    endereco = privada.public_key().public_bytes(
        Encoding.Raw, PublicFormat.Raw).hex()
    return privada_hex, endereco


def endereco_de(privada_hex: str) -> str:
    """Deriva o endereço (chave pública) a partir da chave privada."""
    privada = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(privada_hex))
    return privada.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()


def assinar(privada_hex: str, mensagem: bytes) -> str:
    privada = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(privada_hex))
    return privada.sign(mensagem).hex()


def verificar(endereco: str, mensagem: bytes, assinatura_hex: str) -> bool:
    """True se `assinatura_hex` foi feita pela chave privada de `endereco`."""
    try:
        publica = Ed25519PublicKey.from_public_bytes(bytes.fromhex(endereco))
        publica.verify(bytes.fromhex(assinatura_hex), mensagem)
        return True
    except (InvalidSignature, ValueError):
        return False
