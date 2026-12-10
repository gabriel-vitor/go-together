import { useCallback, useEffect, useState } from "react";

import { quandoViagem } from "../api.js";
import {
  BadgeStatus, Endereco, EventoReputacao, Girando, useToast, Vazio,
} from "../ux.jsx";
import { op, transacaoLedger } from "./api.js";

export default function Motorista({ sessao }) {
  const { url, token, carteira } = sessao;
  const avisar = useToast();
  const [conta, setConta] = useState(null);
  const [caronas, setCaronas] = useState(null);
  const [viagens, setViagens] = useState([]);
  const [ocupado, setOcupado] = useState("");
  const [rota, setRota] = useState("");
  const [data, setData] = useState("");
  const [hora, setHora] = useState("");
  const [assentos, setAssentos] = useState(2);
  const [precos, setPrecos] = useState("");
  const [denunciando, setDenunciando] = useState(null);

  const atualizar = useCallback(async () => {
    try { setConta(await op(url, { op: "ledger_conta" }, token)); } catch { /* sem carteira */ }
    try { setCaronas(await op(url, { op: "minhas_caronas" }, token)); } catch { setCaronas([]); }
    try {
      const todos = await op(url, { op: "ledger_meus_escrows" }, token);
      setViagens(todos.filter((v) => v.papel === "motorista"));
    } catch { /* ledger fora */ }
  }, [url, token]);

  useEffect(() => { atualizar(); }, [atualizar]);

  const cidades = rota.split(",").map((c) => c.trim()).filter(Boolean);

  async function publicar() {
    setOcupado("publicar");
    try {
      const valores = precos.split(",").map((v) => Number(v.trim().replace(",", ".")));
      const lista = valores.length === 1
        ? Array(cidades.length - 1).fill(valores[0]) : valores;
      const carona = await op(url, {
        op: "publicar_carona", rota: cidades, data, hora,
        assentos: Number(assentos), precos: lista,
      }, token);
      avisar(`Carona publicada: ${carona.id}`, "ok");
      setRota(""); setPrecos("");
      await atualizar();
    } catch (exc) { avisar(String(exc.message), "erro"); }
    setOcupado("");
  }

  async function cancelarCarona(id) {
    setOcupado(id);
    try {
      const resultado = await op(url, { op: "cancelar_carona", carona_id: id }, token);
      avisar(`Carona cancelada (${resultado.reservas_canceladas} reserva(s) `
        + "de passageiros desfeita(s) por inteiro)", "ok");
      await atualizar();
    } catch (exc) { avisar(String(exc.message), "erro"); }
    setOcupado("");
  }

  async function reputacao(viagem, categoria, comentario) {
    const dados = { itinerario: viagem.itinerario,
                    alvo: viagem.passageiro, categoria };
    if (comentario) dados.comentario = comentario;
    setOcupado(viagem.itinerario);
    const situacao = await transacaoLedger(url, token, carteira, "reputacao", dados);
    if (situacao.estado === "confirmada") {
      avisar(`Registro de ${categoria} gravado publicamente, vinculado ao `
        + "passageiro — mudar de empresa não o apaga", "ok");
      setDenunciando(null);
    } else {
      avisar(`Registro ${situacao.estado}: ${situacao.motivo}`, "erro");
    }
    await atualizar();
    setOcupado("");
  }

  return (
    <section>
      {conta && (
        <div className="carteira">
          <div>
            <div className="rotulo">Saldo na rede</div>
            <div className="saldo">
              {(conta.saldo / 100).toFixed(2)}<small>VJC</small>
            </div>
            <div className="sub" style={{ margin: 0, fontSize: 12.5 }}>
              pagamentos entram na conclusão das viagens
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
      )}

      <h2>Publicar carona</h2>
      <div className="formulario">
        <label className="campo">Rota (cidades na ordem do percurso, separadas por vírgula)
          <input value={rota} onChange={(e) => setRota(e.target.value)}
            placeholder="Salvador, Feira de Santana, Vitoria da Conquista" />
        </label>
        {cidades.length >= 2 && (
          <div className="sub" style={{ margin: 0 }}>
            {cidades.length - 1} trecho(s):{" "}
            {cidades.slice(0, -1).map((c, k) => `${c} → ${cidades[k + 1]}`).join(" · ")}
          </div>
        )}
        <div className="linha">
          <label className="campo">Data
            <input placeholder="AAAA-MM-DD" value={data}
              onChange={(e) => setData(e.target.value)} />
          </label>
          <label className="campo">Hora
            <input placeholder="HH:MM" value={hora}
              onChange={(e) => setHora(e.target.value)} />
          </label>
          <label className="campo">Assentos
            <input type="number" min="1" value={assentos}
              onChange={(e) => setAssentos(e.target.value)} />
          </label>
          <label className="campo" style={{ flex: 2 }}>
            Preço por trecho (R$; 1 valor para todos, ou lista)
            <input placeholder="50  ou  50, 65" value={precos}
              onChange={(e) => setPrecos(e.target.value)} />
          </label>
          <button onClick={publicar} disabled={ocupado === "publicar"}>
            {ocupado === "publicar" ? <Girando /> : "Publicar"}
          </button>
        </div>
      </div>

      <h2>Minhas caronas</h2>
      {caronas === null && <Vazio><Girando /> carregando…</Vazio>}
      {caronas?.length === 0 && (
        <Vazio>Nenhuma carona publicada ainda.</Vazio>
      )}
      {caronas?.map((c) => (
        <div key={c.id} className="cartao">
          <div className="titulo-cartao">
            <span>
              {c.data} {c.hora} · {c.rota.join(" → ")}{" "}
              {c.cancelada
                ? <span className="badge ruim">cancelada</span>
                : <span className="badge ok">ativa</span>}
            </span>
            {!c.cancelada && (
              <button className="perigo" onClick={() => cancelarCarona(c.id)}
                disabled={ocupado === c.id}>
                {ocupado === c.id ? <Girando /> : "Cancelar carona"}
              </button>
            )}
          </div>
          <table>
            <thead><tr><th>trecho</th><th>preço</th><th>ocupação</th>
              <th>passageiros</th></tr></thead>
            <tbody>
              {c.trechos.map((t, i) => {
                const usados = c.assentos - t.disponiveis;
                return (
                  <tr key={i}>
                    <td>{t.trecho}</td>
                    <td>R$ {t.preco.toFixed(2)}</td>
                    <td>
                      <span className="ocupacao">
                        <span className="trilho">
                          <span className="uso"
                            style={{ width: `${(usados / c.assentos) * 100}%` }} />
                        </span>
                        {usados}/{c.assentos}
                      </span>
                    </td>
                    <td>{t.passageiros?.join(", ") || "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ))}

      <h2>Viagens no ledger</h2>
      {viagens.length === 0 && (
        <Vazio>Nenhuma viagem sua registrada no ledger ainda — elas aparecem
          quando um passageiro reserva um trecho seu.</Vazio>
      )}
      {viagens.map((v) => (
        <div key={v.itinerario} className="cartao">
          <div className="titulo-cartao">
            <span>
              {quandoViagem(v.data_viagem)} · <BadgeStatus valor={v.status} />
              {"  "}<span className="mono">{v.itinerario}</span>
            </span>
            <span style={{ display: "flex", gap: 8 }}>
              <button className="secundario" disabled={ocupado === v.itinerario}
                onClick={() => reputacao(v, "ausencia")}>
                Registrar ausência
              </button>
              <button className="fantasma"
                onClick={() => setDenunciando({ viagem: v, texto: "" })}>
                Denunciar
              </button>
            </span>
          </div>
          <div>passageiro: <Endereco hex={v.passageiro} n={14} /></div>
          {denunciando?.viagem.itinerario === v.itinerario && (
            <div className="linha-nos">
              <input placeholder="motivo da denúncia" value={denunciando.texto}
                onChange={(e) => setDenunciando({ ...denunciando, texto: e.target.value })} />
              <button disabled={ocupado === v.itinerario}
                onClick={() => reputacao(v, "denuncia", denunciando.texto)}>
                {ocupado === v.itinerario ? <Girando /> : "Enviar denúncia"}
              </button>
              <button className="fantasma"
                onClick={() => setDenunciando(null)}>Fechar</button>
            </div>
          )}
        </div>
      ))}
    </section>
  );
}
