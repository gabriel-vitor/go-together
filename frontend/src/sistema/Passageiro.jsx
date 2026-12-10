import { useCallback, useEffect, useState } from "react";

import {
  BadgeEmpresa, BadgeStatus, Dinheiro, Endereco, Estrelas, EventoReputacao,
  Girando, useToast, Vazio,
} from "../ux.jsx";
import { op, transacaoLedger } from "./api.js";
import { centavos, epochViagem, montarTx } from "./carteira.js";

function Carteira({ conta }) {
  if (!conta) return null;
  return (
    <div className="carteira">
      <div>
        <div className="rotulo">Saldo na rede</div>
        <div className="saldo">
          {(conta.saldo / 100).toFixed(2)}<small>VJC</small>
        </div>
      </div>
      <div style={{ flex: 1, minWidth: 240 }}>
        <div className="rotulo">Minha carteira (chave pública)</div>
        <Endereco hex={conta.endereco} n={20} />
        {conta.reputacao?.length > 0 && (
          <div style={{ marginTop: 8 }}>
            <div className="rotulo">Reputação pública</div>
            {conta.reputacao.map((e, i) => <EventoReputacao key={i} evento={e} />)}
          </div>
        )}
      </div>
    </div>
  );
}

function Etapas({ etapas }) {
  return (
    <ul className="etapas">
      {etapas.map((e, i) => (
        <li key={i} className="etapa">
          <span className="hora">{e.hora}</span>
          <span>
            <span className="caminho">{e.origem} → {e.destino}</span>
            {"  "}
            {e.empresa ? <BadgeEmpresa nome={e.empresa} />
              : e.carona_id?.includes(":")
                ? <BadgeEmpresa nome={e.carona_id.split(":")[0]} /> : null}
            <div className="detalhe">
              {e.motorista} · R$ {Number(e.preco).toFixed(2)}
              {"assentos_disponiveis" in e
                && ` · ${e.assentos_disponiveis} assento(s) livre(s)`}
            </div>
          </span>
        </li>
      ))}
    </ul>
  );
}

export default function Passageiro({ sessao }) {
  const { url, token, carteira } = sessao;
  const avisar = useToast();
  const [conta, setConta] = useState(null);
  const [origem, setOrigem] = useState("");
  const [destino, setDestino] = useState("");
  const [data, setData] = useState("");
  const [resultado, setResultado] = useState(null);
  const [reservas, setReservas] = useState(null);
  const [escrows, setEscrows] = useState({});
  const [ocupado, setOcupado] = useState("");
  const [avaliando, setAvaliando] = useState(null);

  const atualizar = useCallback(async () => {
    try { setConta(await op(url, { op: "ledger_conta" }, token)); } catch { /* sem carteira */ }
    try {
      const lista = await op(url, { op: "minhas_reservas" }, token);
      setReservas(lista);
      const mapa = {};
      for (const r of lista) {
        if (r.itinerario) {
          try {
            mapa[r.itinerario] = await op(
              url, { op: "ledger_escrow", itinerario: r.itinerario }, token);
          } catch { /* sem escrow */ }
        }
      }
      setEscrows(mapa);
    } catch (exc) { avisar(String(exc.message), "erro"); }
  }, [url, token, avisar]);

  useEffect(() => { atualizar(); }, [atualizar]);

  async function buscar() {
    setOcupado("busca");
    try {
      const r = await op(url, {
        op: "buscar_itinerarios", origem, destino, data,
      }, token);
      setResultado(r);
      if (r.empresas_indisponiveis?.length) {
        avisar("resultado PARCIAL — sem resposta de: "
          + r.empresas_indisponiveis.join(", "), "alerta");
      }
    } catch (exc) { avisar(String(exc.message), "erro"); }
    setOcupado("");
  }

  async function reservar(itinerario) {
    if (!carteira) {
      avisar("reservar exige a carteira (o pagamento é assinado por você)", "erro");
      return;
    }
    const semCarteira = itinerario.etapas.find((e) => !e.motorista_endereco);
    if (semCarteira) {
      avisar(`o motorista ${semCarteira.motorista} não tem carteira`, "erro");
      return;
    }
    setOcupado("reserva");
    try {
      const id = `itin-${crypto.randomUUID().slice(0, 12)}`;
      const trechos = itinerario.etapas.map((e) => ({
        carona: e.carona_id, motorista: e.motorista_endereco,
        valor: centavos(e.preco),
      }));
      const contaAtual = await op(url, { op: "ledger_conta" }, token);
      const compromisso = await montarTx(carteira, "compromisso", {
        itinerario: id,
        data_viagem: epochViagem(itinerario.etapas[0].data,
          itinerario.etapas[0].hora),
        trechos,
      }, contaAtual.nonce_proximo);
      const etapas = itinerario.etapas.map((e) => ({
        carona_id: e.carona_id, origem: e.origem, destino: e.destino,
      }));
      const reserva = await op(url, {
        op: "reservar", etapas, itinerario: id, compromisso,
      }, token);
      avisar(`Reserva ${reserva.id} confirmada — pagamento comprometido no ledger`, "ok");
      await atualizar();
    } catch (exc) { avisar("Reserva recusada: " + String(exc.message), "erro"); }
    setOcupado("");
  }

  async function concluir(reserva) {
    setOcupado(reserva.id);
    const situacao = await transacaoLedger(url, token, carteira, "liberacao",
      { itinerario: reserva.itinerario });
    if (situacao.estado === "confirmada") {
      avisar("Viagem concluída: pagamento liberado a TODOS os motoristas "
        + "na mesma transação", "ok");
    } else {
      avisar(`Liberação ${situacao.estado}: ${situacao.motivo}`, "erro");
    }
    await atualizar();
    setOcupado("");
  }

  async function cancelar(reserva) {
    setOcupado(reserva.id);
    try {
      const situacao = await transacaoLedger(url, token, carteira,
        "cancelamento", { itinerario: reserva.itinerario });
      if (situacao.estado !== "confirmada") {
        avisar(`Ledger recusou o cancelamento: ${situacao.motivo}`, "erro");
        return;
      }
      await op(url, { op: "cancelar_reserva", reserva_id: reserva.id }, token);
      const nova = await op(url, { op: "ledger_conta" }, token);
      const tardio = (nova.reputacao || []).some(
        (e) => e.itinerario === reserva.itinerario
          && e.categoria === "cancelamento_tardio");
      avisar(tardio
        ? "Cancelamento TARDIO: a rede reteve 30% por trecho e o evento "
          + "ficou registrado na sua reputação"
        : "Reserva cancelada com devolução integral (dentro do prazo)",
        tardio ? "alerta" : "ok");
      await atualizar();
    } catch (exc) { avisar(String(exc.message), "erro"); }
    setOcupado("");
  }

  async function enviarReputacao() {
    const { reserva, alvo, nota, texto, categoria } = avaliando;
    const dados = { itinerario: reserva.itinerario, alvo, categoria };
    if (categoria === "avaliacao") dados.nota = Number(nota);
    if (texto) dados.comentario = texto;
    setOcupado("reputacao");
    const situacao = await transacaoLedger(url, token, carteira, "reputacao", dados);
    if (situacao.estado === "confirmada") {
      avisar("Registro gravado de forma pública e permanente — nenhuma "
        + "empresa pode apagá-lo", "ok");
      setAvaliando(null);
    } else {
      avisar(`Registro ${situacao.estado}: ${situacao.motivo}`, "erro");
    }
    await atualizar();
    setOcupado("");
  }

  return (
    <section>
      <Carteira conta={conta} />

      <h2>Buscar itinerários</h2>
      <div className="formulario">
        <div className="linha">
          <label className="campo">Origem
            <input value={origem} placeholder="Salvador"
              onChange={(e) => setOrigem(e.target.value)} />
          </label>
          <label className="campo">Destino
            <input value={destino} placeholder="Montes Claros"
              onChange={(e) => setDestino(e.target.value)} />
          </label>
          <label className="campo">Data
            <input value={data} placeholder="AAAA-MM-DD"
              onKeyDown={(e) => e.key === "Enter" && buscar()}
              onChange={(e) => setData(e.target.value)} />
          </label>
          <button onClick={buscar} disabled={ocupado === "busca"}>
            {ocupado === "busca" ? <Girando /> : "Buscar"}
          </button>
        </div>
      </div>
      {resultado && (
        resultado.itinerarios.length === 0
          ? <Vazio>Nenhum itinerário para esses critérios.</Vazio>
          : resultado.itinerarios.map((it, n) => (
            <div key={n} className="cartao">
              <div className="titulo-cartao">
                <span className="preco-total">
                  R$ {it.preco_total.toFixed(2)}{" "}
                  <small>· {it.num_etapas} etapa(s)</small>
                </span>
                <button onClick={() => reservar(it)}
                  disabled={ocupado === "reserva"}>
                  {ocupado === "reserva" ? <Girando /> : "Reservar e pagar"}
                </button>
              </div>
              <Etapas etapas={it.etapas} />
            </div>
          ))
      )}

      <h2>Minhas reservas</h2>
      {reservas === null && <Vazio><Girando /> carregando…</Vazio>}
      {reservas?.length === 0 && (
        <Vazio>Você ainda não tem reservas — busque um itinerário acima.</Vazio>
      )}
      {reservas?.map((r) => {
        const escrow = escrows[r.itinerario];
        const aguardando = ocupado === r.id;
        return (
          <div key={r.id} className="cartao">
            <div className="titulo-cartao">
              <span>
                {r.data} · <Dinheiro centavos={Math.round(r.preco_total * 100)} />
                {"  "}<BadgeStatus valor={r.status} />
                {escrow && <>{" "}<BadgeStatus valor={escrow.status} /></>}
              </span>
              <span style={{ display: "flex", gap: 8 }}>
                {r.itinerario && r.status === "confirmada"
                  && escrow?.status === "comprometido" && (
                    <>
                      <button onClick={() => concluir(r)} disabled={aguardando}>
                        {aguardando ? <Girando /> : "Concluir viagem"}
                      </button>
                      <button className="perigo" onClick={() => cancelar(r)}
                        disabled={aguardando}>Cancelar</button>
                    </>
                  )}
                {r.itinerario && escrow?.status === "liberado" && (
                  <>
                    <button className="secundario" onClick={() => setAvaliando({
                      reserva: r, categoria: "avaliacao",
                      alvo: r.etapas[0].motorista_endereco, nota: 5, texto: "",
                    })}>★ Avaliar</button>
                    <button className="fantasma" onClick={() => setAvaliando({
                      reserva: r, categoria: "denuncia",
                      alvo: r.etapas[0].motorista_endereco, nota: 0, texto: "",
                    })}>Denunciar</button>
                  </>
                )}
              </span>
            </div>
            <Etapas etapas={r.etapas} />
            {avaliando && avaliando.reserva.id === r.id && (
              <div className="formulario" style={{ marginBottom: 0 }}>
                <div className="linha">
                  <label className="campo">
                    {avaliando.categoria === "avaliacao"
                      ? "Motorista a avaliar" : "Motorista a denunciar"}
                    <select value={avaliando.alvo}
                      onChange={(e) => setAvaliando({ ...avaliando, alvo: e.target.value })}>
                      {r.etapas.map((e, i) => (
                        <option key={i} value={e.motorista_endereco}>
                          {e.motorista}
                        </option>
                      ))}
                    </select>
                  </label>
                  {avaliando.categoria === "avaliacao" && (
                    <label className="campo">Nota
                      <Estrelas valor={Number(avaliando.nota)}
                        aoMudar={(n) => setAvaliando({ ...avaliando, nota: n })} />
                    </label>
                  )}
                  <label className="campo" style={{ flex: 2 }}>Comentário
                    <input value={avaliando.texto}
                      placeholder={avaliando.categoria === "denuncia"
                        ? "motivo da denúncia" : "opcional"}
                      onChange={(e) => setAvaliando({ ...avaliando, texto: e.target.value })} />
                  </label>
                  <button onClick={enviarReputacao}
                    disabled={ocupado === "reputacao"}>
                    {ocupado === "reputacao" ? <Girando /> : "Enviar"}
                  </button>
                  <button className="fantasma"
                    onClick={() => setAvaliando(null)}>Fechar</button>
                </div>
              </div>
            )}
          </div>
        );
      })}
    </section>
  );
}
