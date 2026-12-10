import { useCallback, useEffect, useState } from "react";

import { abreviar, vjc } from "../api.js";
import { op, transacaoLedger } from "./api.js";
import { centavos, epochViagem, montarTx } from "./carteira.js";

function Carteira({ conta }) {
  if (!conta) return null;
  return (
    <div className="cartao vivo">
      <div className="titulo-cartao">Minha carteira</div>
      <div>saldo <b>{vjc(conta.saldo)}</b></div>
      <div className="mono">endereço {conta.endereco}</div>
      {conta.reputacao?.length > 0 && (
        <div>
          <b>Reputação (pública e permanente):</b>
          {conta.reputacao.map((e, i) => (
            <div key={i}>[{e.categoria}]{e.nota ? ` nota ${e.nota}` : ""}
              {e.comentario ? ` — ${e.comentario}` : ""} · {e.itinerario}</div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function Passageiro({ sessao }) {
  const { url, token, carteira } = sessao;
  const [conta, setConta] = useState(null);
  const [origem, setOrigem] = useState("");
  const [destino, setDestino] = useState("");
  const [data, setData] = useState("");
  const [resultado, setResultado] = useState(null);
  const [reservas, setReservas] = useState([]);
  const [escrows, setEscrows] = useState({});
  const [mensagem, setMensagem] = useState("");
  const [avaliando, setAvaliando] = useState(null); // {reserva, alvo, nota, texto, categoria}

  const atualizar = useCallback(async () => {
    try {
      setConta(await op(url, { op: "ledger_conta" }, token));
    } catch { /* usuário pode estar sem carteira */ }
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
    } catch (exc) { setMensagem(String(exc.message)); }
  }, [url, token]);

  useEffect(() => { atualizar(); }, [atualizar]);

  async function buscar() {
    setMensagem("");
    try {
      setResultado(await op(url, {
        op: "buscar_itinerarios", origem, destino, data,
      }, token));
    } catch (exc) { setMensagem(String(exc.message)); }
  }

  async function reservar(itinerario) {
    setMensagem("");
    try {
      if (!carteira) throw new Error("sem carteira neste navegador");
      const semCarteira = itinerario.etapas.find((e) => !e.motorista_endereco);
      if (semCarteira) {
        throw new Error(`o motorista ${semCarteira.motorista} não tem carteira`);
      }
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
      setMensagem(`Reserva ${reserva.id} CONFIRMADA — pagamento comprometido `
        + `no ledger (${id}).`);
      await atualizar();
    } catch (exc) { setMensagem("Reserva recusada: " + String(exc.message)); }
  }

  async function concluir(reserva) {
    setMensagem("");
    const situacao = await transacaoLedger(url, token, carteira, "liberacao",
      { itinerario: reserva.itinerario });
    setMensagem(situacao.estado === "confirmada"
      ? "Viagem concluída: pagamento liberado a TODOS os motoristas na mesma transação."
      : `Liberação ${situacao.estado}: ${situacao.motivo}`);
    await atualizar();
  }

  async function cancelar(reserva) {
    setMensagem("");
    const situacao = await transacaoLedger(url, token, carteira, "cancelamento",
      { itinerario: reserva.itinerario });
    if (situacao.estado !== "confirmada") {
      setMensagem(`Ledger recusou o cancelamento: ${situacao.motivo}`);
      return;
    }
    await op(url, { op: "cancelar_reserva", reserva_id: reserva.id }, token);
    setMensagem("Reserva cancelada. A devolução seguiu a REGRA DA REDE "
      + "(integral com antecedência; parcial e com registro público se tardia).");
    await atualizar();
  }

  async function enviarReputacao() {
    const { reserva, alvo, nota, texto, categoria } = avaliando;
    const dados = { itinerario: reserva.itinerario, alvo, categoria };
    if (categoria === "avaliacao") dados.nota = Number(nota);
    if (texto) dados.comentario = texto;
    const situacao = await transacaoLedger(url, token, carteira, "reputacao", dados);
    setMensagem(situacao.estado === "confirmada"
      ? "Registro de reputação gravado de forma pública e permanente."
      : `Registro ${situacao.estado}: ${situacao.motivo}`);
    setAvaliando(null);
    await atualizar();
  }

  return (
    <section>
      <Carteira conta={conta} />
      {mensagem && <p className="destaque-msg">{mensagem}</p>}

      <h2>Buscar itinerários</h2>
      <div className="formulario linha">
        <input placeholder="origem" value={origem}
          onChange={(e) => setOrigem(e.target.value)} />
        <input placeholder="destino" value={destino}
          onChange={(e) => setDestino(e.target.value)} />
        <input placeholder="AAAA-MM-DD" value={data}
          onChange={(e) => setData(e.target.value)} />
        <button onClick={buscar}>Buscar</button>
      </div>
      {resultado && (
        <>
          {resultado.empresas_indisponiveis?.length > 0 && (
            <p className="alerta">resultado PARCIAL — sem resposta de: {
              resultado.empresas_indisponiveis.join(", ")}</p>
          )}
          {resultado.itinerarios.length === 0 && <p>Nenhum itinerário.</p>}
          {resultado.itinerarios.map((it, n) => (
            <div key={n} className="cartao">
              <div className="titulo-cartao">
                R$ {it.preco_total.toFixed(2)} · {it.num_etapas} etapa(s)
                <button onClick={() => reservar(it)}>
                  Reservar e pagar
                </button>
              </div>
              {it.etapas.map((e, i) => (
                <div key={i}>
                  {e.origem} → {e.destino} · {e.data} {e.hora} · {e.motorista}
                  · R$ {e.preco.toFixed(2)} · {e.assentos_disponiveis} assento(s)
                  <span className="mono"> {e.carona_id}</span>
                </div>
              ))}
            </div>
          ))}
        </>
      )}

      <h2>Minhas reservas</h2>
      <button onClick={atualizar} className="secundario">Atualizar</button>
      {reservas.map((r) => {
        const escrow = escrows[r.itinerario];
        return (
          <div key={r.id} className="cartao">
            <div className="titulo-cartao">
              {r.data} · R$ {r.preco_total.toFixed(2)} · {r.status}
              {escrow && <span> · pagamento: <b>{escrow.status}</b></span>}
            </div>
            {r.etapas.map((e, i) => (
              <div key={i}>{e.origem} → {e.destino} · {e.hora} · {e.motorista}</div>
            ))}
            {r.itinerario && r.status === "confirmada"
              && escrow?.status === "comprometido" && (
                <div className="linha-nos">
                  <button onClick={() => concluir(r)}>Concluir viagem (pagar motoristas)</button>
                  <button className="perigo" onClick={() => cancelar(r)}>Cancelar</button>
                </div>
              )}
            {r.itinerario && escrow?.status === "liberado" && (
              <div className="linha-nos">
                <button onClick={() => setAvaliando({
                  reserva: r, categoria: "avaliacao",
                  alvo: r.etapas[0].motorista_endereco, nota: 5, texto: "",
                })}>Avaliar motorista</button>
                <button className="secundario" onClick={() => setAvaliando({
                  reserva: r, categoria: "denuncia",
                  alvo: r.etapas[0].motorista_endereco, nota: 0, texto: "",
                })}>Denunciar</button>
              </div>
            )}
            {avaliando && avaliando.reserva.id === r.id && (
              <div className="formulario linha">
                <select value={avaliando.alvo}
                  onChange={(e) => setAvaliando({ ...avaliando, alvo: e.target.value })}>
                  {r.etapas.map((e, i) => (
                    <option key={i} value={e.motorista_endereco}>
                      {e.motorista} ({abreviar(e.motorista_endereco)})
                    </option>
                  ))}
                </select>
                {avaliando.categoria === "avaliacao" && (
                  <input type="number" min="1" max="5" value={avaliando.nota}
                    onChange={(e) => setAvaliando({ ...avaliando, nota: e.target.value })} />
                )}
                <input placeholder="comentário" value={avaliando.texto}
                  onChange={(e) => setAvaliando({ ...avaliando, texto: e.target.value })} />
                <button onClick={enviarReputacao}>Enviar</button>
                <button className="secundario"
                  onClick={() => setAvaliando(null)}>Fechar</button>
              </div>
            )}
          </div>
        );
      })}
    </section>
  );
}
