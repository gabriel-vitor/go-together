"""
A cadeia de blocos: validação completa e persistência.

A persistência é a própria cadeia (restrição do problema: sem banco de
dados): um arquivo JSONL com um bloco por linha, gravado com fsync antes de
o nó considerar o bloco aceito. Ao religar, o nó RECONSTRÓI tudo: relê os
blocos, reconfere cada hash, cada assinatura de quórum e reaplica cada
transação. Não existe "confiar no que estava no disco" — se alguém (inclusive
o operador do próprio nó) editou o arquivo, a reconstrução detecta e o nó se
recusa a usar a cadeia adulterada. É exatamente a demonstração pedida na
arguição: adulterar o histórico de um nó e ver a rede rejeitá-lo.
"""

import json
import os

from ledger import bloco as modulo_bloco
from ledger.estado_ledger import ErroLedger, EstadoLedger


class AdulteracaoDetectada(Exception):
    """Cadeia inválida: hash, assinatura ou transação não conferem."""

    def __init__(self, indice: int, motivo: str):
        self.indice = indice
        self.motivo = motivo
        super().__init__(f"bloco {indice}: {motivo}")


def validar(blocos: list[dict], genese_esperada: dict | None = None
            ) -> EstadoLedger:
    """Valida uma cadeia COMPLETA, do gênese ao topo, e devolve o estado
    derivado. Qualquer violação levanta AdulteracaoDetectada. Serve tanto
    para a cadeia local (ao religar) quanto para uma cadeia recebida de
    outro nó (sincronização): a verificação é a mesma, ninguém confia em
    ninguém."""
    if not blocos:
        raise AdulteracaoDetectada(0, "cadeia vazia")
    genese = blocos[0]
    if genese["indice"] != 0 or genese.get("config") is None:
        raise AdulteracaoDetectada(0, "bloco gênese ausente ou sem config")
    if genese["hash"] != modulo_bloco.calcular_hash(genese):
        raise AdulteracaoDetectada(0, "hash do gênese não confere")
    if genese_esperada is not None and genese["hash"] != genese_esperada["hash"]:
        raise AdulteracaoDetectada(0, "gênese diferente do acordado pelo consórcio")

    validadores = genese["config"]["validadores"]
    regras = genese["config"]["regras"]
    estado = EstadoLedger(validadores, regras)

    for n, b in enumerate(blocos[1:], start=1):
        if b["indice"] != n:
            raise AdulteracaoDetectada(n, "índice fora de sequência")
        if b["anterior"] != blocos[n - 1]["hash"]:
            raise AdulteracaoDetectada(n, "não encadeia com o hash do bloco anterior")
        if b["hash"] != modulo_bloco.calcular_hash(b):
            raise AdulteracaoDetectada(n, "conteúdo não corresponde ao hash (bloco editado)")
        confirmadas = modulo_bloco.assinaturas_validas(b, validadores)
        if len(confirmadas) < regras["quorum"]:
            raise AdulteracaoDetectada(
                n, f"assinaturas de quórum insuficientes ({len(confirmadas)}/{regras['quorum']})")
        for tx in b["transacoes"]:
            try:
                estado.aplicar(tx, b["timestamp"])
            except ErroLedger as exc:
                raise AdulteracaoDetectada(n, f"transação inválida: {exc}") from None
    return estado


class Cadeia:
    """Cadeia local de um nó, com estado derivado sempre em dia."""

    def __init__(self, caminho_arquivo: str, genese: dict | None = None):
        self.caminho_arquivo = caminho_arquivo
        self.blocos: list[dict] = []
        if os.path.exists(caminho_arquivo) and os.path.getsize(caminho_arquivo) > 0:
            self.blocos = self._ler_arquivo()
        elif genese is not None:
            self.blocos = [genese]
            self._regravar()
        else:
            raise ValueError("cadeia inexistente e nenhum gênese fornecido")
        # Reconstrução com verificação integral: religar = auditar a si mesmo.
        self.estado = validar(self.blocos, genese_esperada=genese)

    # ------------------------------------------------------------------
    @property
    def topo(self) -> dict:
        return self.blocos[-1]

    @property
    def altura(self) -> int:
        return len(self.blocos)

    @property
    def genese(self) -> dict:
        return self.blocos[0]

    @property
    def regras(self) -> dict:
        return self.genese["config"]["regras"]

    @property
    def validadores(self) -> dict[str, str]:
        return self.genese["config"]["validadores"]

    # ------------------------------------------------------------------
    def anexar(self, b: dict) -> None:
        """Valida o bloco contra o topo e o estado atual; só então persiste
        (fsync) e avança o estado. Bloco ruim não deixa rastro."""
        if b["indice"] != self.altura:
            raise AdulteracaoDetectada(b["indice"], "índice não é o próximo da cadeia")
        if b["anterior"] != self.topo["hash"]:
            raise AdulteracaoDetectada(b["indice"], "não encadeia com o topo local")
        if b["hash"] != modulo_bloco.calcular_hash(b):
            raise AdulteracaoDetectada(b["indice"], "conteúdo não corresponde ao hash")
        confirmadas = modulo_bloco.assinaturas_validas(b, self.validadores)
        if len(confirmadas) < self.regras["quorum"]:
            raise AdulteracaoDetectada(
                b["indice"],
                f"assinaturas de quórum insuficientes ({len(confirmadas)}/{self.regras['quorum']})")
        candidato = self.estado.clonar()
        for tx in b["transacoes"]:
            try:
                candidato.aplicar(tx, b["timestamp"])
            except ErroLedger as exc:
                raise AdulteracaoDetectada(b["indice"], f"transação inválida: {exc}") from None
        self._anexar_arquivo(b)
        self.blocos.append(b)
        self.estado = candidato

    def substituir(self, blocos: list[dict]) -> None:
        """Adota uma cadeia mais longa VÁLIDA (sincronização ao religar ou
        após partição). A validação integral vem antes de qualquer escrita."""
        if len(blocos) <= self.altura:
            raise ValueError("cadeia recebida não é mais longa que a local")
        estado = validar(blocos, genese_esperada=self.genese)
        self.blocos = [dict(b) for b in blocos]
        self.estado = estado
        self._regravar()

    # ----------------------- persistência -----------------------------
    def _ler_arquivo(self) -> list[dict]:
        blocos = []
        with open(self.caminho_arquivo, encoding="utf-8") as arquivo:
            for linha in arquivo:
                linha = linha.strip()
                if linha:
                    blocos.append(json.loads(linha))
        return blocos

    def _anexar_arquivo(self, b: dict) -> None:
        with open(self.caminho_arquivo, "a", encoding="utf-8") as arquivo:
            arquivo.write(json.dumps(b, ensure_ascii=False) + "\n")
            arquivo.flush()
            os.fsync(arquivo.fileno())

    def _regravar(self) -> None:
        os.makedirs(os.path.dirname(self.caminho_arquivo) or ".", exist_ok=True)
        temporario = self.caminho_arquivo + ".tmp"
        with open(temporario, "w", encoding="utf-8") as arquivo:
            for b in self.blocos:
                arquivo.write(json.dumps(b, ensure_ascii=False) + "\n")
            arquivo.flush()
            os.fsync(arquivo.fileno())
        os.replace(temporario, self.caminho_arquivo)
