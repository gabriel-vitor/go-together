import { useCallback, useEffect, useState } from "react";

import { abreviar, quando, vjc } from "../api.js";
import { op, transacaoLedger } from "./api.js";

export default function Motorista({ sessao }) {
  const { url, token, carteira } = sessao;
  const [conta, setConta] = useState(null);
  const [caronas, setCaronas] = useState([]);
  const [viagens, setViagens] = useState([]);
  const [mensagem, setMensagem] = useState("");
  const [rota, setRota] = useState("");
  const [data, setData] = useState("");
  const [hora, setHora] = useState("");
  const [assentos, setAssentos] = useState(2);
  const [precos, setPrecos] = useState("");

  const atualizar = useCallback(async () => {
    try { setConta(await op(url, { op: "ledger_conta" }, token)); } catch { /* sem carteira */ }
    try { setCaronas(await op(url, { op: "minhas_caronas" }, token)); } catch { /* vazio */ }
    try {
      const todos = await op(url, { op: "ledger_meus_escrows" }, token);
      setViagens(todos.filter((v) => v.papel === "motorista"));
    } catch { /* ledger fora */ }
  }, [url, token]);

  useEffect(() => { atualizar(); }, [atualizar]);

  async function publicar() {
    setMensagem("");
    try {
      const cidades = rota.split(",").map((c) => c.trim()).filter(Boolean);
      const valores = precos.split(",").map((v) => Number(v.trim().replace(",", ".")));
      const lista = valores.length === 1
        ? Array(cidades.length - 1).fill(valores[0]) : valores;
      const carona = await op(url, {
        op: "publicar_carona", rota: cidades, data, hora,
        assentos: Number(assentos), precos: lista,
      }, token);
      setMensagem(`Carona publicada: ${carona.id}`);
      await atualizar();
    } catch (exc) { setMensagem(String(exc.message)); }
  }

  async function cancelarCarona(id) {
    try {
      const resultado = await op(url, { op: "cancelar_carona", carona_id: id }, token);
      setMensagem(`Carona cancelada (${resultado.reservas_canceladas} reserva(s) desfeita(s)).`);
      await atualizar();
    } catch (exc) { setMensagem(String(exc.message)); }
  }

  async function reputacao(viagem, categoria) {
    const dados = { itinerario: viagem.itinerario, alvo: viagem.passageiro, categoria };
    if (categoria === "denuncia") {
      dados.comentario = window.prompt("Motivo da denúncia:") || "";
    }
    const situacao = await transacaoLedger(url, token, carteira, "reputacao", dados);
    setMensagem(situacao.estado === "confirmada"
      ? `Registro de ${categoria} gravado publicamente, vinculado ao passageiro.`
      : `Registro ${situacao.estado}: ${situacao.motivo}`);
    await atualizar();
  }

  return (
    <section>
      {conta && (
        <div className="cartao vivo">
          <div className="titulo-cartao">Minha carteira</div>
          <div>saldo <b>{vjc(conta.saldo)}</b> (pagamentos entram na conclusão
            das viagens)</div>
          <div className="mono">endereço {conta.endereco}</div>
          {conta.reputacao?.length > 0 && conta.reputacao.map((e, i) => (
            <div key={i}>[{e.categoria}]{e.nota ? ` nota ${e.nota}` : ""}
              {e.comentario ? ` — ${e.comentario}` : ""}</div>
          ))}
        </div>
      )}
      {mensagem && <p className="destaque-msg">{mensagem}</p>}

      <h2>Publicar carona</h2>
      <div className="formulario">
        <label>Rota (cidades separadas por vírgula, na ordem do percurso)
          <input value={rota} onChange={(e) => setRota(e.target.value)}
            placeholder="Salvador, Feira de Santana" />
        </label>
        <div className="linha">
          <input placeholder="AAAA-MM-DD" value={data}
            onChange={(e) => setData(e.target.value)} />
          <input placeholder="HH:MM" value={hora}
            onChange={(e) => setHora(e.target.value)} />
          <input type="number" min="1" value={assentos}
            onChange={(e) => setAssentos(e.target.value)} />
          <input placeholder="preço por trecho (ou lista)" value={precos}
            onChange={(e) => setPrecos(e.target.value)} />
          <button onClick={publicar}>Publicar</button>
        </div>
      </div>

      <h2>Minhas caronas</h2>
      <button onClick={atualizar} className="secundario">Atualizar</button>
      {caronas.map((c) => (
        <div key={c.id} className="cartao">
          <div className="titulo-cartao">
            {c.data} {c.hora} · {c.rota.join(" → ")} · {c.cancelada ? "CANCELADA" : "ativa"}
            {!c.cancelada && (
              <button className="perigo" onClick={() => cancelarCarona(c.id)}>
                Cancelar
              </button>
            )}
          </div>
          {c.trechos.map((t, i) => (
            <div key={i}>{t.trecho} · R$ {t.preco.toFixed(2)} · livres {t.disponiveis}
              · passageiros: {t.passageiros?.join(", ") || "—"}</div>
          ))}
        </div>
      ))}

      <h2>Viagens no ledger</h2>
      {viagens.length === 0 && <p>Nenhuma viagem sua registrada no ledger.</p>}
      {viagens.map((v) => (
        <div key={v.itinerario} className="cartao">
          <div className="titulo-cartao">
            {v.itinerario} · viagem {quando(v.data_viagem)} · pagamento <b>{v.status}</b>
          </div>
          <div className="mono">passageiro {abreviar(v.passageiro, 16)}</div>
          <div className="linha-nos">
            <button className="secundario" onClick={() => reputacao(v, "ausencia")}>
              Registrar ausência (após a viagem)
            </button>
            <button className="secundario" onClick={() => reputacao(v, "denuncia")}>
              Denunciar passageiro
            </button>
          </div>
        </div>
      ))}
    </section>
  );
}
