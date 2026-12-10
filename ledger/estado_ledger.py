"""
Estado derivado do ledger e as REGRAS DO CONSÓRCIO.

O estado (saldos, compromissos, reputação) nunca é armazenado como verdade à
parte: ele é SEMPRE o resultado de reaplicar as transações da cadeia, na ordem
dos blocos. Dois nós com a mesma cadeia chegam, byte a byte, ao mesmo estado —
é isso que permite auditar um saldo sem confiar no servidor de empresa alguma.

Este módulo também é o "contrato" da rede: as regras de negócio (quem pode
emitir, quando um cancelamento devolve tudo, quanto é retido num cancelamento
tardio) são código que TODO nó executa ao validar um bloco. Não é o servidor
da empresa que decide a devolução: é a regra, avaliada por todos, contra o
tempo do BLOCO (consensuado), não contra o relógio de quem pediu.

As regras vêm do bloco gênese (config), acordadas pelo consórcio na criação
da rede:
  credito_inicial       centavos de VJC emitidos no cadastro de cada usuário
  prazo_cancelamento    antecedência mínima (s) para devolução integral
  retencao_tardia_pct   % de cada trecho retida para o motorista no atraso
  quorum                assinaturas de validadores exigidas por bloco
"""

import copy

from ledger import transacao

CATEGORIAS_REPUTACAO = ("avaliacao", "denuncia", "ausencia")


class ErroLedger(Exception):
    """Transação rejeitada pelas regras da rede (motivo na mensagem)."""


class EstadoLedger:
    def __init__(self, validadores: dict[str, str], regras: dict):
        # validadores: nome da empresa -> endereço do nó dela (do gênese)
        self.validadores = dict(validadores)
        self.regras = dict(regras)
        self.saldos: dict[str, int] = {}
        self.nonces: dict[str, int] = {}
        self.emitidos: set[str] = set()          # endereços que já receberam emissão
        self.escrows: dict[str, dict] = {}       # itinerario -> compromisso
        self.reputacao: dict[str, list] = {}     # endereço -> eventos públicos
        self._reputacao_vista: set[tuple] = set()  # (autor, alvo, itin, categoria)

    # ------------------------------------------------------------------
    def clonar(self) -> "EstadoLedger":
        return copy.deepcopy(self)

    def saldo_de(self, endereco: str) -> int:
        return self.saldos.get(endereco, 0)

    def reputacao_de(self, endereco: str) -> list:
        return list(self.reputacao.get(endereco, []))

    def _e_validador(self, endereco: str) -> bool:
        return endereco in self.validadores.values()

    # ------------------------------------------------------------------
    def aplicar(self, tx: dict, tempo_bloco: int) -> None:
        """Valida e aplica uma transação. Levanta ErroLedger se qualquer regra
        falhar — e aí o bloco inteiro que a contém é inválido."""
        if not transacao.bem_formada(tx):
            raise ErroLedger("transação malformada ou assinatura inválida")
        autor, dados = tx["autor"], tx["dados"]
        if not isinstance(dados, dict):
            raise ErroLedger("dados da transação devem ser um objeto")
        # Anti-replay: só o próximo número de sequência do autor é aceito.
        if tx["nonce"] != self.nonces.get(autor, 0) + 1:
            raise ErroLedger("nonce inválido (transação repetida ou fora de ordem)")

        aplicador = getattr(self, f"_aplicar_{tx['tipo']}", None)
        if aplicador is None:
            raise ErroLedger(f"tipo de transação desconhecido: {tx['tipo']}")
        aplicador(autor, dados, tempo_bloco)
        self.nonces[autor] = tx["nonce"]

    # ------------------------- tipos ----------------------------------
    def _aplicar_emissao(self, autor, dados, tempo_bloco):
        """Moeda só nasce no cadastro: valor fixo, emitido pelo nó validador
        da empresa do usuário, uma única vez por endereço."""
        destino, valor = dados.get("destino"), dados.get("valor")
        if not self._e_validador(autor):
            raise ErroLedger("apenas nós validadores emitem créditos")
        if valor != self.regras["credito_inicial"]:
            raise ErroLedger("emissão fora do valor acordado pelo consórcio")
        if not isinstance(destino, str) or not destino:
            raise ErroLedger("emissão sem destino")
        if destino in self.emitidos:
            raise ErroLedger("endereço já recebeu a emissão de cadastro")
        self.saldos[destino] = self.saldo_de(destino) + valor
        self.emitidos.add(destino)

    def _aplicar_transferencia(self, autor, dados, tempo_bloco):
        destino, valor = dados.get("destino"), dados.get("valor")
        if not isinstance(valor, int) or valor <= 0:
            raise ErroLedger("valor de transferência inválido")
        if not isinstance(destino, str) or destino == autor:
            raise ErroLedger("destino de transferência inválido")
        if self.saldo_de(autor) < valor:
            raise ErroLedger("saldo insuficiente")
        self.saldos[autor] -= valor
        self.saldos[destino] = self.saldo_de(destino) + valor

    def _aplicar_compromisso(self, autor, dados, tempo_bloco):
        """Escrow da reserva: os créditos saem do saldo do passageiro no ato
        da confirmação e ficam presos ao itinerário — nem do passageiro, nem
        dos motoristas, até a viagem concluir ou cancelar."""
        itinerario = dados.get("itinerario")
        trechos = dados.get("trechos")
        data_viagem = dados.get("data_viagem")
        if not isinstance(itinerario, str) or not itinerario:
            raise ErroLedger("compromisso sem identificador de itinerário")
        if itinerario in self.escrows:
            raise ErroLedger("itinerário já possui compromisso")
        if not isinstance(data_viagem, int):
            raise ErroLedger("data da viagem inválida")
        if not isinstance(trechos, list) or not trechos:
            raise ErroLedger("compromisso sem trechos")
        for t in trechos:
            if (not isinstance(t, dict) or not isinstance(t.get("valor"), int)
                    or t["valor"] <= 0 or not isinstance(t.get("motorista"), str)):
                raise ErroLedger("trecho de compromisso inválido")
            if t["motorista"] == autor:
                raise ErroLedger("passageiro não pode ser motorista do próprio trecho")
        total = sum(t["valor"] for t in trechos)
        if self.saldo_de(autor) < total:
            raise ErroLedger("saldo insuficiente para comprometer o itinerário")
        self.saldos[autor] -= total
        self.escrows[itinerario] = {
            "passageiro": autor, "total": total, "data_viagem": data_viagem,
            "trechos": [dict(t) for t in trechos], "status": "comprometido",
        }

    def _aplicar_liberacao(self, autor, dados, tempo_bloco):
        """Fim da viagem: o escrow é repartido entre TODOS os motoristas na
        mesma transação — não existe estado em que parte recebeu e parte não.
        Libera o passageiro (confirmando a conclusão) ou, passada a data da
        viagem, qualquer nó validador (liberação automática: o passageiro não
        consegue prender o pagamento dos motoristas para sempre)."""
        escrow = self.escrows.get(dados.get("itinerario") or "")
        if escrow is None:
            raise ErroLedger("itinerário sem compromisso")
        if escrow["status"] != "comprometido":
            raise ErroLedger(f"compromisso já {escrow['status']}")
        autorizado = (autor == escrow["passageiro"]
                      or (self._e_validador(autor)
                          and tempo_bloco > escrow["data_viagem"]))
        if not autorizado:
            raise ErroLedger("liberação só pelo passageiro ou, após a viagem, por um validador")
        for t in escrow["trechos"]:
            self.saldos[t["motorista"]] = self.saldo_de(t["motorista"]) + t["valor"]
        escrow["status"] = "liberado"

    def _aplicar_cancelamento(self, autor, dados, tempo_bloco):
        """Cancelamento aplicado PELA REDE: a devolução depende apenas da
        antecedência (tempo do bloco vs. data da viagem) e das regras do
        gênese — nenhum servidor de empresa decide. Cancelamento tardio
        retém a porcentagem acordada para os motoristas e registra, na mesma
        transação, o evento público de reputação do passageiro."""
        escrow = self.escrows.get(dados.get("itinerario") or "")
        if escrow is None:
            raise ErroLedger("itinerário sem compromisso")
        if escrow["status"] != "comprometido":
            raise ErroLedger(f"compromisso já {escrow['status']}")
        if autor != escrow["passageiro"]:
            raise ErroLedger("só o passageiro cancela a própria reserva")
        antecedencia = escrow["data_viagem"] - tempo_bloco
        devolucao = escrow["total"]
        if antecedencia < self.regras["prazo_cancelamento"]:
            pct = self.regras["retencao_tardia_pct"]
            for t in escrow["trechos"]:
                retido = t["valor"] * pct // 100
                self.saldos[t["motorista"]] = self.saldo_de(t["motorista"]) + retido
                devolucao -= retido
            self._registrar_reputacao(
                alvo=autor, autor="consorcio", itinerario=dados["itinerario"],
                categoria="cancelamento_tardio", quando=tempo_bloco)
        self.saldos[autor] = self.saldo_de(autor) + devolucao
        escrow["status"] = "cancelado"

    def _aplicar_reputacao(self, autor, dados, tempo_bloco):
        """Eventos de conduta: públicos, permanentes e presos ao ENDEREÇO do
        usuário — mudar de empresa não os apaga, e empresa nenhuma tem
        operação para removê-los (não existe transação de apagar)."""
        itinerario = dados.get("itinerario")
        alvo, categoria = dados.get("alvo"), dados.get("categoria")
        escrow = self.escrows.get(itinerario or "")
        if escrow is None:
            raise ErroLedger("reputação exige um itinerário registrado no ledger")
        if categoria not in CATEGORIAS_REPUTACAO:
            raise ErroLedger("categoria de reputação desconhecida")
        motoristas = {t["motorista"] for t in escrow["trechos"]}
        participantes = motoristas | {escrow["passageiro"]}
        if autor not in participantes or alvo not in participantes or autor == alvo:
            raise ErroLedger("autor e alvo precisam ser participantes distintos do itinerário")
        if categoria == "avaliacao":
            if autor != escrow["passageiro"] or alvo not in motoristas:
                raise ErroLedger("avaliação é do passageiro para um motorista")
            if escrow["status"] != "liberado":
                raise ErroLedger("só se avalia viagem concluída")
            if not isinstance(dados.get("nota"), int) or not 1 <= dados["nota"] <= 5:
                raise ErroLedger("nota deve ser inteira entre 1 e 5")
        elif categoria == "ausencia":
            if autor not in motoristas or alvo != escrow["passageiro"]:
                raise ErroLedger("ausência é registrada pelo motorista contra o passageiro")
            if tempo_bloco <= escrow["data_viagem"]:
                raise ErroLedger("ausência só após a data da viagem")
            if escrow["status"] == "cancelado":
                raise ErroLedger("itinerário cancelado não tem ausência")
        chave = (autor, alvo, itinerario, categoria)
        if chave in self._reputacao_vista:
            raise ErroLedger("evento de reputação repetido para o mesmo itinerário")
        self._reputacao_vista.add(chave)
        self._registrar_reputacao(
            alvo=alvo, autor=autor, itinerario=itinerario, categoria=categoria,
            quando=tempo_bloco, nota=dados.get("nota"),
            comentario=dados.get("comentario"))

    # ------------------------------------------------------------------
    def _registrar_reputacao(self, *, alvo, autor, itinerario, categoria,
                             quando, nota=None, comentario=None):
        evento = {"categoria": categoria, "autor": autor,
                  "itinerario": itinerario, "quando": quando}
        if nota is not None:
            evento["nota"] = nota
        if comentario:
            evento["comentario"] = str(comentario)[:280]
        self.reputacao.setdefault(alvo, []).append(evento)
