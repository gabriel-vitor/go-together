import { useEffect, useMemo, useState } from "react";

import {
  abreviar, blocosDoNo, contaDoNo, estadoDoNo, nosPadrao, quando,
  resumoDoNo, salvarNos, vjc,
} from "../api.js";
import { verificarCadeia } from "../verificacao.js";

const ROTULOS_TX = {
  emissao: "Emissão de créditos",
  transferencia: "Transferência",
  compromisso: "Compromisso (escrow da reserva)",
  liberacao: "Liberação aos motoristas",
  cancelamento: "Cancelamento (regra da rede)",
  reputacao: "Evento de reputação",
};

function PainelNos({ nos, setNos, situacoes }) {
  const [texto, setTexto] = useState(nos.join(", "));
  const topos = new Set(
    Object.values(situacoes).filter(Boolean).map((s) => s.topo));
  const vivos = Object.values(situacoes).filter(Boolean).length;
  return (
    <section>
      <h2>Nós da rede</h2>
      <div className="linha-nos">
        <input value={texto} onChange={(e) => setTexto(e.target.value)}
          spellCheck={false} />
        <button onClick={() => {
          const lista = texto.split(",").map((s) => s.trim()).filter(Boolean);
          setNos(lista);
          salvarNos(lista);
        }}>Aplicar</button>
      </div>
      <div className="cartoes">
        {nos.map((url) => {
          const s = situacoes[url];
          return (
            <div key={url} className={"cartao " + (s ? "vivo" : "morto")}>
              <div className="titulo-cartao">
                {s ? s.empresa : "fora do ar"}
                <span className="url">{url}</span>
              </div>
              {s ? (
                <>
                  <div>altura <b>{s.altura}</b> · pendentes <b>{s.pendentes}</b></div>
                  <div className="mono">topo {abreviar(s.topo, 16)}</div>
                  {s.aviso_adulteracao && (
                    <div className="alerta">⚠ ADULTERAÇÃO DETECTADA NA SUBIDA:
                      histórico local rejeitado e posto em quarentena</div>
                  )}
                </>
              ) : <div>sem resposta</div>}
            </div>
          );
        })}
      </div>
      <p className={topos.size === 1 && vivos > 0 ? "consenso-ok" : "consenso-nao"}>
        {vivos === 0 ? "nenhum nó alcançável"
          : topos.size === 1
            ? `✔ consenso: os ${vivos} nó(s) vivos apontam para o MESMO topo de cadeia`
            : "✖ nós vivos com topos divergentes (sincronização em andamento)"}
      </p>
    </section>
  );
}

function Transacao({ tx }) {
  const d = tx.dados || {};
  let detalhe = "";
  if (tx.tipo === "emissao") detalhe = `${vjc(d.valor)} para ${abreviar(d.destino)}`;
  if (tx.tipo === "transferencia") detalhe = `${vjc(d.valor)} para ${abreviar(d.destino)}`;
  if (tx.tipo === "compromisso") {
    detalhe = `${d.itinerario}: ${vjc((d.trechos || [])
      .reduce((s, t) => s + (t.valor || 0), 0))} em ${d.trechos?.length} trecho(s), viagem ${quando(d.data_viagem)}`;
  }
  if (tx.tipo === "liberacao" || tx.tipo === "cancelamento") detalhe = d.itinerario;
  if (tx.tipo === "reputacao") {
    detalhe = `${d.categoria}${d.nota ? ` (nota ${d.nota})` : ""} sobre ${abreviar(d.alvo)} em ${d.itinerario}`;
  }
  return (
    <div className="tx">
      <span className="tipo-tx">{ROTULOS_TX[tx.tipo] || tx.tipo}</span>
      <span>{detalhe}</span>
      <span className="mono">autor {abreviar(tx.autor)} · nonce {tx.nonce} · {abreviar(tx.id)}</span>
    </div>
  );
}

function Blocos({ nos, situacoes }) {
  const vivos = nos.filter((u) => situacoes[u]);
  const [origem, setOrigem] = useState("");
  const [blocos, setBlocos] = useState([]);
  const [laudos, setLaudos] = useState(null);
  const alvo = origem || vivos[0] || "";

  async function carregar() {
    setLaudos(null);
    const corpo = await blocosDoNo(alvo);
    setBlocos((corpo && corpo.blocos) || []);
  }
  async function verificar() {
    setLaudos(await verificarCadeia(blocos));
  }
  const problemas = (laudos || []).filter((l) => !l.ok);

  return (
    <section>
      <h2>Blocos (cadeia completa)</h2>
      <div className="linha-nos">
        <select value={alvo} onChange={(e) => setOrigem(e.target.value)}>
          {vivos.map((u) => (
            <option key={u} value={u}>
              {situacoes[u].empresa} — {u}
            </option>
          ))}
        </select>
        <button onClick={carregar} disabled={!alvo}>Carregar cadeia</button>
        <button onClick={verificar} disabled={!blocos.length}>
          Verificar NO NAVEGADOR (hashes + elos + quórum)
        </button>
      </div>
      {laudos && (
        <p className={problemas.length ? "consenso-nao" : "consenso-ok"}>
          {problemas.length
            ? `✖ adulteração detectada em ${problemas.length} bloco(s): `
              + problemas.map((l) => `#${l.indice} (${l.problemas.join("; ")})`).join(" · ")
            : `✔ ${laudos.length} blocos íntegros: hashes recalculados aqui no navegador conferem, elos fechados, quórum presente`}
        </p>
      )}
      {[...blocos].reverse().map((b) => {
        const laudo = laudos && laudos.find((l) => l.indice === b.indice);
        return (
          <div key={b.indice}
            className={"bloco " + (laudo ? (laudo.ok ? "ok" : "ruim") : "")}>
            <div className="cabecalho-bloco">
              <b>bloco #{b.indice}</b>
              {b.indice === 0 ? " — GÊNESE (validadores + regras do consórcio)"
                : ` — proposto por ${b.proponente}`}
              <span> · {quando(b.timestamp)} · assinaturas: {
                Object.keys(b.assinaturas || {}).join(", ") || "—"}</span>
            </div>
            <div className="mono">hash {b.hash}</div>
            <div className="mono">anterior {b.anterior}</div>
            {(b.transacoes || []).map((tx) => <Transacao key={tx.id} tx={tx} />)}
          </div>
        );
      })}
    </section>
  );
}

function Estado({ nos, situacoes }) {
  const vivos = nos.filter((u) => situacoes[u]);
  const [estado, setEstado] = useState(null);
  const [origem, setOrigem] = useState(null);
  const [busca, setBusca] = useState("");
  const [conta, setConta] = useState(null);

  async function carregar(url) {
    setOrigem(url);
    setEstado(await estadoDoNo(url));
  }
  async function procurar() {
    if (origem && busca.trim()) {
      setConta(await contaDoNo(origem, busca.trim()));
    }
  }
  return (
    <section>
      <h2>Estado derivado (saldos, escrows e reputação)</h2>
      <div className="linha-nos">
        {vivos.map((u) => (
          <button key={u} onClick={() => carregar(u)}>
            ler do nó {situacoes[u].empresa}
          </button>
        ))}
      </div>
      {estado && (
        <>
          <h3>Saldos</h3>
          <table>
            <thead><tr><th>endereço</th><th>saldo</th></tr></thead>
            <tbody>
              {Object.entries(estado.saldos).map(([e, s]) => (
                <tr key={e}><td className="mono">{e}</td><td>{vjc(s)}</td></tr>
              ))}
            </tbody>
          </table>
          <h3>Escrows (pagamentos de itinerários)</h3>
          <table>
            <thead><tr><th>itinerário</th><th>status</th><th>total</th>
              <th>viagem</th><th>passageiro</th><th>trechos</th></tr></thead>
            <tbody>
              {Object.entries(estado.escrows).map(([itin, e]) => (
                <tr key={itin}>
                  <td className="mono">{itin}</td>
                  <td><b>{e.status}</b></td>
                  <td>{vjc(e.total)}</td>
                  <td>{quando(e.data_viagem)}</td>
                  <td className="mono">{abreviar(e.passageiro)}</td>
                  <td>{e.trechos.map((t) => (
                    <div key={t.carona} className="mono">
                      {t.carona}: {vjc(t.valor)} → {abreviar(t.motorista)}
                    </div>
                  ))}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <h3>Reputação (pública e permanente)</h3>
          <table>
            <thead><tr><th>usuário</th><th>eventos</th></tr></thead>
            <tbody>
              {Object.entries(estado.reputacao).map(([e, eventos]) => (
                <tr key={e}>
                  <td className="mono">{abreviar(e, 16)}</td>
                  <td>{eventos.map((ev, i) => (
                    <div key={i}>
                      [{ev.categoria}]{ev.nota ? ` nota ${ev.nota}` : ""}
                      {ev.comentario ? ` — ${ev.comentario}` : ""} · {ev.itinerario}
                    </div>
                  ))}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <h3>Consultar um endereço</h3>
          <div className="linha-nos">
            <input placeholder="endereço (64 hex)" value={busca}
              onChange={(e) => setBusca(e.target.value)} spellCheck={false} />
            <button onClick={procurar}>Consultar</button>
          </div>
          {conta && (
            <p>saldo {vjc(conta.saldo)} · {conta.reputacao.length} evento(s)
              de reputação · emissão de cadastro: {conta.emitido ? "sim" : "não"}</p>
          )}
        </>
      )}
    </section>
  );
}

export default function Auditor() {
  const [nos, setNos] = useState(nosPadrao);
  const [situacoes, setSituacoes] = useState({});

  useEffect(() => {
    let ativo = true;
    async function atualizar() {
      const pares = await Promise.all(
        nos.map(async (u) => [u, await resumoDoNo(u)]));
      if (ativo) setSituacoes(Object.fromEntries(pares));
    }
    atualizar();
    const temporizador = setInterval(atualizar, 3000);
    return () => { ativo = false; clearInterval(temporizador); };
  }, [nos]);

  return (
    <>
      <p className="sub">
        Auditoria independente do ledger: este painel fala direto com os nós
        e <b>recalcula os hashes no seu navegador</b> — não é preciso confiar
        no servidor de nenhuma empresa.
      </p>
      <PainelNos nos={nos} setNos={setNos} situacoes={situacoes} />
      <Blocos nos={nos} situacoes={situacoes} />
      <Estado nos={nos} situacoes={situacoes} />
    </>
  );
}
