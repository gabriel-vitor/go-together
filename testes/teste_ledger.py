"""
Teste do núcleo do ledger (sem rede): identidade, moeda, escrow,
cancelamento, reputação e — o centro do Problema 3 — detecção de adulteração.

Execução:  python -m testes.teste_ledger
"""

import copy
import os
import tempfile

from ledger import bloco as modulo_bloco
from ledger import chaves, transacao
from ledger.cadeia import AdulteracaoDetectada, Cadeia, validar
from ledger.estado_ledger import ErroLedger, EstadoLedger

FALHAS = []


def checar(condicao: bool, mensagem: str) -> None:
    print(("  [ok] " if condicao else "  [FALHOU] ") + mensagem)
    if not condicao:
        FALHAS.append(mensagem)


def rejeita(estado, tx, tempo, mensagem) -> None:
    try:
        estado.aplicar(tx, tempo)
    except ErroLedger as exc:
        checar(True, f"{mensagem} (motivo: {exc})")
    else:
        checar(False, mensagem)


class Conta:
    """Participante de teste: par de chaves + numerador de nonce."""

    def __init__(self):
        self.privada, self.endereco = chaves.gerar_par()
        self.nonce = 0

    def tx(self, tipo, dados, timestamp, consumir=True):
        nonce = self.nonce + 1
        if consumir:
            self.nonce = nonce
        return transacao.assinar(
            transacao.nova(tipo, self.endereco, nonce, dados, timestamp),
            self.privada)


REGRAS = {"credito_inicial": 50_000, "prazo_cancelamento": 12 * 3600,
          "retencao_tardia_pct": 30, "quorum": 2}
T0 = 1_000_000  # relógio de teste (segundos)


def nova_rede():
    nos = {nome: Conta() for nome in ("vaijunto", "expresso", "rotasul")}
    validadores = {nome: conta.endereco for nome, conta in nos.items()}
    estado = EstadoLedger(validadores, REGRAS)
    return nos, validadores, estado


def cenario_1_identidade():
    print("\n[1] Identidade e assinatura")
    ana, mallory = Conta(), Conta()
    tx = ana.tx("transferencia", {"destino": mallory.endereco, "valor": 1}, T0)
    checar(transacao.bem_formada(tx), "transação assinada pelo autor é bem formada")
    roubada = dict(tx)
    roubada["assinatura"] = chaves.assinar(mallory.privada, bytes.fromhex(tx["id"]))
    checar(not transacao.bem_formada(roubada),
           "assinatura de OUTRA chave sobre a mesma transação é rejeitada")
    editada = copy.deepcopy(tx)
    editada["dados"]["valor"] = 999
    checar(not transacao.bem_formada(editada),
           "transação editada após assinada é rejeitada (id não confere)")


def cenario_2_moeda_e_gasto_duplo():
    print("\n[2] Moeda digital e gasto duplo")
    nos, _, estado = nova_rede()
    no = nos["vaijunto"]
    ana, bia = Conta(), Conta()
    estado.aplicar(no.tx("emissao", {"destino": ana.endereco,
                                     "valor": REGRAS["credito_inicial"]}, T0), T0)
    checar(estado.saldo_de(ana.endereco) == 50_000, "emissão de cadastro credita 500,00 VJC")
    rejeita(estado, no.tx("emissao", {"destino": ana.endereco,
                                      "valor": REGRAS["credito_inicial"]}, T0),
            T0, "segunda emissão para o mesmo endereço é rejeitada")
    rejeita(estado, ana.tx("emissao", {"destino": bia.endereco,
                                       "valor": REGRAS["credito_inicial"]}, T0, consumir=False),
            T0, "emissão por quem não é validador é rejeitada")

    paga = ana.tx("transferencia", {"destino": bia.endereco, "valor": 30_000}, T0)
    estado.aplicar(paga, T0)
    rejeita(estado, paga, T0,
            "REPLAY da mesma transferência é rejeitado (nonce já consumido)")
    rejeita(estado, ana.tx("transferencia", {"destino": bia.endereco, "valor": 30_000},
                           T0, consumir=False),
            T0, "gastar além do saldo é rejeitado (gasto duplo por saldo)")
    checar(estado.saldo_de(ana.endereco) == 20_000
           and estado.saldo_de(bia.endereco) == 30_000,
           "saldos finais consistentes (nada criado nem perdido)")


def _itinerario_comprometido(estado, nos, valor_trechos=(10_000, 8_000)):
    """Monta: ana com créditos + compromisso de um itinerário com 2 motoristas."""
    ana = Conta()
    motoristas = [Conta() for _ in valor_trechos]
    estado.aplicar(nos["vaijunto"].tx(
        "emissao", {"destino": ana.endereco, "valor": REGRAS["credito_inicial"]}, T0), T0)
    trechos = [{"motorista": m.endereco, "valor": v, "carona": f"car-{i}"}
               for i, (m, v) in enumerate(zip(motoristas, valor_trechos))]
    data_viagem = T0 + 48 * 3600  # daqui a 48 h
    estado.aplicar(ana.tx("compromisso", {
        "itinerario": "itin-1", "data_viagem": data_viagem,
        "trechos": trechos}, T0), T0)
    return ana, motoristas, data_viagem


def cenario_3_escrow():
    print("\n[3] Pagamento do itinerário (escrow tudo-ou-nada)")
    nos, _, estado = nova_rede()
    ana, (m1, m2), data_viagem = _itinerario_comprometido(estado, nos)
    checar(estado.saldo_de(ana.endereco) == 32_000,
           "créditos saem do saldo na confirmação da reserva (ficam comprometidos)")
    checar(estado.saldo_de(m1.endereco) == 0 and estado.saldo_de(m2.endereco) == 0,
           "motoristas nada recebem antes da conclusão")
    intruso = Conta()
    rejeita(estado, intruso.tx("liberacao", {"itinerario": "itin-1"}, T0, consumir=False),
            T0, "liberação por quem não é o passageiro nem validador é rejeitada")
    estado.aplicar(ana.tx("liberacao", {"itinerario": "itin-1"}, T0 + 50 * 3600),
                   T0 + 50 * 3600)
    checar(estado.saldo_de(m1.endereco) == 10_000 and estado.saldo_de(m2.endereco) == 8_000,
           "liberação paga TODOS os motoristas na mesma transação")
    rejeita(estado, ana.tx("liberacao", {"itinerario": "itin-1"}, T0, consumir=False),
            T0, "segunda liberação do mesmo itinerário é rejeitada")

    # Liberação automática: passageiro sumiu, viagem já passou -> validador libera.
    nos2 = {n: Conta() for n in ("vaijunto", "expresso", "rotasul")}
    estado2 = EstadoLedger({n: c.endereco for n, c in nos2.items()}, REGRAS)
    _, (m1b, _), data2 = _itinerario_comprometido(estado2, nos2)
    estado2.aplicar(nos2["expresso"].tx("liberacao", {"itinerario": "itin-1"},
                                        data2 + 3600), data2 + 3600)
    checar(estado2.saldo_de(m1b.endereco) == 10_000,
           "após a data da viagem, validador libera automaticamente (motorista não fica refém)")


def cenario_4_cancelamento():
    print("\n[4] Regras de cancelamento aplicadas pela rede")
    nos, _, estado = nova_rede()
    ana, (m1, m2), data_viagem = _itinerario_comprometido(estado, nos)
    # Dentro do prazo (antecedência de 48 h >= 12 h): devolução integral.
    estado.aplicar(ana.tx("cancelamento", {"itinerario": "itin-1"}, T0 + 3600),
                   T0 + 3600)
    checar(estado.saldo_de(ana.endereco) == 50_000,
           "cancelamento dentro do prazo devolve tudo ao passageiro")
    checar(not estado.reputacao_de(ana.endereco),
           "cancelamento no prazo não mancha a reputação")

    nos2 = {n: Conta() for n in ("vaijunto", "expresso", "rotasul")}
    estado2 = EstadoLedger({n: c.endereco for n, c in nos2.items()}, REGRAS)
    bia, (m3, m4), data2 = _itinerario_comprometido(estado2, nos2)
    tarde = data2 - 3600  # faltando 1 h (menos que as 12 h do prazo)
    estado2.aplicar(bia.tx("cancelamento", {"itinerario": "itin-1"}, tarde), tarde)
    checar(estado2.saldo_de(m3.endereco) == 3_000 and estado2.saldo_de(m4.endereco) == 2_400,
           "cancelamento tardio retém 30% de cada trecho para o motorista")
    checar(estado2.saldo_de(bia.endereco) == 50_000 - 5_400,
           "o restante volta ao passageiro (a conta fecha)")
    eventos = estado2.reputacao_de(bia.endereco)
    checar(len(eventos) == 1 and eventos[0]["categoria"] == "cancelamento_tardio",
           "cancelamento tardio registra evento público de reputação, na mesma transação")


def cenario_5_reputacao():
    print("\n[5] Reputação vinculada ao usuário")
    nos, _, estado = nova_rede()
    ana, (m1, m2), data_viagem = _itinerario_comprometido(estado, nos)
    curiosa = Conta()
    rejeita(estado, curiosa.tx("reputacao", {
        "itinerario": "itin-1", "alvo": m1.endereco,
        "categoria": "avaliacao", "nota": 1}, T0, consumir=False),
        T0, "avaliação por quem NÃO participou do itinerário é rejeitada")
    rejeita(estado, ana.tx("reputacao", {
        "itinerario": "itin-1", "alvo": m1.endereco,
        "categoria": "avaliacao", "nota": 5}, T0, consumir=False),
        T0, "avaliação antes da conclusão da viagem é rejeitada")
    fim = data_viagem + 3600
    estado.aplicar(ana.tx("liberacao", {"itinerario": "itin-1"}, fim), fim)
    estado.aplicar(ana.tx("reputacao", {
        "itinerario": "itin-1", "alvo": m1.endereco, "categoria": "avaliacao",
        "nota": 2, "comentario": "atrasou 40 minutos"}, fim), fim)
    eventos = estado.reputacao_de(m1.endereco)
    checar(len(eventos) == 1 and eventos[0]["nota"] == 2,
           "avaliação do passageiro fica vinculada ao ENDEREÇO do motorista")
    rejeita(estado, ana.tx("reputacao", {
        "itinerario": "itin-1", "alvo": m1.endereco,
        "categoria": "avaliacao", "nota": 1}, fim, consumir=False),
        fim, "segunda avaliação do mesmo trecho é rejeitada")
    estado.aplicar(m1.tx("reputacao", {
        "itinerario": "itin-1", "alvo": ana.endereco, "categoria": "denuncia",
        "comentario": "bagagem fora do combinado"}, fim), fim)
    checar(len(estado.reputacao_de(ana.endereco)) == 1,
           "denúncia do motorista fica vinculada ao endereço do passageiro")


def cenario_6_cadeia_e_adulteracao():
    print("\n[6] Cadeia: quórum, persistência e adulteração")
    pasta = tempfile.mkdtemp()
    caminho = os.path.join(pasta, "blocos.jsonl")
    nos = {n: Conta() for n in ("vaijunto", "expresso", "rotasul")}
    validadores = {n: c.endereco for n, c in nos.items()}
    genese = modulo_bloco.criar_genese(validadores, REGRAS, T0)
    cadeia = Cadeia(caminho, genese)

    ana = Conta()

    def tx_no(nome, tipo, dados, ts):
        conta = nos[nome]
        conta.nonce += 1
        return transacao.assinar(
            transacao.nova(tipo, conta.endereco, conta.nonce, dados, ts),
            conta.privada)

    def fechar_bloco(transacoes, ts, assinantes=("vaijunto", "expresso")):
        b = modulo_bloco.criar(cadeia.altura, cadeia.topo["hash"], ts,
                               assinantes[0], transacoes)
        for nome in assinantes:
            modulo_bloco.assinar(b, nome, nos[nome].privada)
        return b

    tx1 = tx_no("vaijunto", "emissao",
                {"destino": ana.endereco, "valor": REGRAS["credito_inicial"]}, T0 + 10)
    cadeia.anexar(fechar_bloco([tx1], T0 + 10))
    bia = Conta()
    tx2 = ana.tx("transferencia", {"destino": bia.endereco, "valor": 12_345}, T0 + 20)
    cadeia.anexar(fechar_bloco([tx2], T0 + 20))
    checar(cadeia.altura == 3 and cadeia.estado.saldo_de(bia.endereco) == 12_345,
           "blocos com quórum (2 de 3) entram e o estado deriva da cadeia")

    tx3 = ana.tx("transferencia", {"destino": bia.endereco, "valor": 1}, T0 + 30)
    solitario = fechar_bloco([tx3], T0 + 30, assinantes=("rotasul",))
    try:
        cadeia.anexar(solitario)
        checar(False, "bloco com UMA assinatura deveria ser rejeitado")
    except AdulteracaoDetectada as exc:
        checar(True, f"bloco sem quórum é rejeitado ({exc})")

    # Adulteração em memória: muda o valor de uma transação já confirmada.
    adulterada = copy.deepcopy(cadeia.blocos)
    adulterada[2]["transacoes"][0]["dados"]["valor"] = 1
    try:
        validar(adulterada, genese_esperada=genese)
        checar(False, "adulteração de transação deveria ser detectada")
    except AdulteracaoDetectada as exc:
        checar(True, f"transação adulterada é detectada ({exc})")

    # Adulteração "esperta": reescreve o hash do bloco editado. O elo seguinte
    # quebra; reescrevendo TODOS os hashes, faltam as assinaturas do quórum.
    adulterada[2]["hash"] = modulo_bloco.calcular_hash(adulterada[2])
    adulterada[2]["assinaturas"] = {
        "rotasul": chaves.assinar(nos["rotasul"].privada,
                                  bytes.fromhex(adulterada[2]["hash"]))}
    try:
        validar(adulterada, genese_esperada=genese)
        checar(False, "reescrita de hash sem quórum deveria ser detectada")
    except AdulteracaoDetectada as exc:
        checar(True, f"hash reescrito sem as assinaturas do quórum é detectado ({exc})")

    # Adulteração NO DISCO: edita o arquivo e tenta religar o nó.
    with open(caminho, encoding="utf-8") as arquivo:
        linhas = arquivo.readlines()
    linhas[1] = linhas[1].replace(str(REGRAS["credito_inicial"]), "999999999")
    with open(caminho, "w", encoding="utf-8") as arquivo:
        arquivo.writelines(linhas)
    try:
        Cadeia(caminho, genese)
        checar(False, "cadeia adulterada no disco deveria ser rejeitada ao religar")
    except AdulteracaoDetectada as exc:
        checar(True, f"nó que religa com histórico adulterado se recusa a usá-lo ({exc})")


def principal():
    cenario_1_identidade()
    cenario_2_moeda_e_gasto_duplo()
    cenario_3_escrow()
    cenario_4_cancelamento()
    cenario_5_reputacao()
    cenario_6_cadeia_e_adulteracao()
    print()
    if FALHAS:
        print(f"RESULTADO: {len(FALHAS)} verificação(ões) FALHARAM")
        raise SystemExit(1)
    print("RESULTADO: todas as verificações passaram")


if __name__ == "__main__":
    principal()
