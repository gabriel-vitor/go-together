"""
Nó validador do ledger.

Cada empresa do consórcio opera UM nó. O nó guarda a cópia completa da cadeia
(arquivo próprio), recebe transações de qualquer origem (servidor da empresa,
clientes via servidor, ou repasse de outros nós — "gossip"), e participa do
consenso que decide a ordem dos blocos.

CONSENSO (rodízio com quórum, rede permissionada):
  * O proponente "da vez" para a altura H é o validador sorted(nomes)[H % N].
    Se ele não produzir bloco por TIMEOUT_RODADA, a vez passa ao seguinte
    (rodada += 1) — a rede não para porque um nó caiu.
  * O proponente monta o bloco com as transações válidas do seu mempool,
    assina e pede o voto dos demais. Votar = conferir TUDO (encadeamento,
    hash, transações contra o próprio estado) e devolver uma assinatura.
  * Cada validador assina NO MÁXIMO um bloco por altura (anti-fork): com
    quórum de 2 entre 3, dois blocos diferentes jamais fecham quórum na
    mesma altura.
  * Com >= quorum assinaturas, o proponente grava o bloco (fsync) e o
    difunde; os demais anexam após revalidar.

TOLERÂNCIA E RECUPERAÇÃO:
  * Nó que religa sincroniza: adota a cadeia MAIS LONGA que validar por
    inteiro (hashes, quórum e transações) — nunca por confiança.
  * Nó cujo arquivo local foi ADULTERADO detecta na subida (os hashes não
    fecham), põe o arquivo em quarentena e ressincroniza dos pares: a rede
    rejeita o histórico falso sem intervenção manual (requisito da arguição).
"""

import os
import threading
import time

from ledger import bloco as modulo_bloco
from ledger import chaves, transacao
from ledger.cadeia import AdulteracaoDetectada, Cadeia
from ledger.estado_ledger import ErroLedger
from ledger.pares_ledger import ParesLedger

INTERVALO_LACO = 0.5       # passo dos laços de proposição/sincronia
TIMEOUT_RODADA = 6.0       # sem bloco novo por este tempo -> próximo proponente
EXPIRA_VOTO = 18.0         # voto por altura esquecido após (proposta morta)
TOLERANCIA_TEMPO = 300     # desvio máximo aceito do timestamp de um bloco (s)
REENVIO_PENDENTES = 8.0    # re-gossip de transações pendentes (nós que voltaram)
TTL_NONCE_FUTURO = 30.0    # prazo p/ chegar a transação anterior da sequência:
                           # estourou, a "do futuro" é rejeitada (fecha o
                           # buraco de nonce e o autor recomeça com nonce novo)


class NoLedger:
    def __init__(self, empresa: str, caminho_dados: str, genese: dict,
                 privada_hex: str, mapa_pares: dict[str, str]):
        self.empresa = empresa
        self.privada = privada_hex
        self.endereco = chaves.endereco_de(privada_hex)
        os.makedirs(caminho_dados, exist_ok=True)
        caminho = os.path.join(caminho_dados, "blocos.jsonl")
        self.aviso_adulteracao: str | None = None
        try:
            self.cadeia = Cadeia(caminho, genese)
        except AdulteracaoDetectada as exc:
            # A demonstração central do problema: histórico local forjado é
            # detectado na subida, isolado e substituído pela cadeia honesta.
            quarentena = f"{caminho}.adulterado-{int(time.time())}"
            os.replace(caminho, quarentena)
            self.aviso_adulteracao = (
                f"cadeia local rejeitada na subida ({exc}); arquivo movido para "
                f"{os.path.basename(quarentena)}; ressincronizando dos pares")
            print(f"[{empresa}] ADULTERACAO DETECTADA: {self.aviso_adulteracao}",
                  flush=True)
            self.cadeia = Cadeia(caminho, genese)
        self.pares = ParesLedger(empresa, mapa_pares)
        self.trava = threading.RLock()
        self.mempool: dict[str, dict] = {}
        self.enviada_em: dict[str, float] = {}
        self.primeira_vista: dict[str, float] = {}
        self.situacao: dict[str, dict] = {}
        self.votos: dict[int, tuple[str, float]] = {}  # altura -> (hash, quando)
        self._tip_mudou_em = time.time()
        self._parar = threading.Event()

    # ------------------------------------------------------------------
    # Transações: submissão, gossip e pré-validação
    # ------------------------------------------------------------------
    def submeter(self, tx: dict, origem_gossip: bool = False) -> dict:
        with self.trava:
            tid = tx.get("id")
            if not isinstance(tid, str) or not tid:
                return {"estado": "rejeitada", "motivo": "transação sem id"}
            conhecida = self.situacao.get(tid)
            if conhecida and (tid in self.mempool
                              or conhecida["estado"] != "pendente"):
                return conhecida
            if not transacao.bem_formada(tx):
                return self._marcar(tid, "rejeitada",
                                    "malformada ou assinatura inválida")
            try:
                self._validar_contra_estado(tx)
            except ErroLedger as exc:
                # nonce "do futuro" espera a anterior chegar; o resto é recusa
                if not self._nonce_futuro(tx):
                    return self._marcar(tid, "rejeitada", str(exc))
            self.mempool[tid] = tx
            self.enviada_em[tid] = time.time() if not origem_gossip else 0.0
            self.primeira_vista.setdefault(tid, time.time())
            sit = self._marcar(tid, "pendente", None)
        if not origem_gossip:
            for outro in self.pares.todos():
                self.pares.enviar_transacao(outro, tx)
        return sit

    def _marcar(self, tid: str, estado: str, motivo, bloco=None) -> dict:
        sit = {"id": tid, "estado": estado, "motivo": motivo, "bloco": bloco}
        self.situacao[tid] = sit
        return sit

    def _estado_com_mempool(self):
        est = self.cadeia.estado.clonar()
        agora = int(time.time())
        for t in sorted(self.mempool.values(),
                        key=lambda x: (x["autor"], x["nonce"])):
            try:
                est.aplicar(t, agora)
            except ErroLedger:
                pass
        return est

    def _validar_contra_estado(self, tx: dict) -> None:
        self._estado_com_mempool().aplicar(tx, int(time.time()))

    def _nonce_futuro(self, tx: dict) -> bool:
        esperado = self.cadeia.estado.nonces.get(tx["autor"], 0) + 1
        return tx["nonce"] > esperado

    def proximo_nonce(self, endereco: str) -> int:
        with self.trava:
            base = self.cadeia.estado.nonces.get(endereco, 0)
            pendentes = [t["nonce"] for t in self.mempool.values()
                         if t["autor"] == endereco]
            return max([base] + pendentes) + 1

    def emitir(self, destino: str) -> dict:
        """O nó, como validador da SUA empresa, emite o crédito de cadastro
        de um usuário recém-registrado (valor fixo do gênese, 1x por endereço
        — as regras do estado barram qualquer abuso).

        IDEMPOTENTE também aqui: emitir para quem já recebeu (ou já tem uma
        emissão pendente no mempool) devolve a situação existente em vez de
        criar outra transação — isso evita queimar nonces do validador com
        duplicatas, que abririam buracos na sequência."""
        with self.trava:
            if destino in self.cadeia.estado.emitidos:
                return {"tx": None, "estado": "confirmada",
                        "motivo": "endereço já recebeu a emissão"}
            for t in self.mempool.values():
                if (t["tipo"] == "emissao"
                        and t["dados"].get("destino") == destino):
                    return {"tx": t["id"], **self.situacao[t["id"]]}
            tx = transacao.assinar(
                transacao.nova("emissao", self.endereco,
                               self.proximo_nonce(self.endereco),
                               {"destino": destino,
                                "valor": self.cadeia.regras["credito_inicial"]}),
                self.privada)
        situacao = self.submeter(tx)
        return {"tx": tx["id"], **situacao}

    # ------------------------------------------------------------------
    # Consenso: proposição e voto
    # ------------------------------------------------------------------
    def _proponente_da_vez(self, altura: int, rodada: int) -> str:
        nomes = sorted(self.cadeia.validadores)
        return nomes[(altura + rodada) % len(nomes)]

    def _voto_vigente(self, altura: int) -> str | None:
        voto = self.votos.get(altura)
        if voto is None:
            return None
        if time.time() - voto[1] > EXPIRA_VOTO:
            del self.votos[altura]
            return None
        return voto[0]

    def _talvez_propor(self) -> None:
        with self.trava:
            if not self.mempool:
                self._tip_mudou_em = time.time()  # rodada só conta com demanda
                return
            altura = self.cadeia.altura
            rodada = int((time.time() - self._tip_mudou_em) // TIMEOUT_RODADA)
            if self._proponente_da_vez(altura, rodada) != self.empresa:
                return
            if self._voto_vigente(altura):
                return  # já me comprometi com um bloco nesta altura
            agora = int(time.time())
            candidato = self.cadeia.estado.clonar()
            incluidas, descartadas = [], []
            for t in sorted(self.mempool.values(),
                            key=lambda x: (x["autor"], x["nonce"])):
                try:
                    candidato.aplicar(t, agora)
                    incluidas.append(t)
                except ErroLedger as exc:
                    esperado = candidato.nonces.get(t["autor"], 0) + 1
                    if t["nonce"] > esperado:
                        # Depende de uma transação anterior ainda em trânsito —
                        # mas não para sempre: se a anterior nunca chegar (foi
                        # rejeitada em outro nó, por exemplo), esta expira e o
                        # autor segue com um nonce novo.
                        espera = time.time() - self.primeira_vista.get(t["id"], time.time())
                        if espera > TTL_NONCE_FUTURO:
                            descartadas.append(
                                (t["id"], "expirou aguardando a transação "
                                          "anterior da sequência (nonce)"))
                        continue
                    descartadas.append((t["id"], str(exc)))
            if not incluidas:
                self._rejeitar(descartadas)
                return
            b = modulo_bloco.criar(altura, self.cadeia.topo["hash"], agora,
                                   self.empresa, incluidas)
            modulo_bloco.assinar(b, self.empresa, self.privada)
            self.votos[altura] = (b["hash"], time.time())
        # Coleta de votos FORA da trava (chamadas de rede não seguram o nó).
        for outro in self.pares.todos():
            status, resposta = self.pares.pedir_voto(outro, b)
            if status == 200 and isinstance(resposta, dict):
                assinatura = resposta.get("assinatura")
                if assinatura:
                    b["assinaturas"][outro] = assinatura
        with self.trava:
            confirmadas = modulo_bloco.assinaturas_validas(
                b, self.cadeia.validadores)
            if len(confirmadas) < self.cadeia.regras["quorum"]:
                return  # sem quórum agora; transações seguem pendentes
            if self.cadeia.altura != b["indice"]:
                return  # a cadeia andou enquanto coletávamos votos
            self.cadeia.anexar(b)
            self._apos_novo_bloco(b)
            self._rejeitar(descartadas)
        for outro in self.pares.todos():
            self.pares.enviar_bloco(outro, b)

    def receber_proposta(self, b: dict) -> tuple[str | None, str | None]:
        """Voto de validador: devolve (assinatura, None) se o bloco proposto
        é integralmente válido contra o MEU estado, senão (None, motivo)."""
        with self.trava:
            altura = self.cadeia.altura
            if b.get("indice") != altura:
                return None, f"altura divergente (minha {altura})"
            if b.get("anterior") != self.cadeia.topo["hash"]:
                return None, "não encadeia com o meu topo"
            if b.get("hash") != modulo_bloco.calcular_hash(b):
                return None, "conteúdo não corresponde ao hash"
            if abs(b.get("timestamp", 0) - time.time()) > TOLERANCIA_TEMPO:
                return None, "timestamp do bloco fora da tolerância"
            proponente = b.get("proponente")
            if proponente not in self.cadeia.validadores:
                return None, "proponente não é validador"
            if proponente not in modulo_bloco.assinaturas_validas(
                    b, self.cadeia.validadores):
                return None, "proposta sem assinatura válida do proponente"
            vigente = self._voto_vigente(altura)
            if vigente and vigente != b["hash"]:
                return None, "já votei em outro bloco nesta altura"
            candidato = self.cadeia.estado.clonar()
            try:
                for t in b.get("transacoes", []):
                    candidato.aplicar(t, b["timestamp"])
            except ErroLedger as exc:
                return None, f"transação inválida: {exc}"
            self.votos[altura] = (b["hash"], time.time())
            return chaves.assinar(self.privada, bytes.fromhex(b["hash"])), None

    def receber_bloco(self, b: dict) -> dict:
        precisa_sync = False
        with self.trava:
            indice = b.get("indice", -1)
            if indice < self.cadeia.altura:
                return {"ok": True, "obs": "bloco antigo, ignorado"}
            if indice > self.cadeia.altura:
                precisa_sync = True
            else:
                try:
                    self.cadeia.anexar(b)
                    self._apos_novo_bloco(b)
                    return {"ok": True}
                except AdulteracaoDetectada as exc:
                    return {"ok": False, "erro": str(exc)}
        if precisa_sync:
            self._sincronizar()
        return {"ok": True, "obs": "sincronizando"}

    # ------------------------------------------------------------------
    # Sincronização (religar, pós-partição, pós-quarentena)
    # ------------------------------------------------------------------
    def _sincronizar(self) -> None:
        for outro in self.pares.todos():
            status, resumo = self.pares.resumo(outro)
            if status != 200 or not isinstance(resumo, dict):
                continue
            if resumo.get("genese") != self.cadeia.genese["hash"]:
                continue  # rede diferente: nem conversamos
            if resumo.get("altura", 0) <= self.cadeia.altura:
                continue
            status, corpo = self.pares.blocos(outro, desde=0)
            blocos = corpo.get("blocos") if isinstance(corpo, dict) else None
            if not blocos:
                continue
            with self.trava:
                if len(blocos) <= self.cadeia.altura:
                    continue
                try:
                    # substituir() revalida TUDO: cadeia de nó adulterado
                    # jamais é adotada, por mais longa que pareça.
                    self.cadeia.substituir(blocos)
                    self._reconciliar_apos_sync()
                    print(f"[{self.empresa}] sincronizado com {outro} "
                          f"(altura {self.cadeia.altura})", flush=True)
                except (AdulteracaoDetectada, ValueError) as exc:
                    print(f"[{self.empresa}] cadeia de {outro} rejeitada: {exc}",
                          flush=True)

    def _reconciliar_apos_sync(self) -> None:
        self._tip_mudou_em = time.time()
        nos_blocos = {t["id"]: b["indice"]
                      for b in self.cadeia.blocos for t in b["transacoes"]}
        for tid, indice in nos_blocos.items():
            if tid in self.situacao or tid in self.mempool:
                self.mempool.pop(tid, None)
                self._marcar(tid, "confirmada", None, bloco=indice)
        for tid, t in list(self.mempool.items()):
            try:
                self._validar_contra_estado(t)
            except ErroLedger as exc:
                if not self._nonce_futuro(t):
                    self.mempool.pop(tid, None)
                    self._marcar(tid, "rejeitada", str(exc))
        for altura in [a for a in self.votos if a < self.cadeia.altura]:
            del self.votos[altura]

    def _apos_novo_bloco(self, b: dict) -> None:
        self._tip_mudou_em = time.time()
        for t in b["transacoes"]:
            self.mempool.pop(t["id"], None)
            self.enviada_em.pop(t["id"], None)
            self.primeira_vista.pop(t["id"], None)
            self._marcar(t["id"], "confirmada", None, bloco=b["indice"])
        for altura in [a for a in self.votos if a < self.cadeia.altura]:
            del self.votos[altura]

    def _rejeitar(self, descartadas: list[tuple[str, str]]) -> None:
        for tid, motivo in descartadas:
            self.mempool.pop(tid, None)
            self.enviada_em.pop(tid, None)
            self.primeira_vista.pop(tid, None)
            self._marcar(tid, "rejeitada", motivo)

    # ------------------------------------------------------------------
    # Laços de fundo
    # ------------------------------------------------------------------
    def iniciar(self) -> None:
        for alvo in (self._laco_proponente, self._laco_sincronia):
            threading.Thread(target=alvo, daemon=True).start()

    def parar(self) -> None:
        self._parar.set()

    def _laco_proponente(self) -> None:
        while not self._parar.wait(INTERVALO_LACO):
            try:
                self._talvez_propor()
            except Exception as exc:  # o laço nunca morre
                print(f"[{self.empresa}] proponente: {exc}", flush=True)

    def _laco_sincronia(self) -> None:
        while not self._parar.wait(INTERVALO_LACO * 5):
            try:
                self._sincronizar()
                self._reenviar_pendentes()
            except Exception as exc:
                print(f"[{self.empresa}] sincronia: {exc}", flush=True)

    def _reenviar_pendentes(self) -> None:
        """Re-gossip de transações pendentes antigas: cobre o nó que estava
        fora do ar quando a transação circulou."""
        agora = time.time()
        with self.trava:
            antigas = [tid for tid, t in self.mempool.items()
                       if agora - self.enviada_em.get(tid, 0) > REENVIO_PENDENTES]
            transacoes = [self.mempool[tid] for tid in antigas]
            for tid in antigas:
                self.enviada_em[tid] = agora
        for t in transacoes:
            for outro in self.pares.todos():
                self.pares.enviar_transacao(outro, t)

    # ------------------------------------------------------------------
    # Consultas (API/auditoria)
    # ------------------------------------------------------------------
    def resumo(self) -> dict:
        with self.trava:
            return {"empresa": self.empresa, "altura": self.cadeia.altura,
                    "topo": self.cadeia.topo["hash"],
                    "genese": self.cadeia.genese["hash"],
                    "pendentes": len(self.mempool),
                    "aviso_adulteracao": self.aviso_adulteracao}

    def blocos_desde(self, desde: int) -> list[dict]:
        with self.trava:
            return [dict(b) for b in self.cadeia.blocos[max(0, desde):]]

    def situacao_de(self, tid: str) -> dict:
        with self.trava:
            return self.situacao.get(
                tid, {"id": tid, "estado": "desconhecida", "motivo": None,
                      "bloco": None})

    def conta(self, endereco: str) -> dict:
        with self.trava:
            est = self.cadeia.estado
            return {"endereco": endereco, "saldo": est.saldo_de(endereco),
                    "nonce_proximo": self.proximo_nonce(endereco),
                    "emitido": endereco in est.emitidos,
                    "reputacao": est.reputacao_de(endereco)}

    def escrow_de(self, itinerario: str) -> dict | None:
        with self.trava:
            escrow = self.cadeia.estado.escrows.get(itinerario)
            return dict(escrow) if escrow else None

    def estado_completo(self) -> dict:
        with self.trava:
            est = self.cadeia.estado
            return {"saldos": dict(est.saldos),
                    "escrows": {k: dict(v) for k, v in est.escrows.items()},
                    "reputacao": {k: list(v) for k, v in est.reputacao.items()},
                    "validadores": dict(est.validadores),
                    "regras": dict(est.regras)}
