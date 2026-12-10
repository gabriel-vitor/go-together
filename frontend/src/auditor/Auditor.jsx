import { useEffect, useState } from "react";

import {
  abreviar, blocosDoNo, contaDoNo, estadoDoNo, nosPadrao, quando,
  quandoViagem, resumoDoNo, salvarNos,
} from "../api.js";
import {
  BadgeStatus, corDaEmpresa, Dinheiro, Endereco, EventoReputacao, Girando,
  useToast, Vazio,
} from "../ux.jsx";
import { verificarCadeia } from "../verificacao.js";

const ROTULOS_TX = {
  emissao: ["Emissão", "var(--ok)"],
  transferencia: ["Transferência", "var(--destaque)"],
  compromisso: ["Compromisso (escrow)", "var(--alerta)"],
  liberacao: ["Liberação", "var(--ok)"],
  cancelamento: ["Cancelamento", "var(--ruim)"],
  reputacao: ["Reputação", "#b58cff"],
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
        <button className="secundario" onClick={() => {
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
                <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <span className={"ponto-pulso" + (s ? "" : " ruim")}
                    style={s ? { background: corDaEmpresa(s.empresa) } : {}} />
                  {s ? s.empresa : "fora do ar"}
                </span>
                <span className="url">{url}</span>
              </div>
              {s ? (
                <>
                  <div>altura <b>{s.altura}</b> · {s.pendentes} pendente(s)
                    no mempool</div>
                  <div className="mono">topo {abreviar(s.topo, 18)}</div>
                  {s.aviso_adulteracao && (
                    <div className="alerta">⚠ adulteração detectada na
                      subida: histórico local rejeitado e em quarentena</div>
                  )}
                </>
              ) : <div className="mono">sem resposta (timeout)</div>}
            </div>
          );
        })}
      </div>
      <p className={topos.size === 1 && vivos > 0 ? "consenso-ok" : "consenso-nao"}>
        {vivos === 0 ? "✖ nenhum nó alcançável"
          : topos.size === 1
            ? `✔ consenso: os ${vivos} nó(s) vivos apontam para o MESMO topo de cadeia`
            : "✖ nós vivos com topos divergentes (sincronização em andamento)"}
      </p>
    </section>
  );
}

function Transacao({ tx }) {
  const [rotulo, cor] = ROTULOS_TX[tx.tipo] || [tx.tipo, "var(--fraco)"];
  const d = tx.dados || {};
  let detalhe = null;
  if (tx.tipo === "emissao" || tx.tipo === "transferencia") {
    detalhe = <span><Dinheiro centavos={d.valor} /> para{" "}
      <Endereco hex={d.destino} /></span>;
  }
  if (tx.tipo === "compromisso") {
    const total = (d.trechos || []).reduce((s, t) => s + (t.valor || 0), 0);
    detalhe = <span><span className="mono">{d.itinerario}</span>:{" "}
      <Dinheiro centavos={total} /> em {d.trechos?.length} trecho(s),
      viagem {quandoViagem(d.data_viagem)}</span>;
  }
  if (tx.tipo === "liberacao" || tx.tipo === "cancelamento") {
    detalhe = <span className="mono">{d.itinerario}</span>;
  }
  if (tx.tipo === "reputacao") {
    detalhe = <span>{d.categoria}{d.nota ? ` (nota ${d.nota})` : ""} sobre{" "}
      <Endereco hex={d.alvo} /> em <span className="mono">{d.itinerario}</span></span>;
  }
  return (
    <div className="tx">
      <span className="tipo-tx"
        style={{ color: cor, background: "color-mix(in srgb, " + cor + " 14%, transparent)" }}>
        {rotulo}
      </span>
      <span>{detalhe}</span>
      <span className="mono">autor <Endereco hex={tx.autor} /> · nonce {tx.nonce}
        {" "}· tx {abreviar(tx.id, 10)}</span>
    </div>
  );
}

function Blocos({ nos, situacoes }) {
  const vivos = nos.filter((u) => situacoes[u]);
  const [origem, setOrigem] = useState("");
  const [blocos, setBlocos] = useState([]);
  const [laudos, setLaudos] = useState(null);
  const [ocupado, setOcupado] = useState("");
  const alvo = origem || vivos[0] || "";

  async function carregar() {
    setOcupado("carrega");
    setLaudos(null);
    const corpo = await blocosDoNo(alvo);
    setBlocos((corpo && corpo.blocos) || []);
    setOcupado("");
  }
  async function verificar() {
    setOcupado("verifica");
    setLaudos(await verificarCadeia(blocos));
    setOcupado("");
  }
  const problemas = (laudos || []).filter((l) => !l.ok);

  return (
    <section>
      <h2>Cadeia de blocos</h2>
      <div className="linha-nos">
        <select value={alvo} onChange={(e) => setOrigem(e.target.value)}>
          {vivos.map((u) => (
            <option key={u} value={u}>
              nó {situacoes[u].empresa} — {u}
            </option>
          ))}
        </select>
        <button onClick={carregar} disabled={!alvo || ocupado === "carrega"}>
          {ocupado === "carrega" ? <Girando /> : "Carregar cadeia"}
        </button>
        <button className="secundario" onClick={verificar}
          disabled={!blocos.length || ocupado === "verifica"}>
          {ocupado === "verifica" ? <Girando /> : "Verificar no navegador"}
        </button>
      </div>
      {laudos && (
        <p className={problemas.length ? "consenso-nao" : "consenso-ok"}>
          {problemas.length
            ? `✖ adulteração detectada em ${problemas.length} bloco(s): `
              + problemas.map((l) => `#${l.indice} (${l.problemas.join("; ")})`).join(" · ")
            : `✔ ${laudos.length} blocos íntegros — hashes recalculados AQUI
               no navegador conferem, elos fechados, quórum presente`}
        </p>
      )}
      {!blocos.length && (
        <Vazio>Carregue a cadeia de um nó para inspecionar os blocos e as
          transações — e verifique a integridade sem confiar em ninguém.</Vazio>
      )}
      <div className="cadeia-blocos">
        {[...blocos].reverse().map((b, posicao) => {
          const laudo = laudos && laudos.find((l) => l.indice === b.indice);
          return (
            <div key={b.indice}>
              {posicao > 0 && <div className="elo" style={{ textAlign: "center" }}>⛓ hash anterior ⛓</div>}
              <div className={"bloco " + (laudo ? (laudo.ok ? "ok" : "ruim") : "")}>
                <div className="cabecalho-bloco">
                  <b>bloco #{b.indice}</b>
                  {b.indice === 0
                    ? <span className="badge neutro">GÊNESE — validadores + regras</span>
                    : <span>proposto por <b style={{ color: corDaEmpresa(b.proponente) }}>
                        {b.proponente}</b></span>}
                  <span>{quando(b.timestamp)}</span>
                  {b.indice > 0 && (
                    <span>assinaturas: {Object.keys(b.assinaturas || {}).map((e) => (
                      <b key={e} style={{ color: corDaEmpresa(e), marginRight: 6 }}>{e}</b>
                    ))}</span>
                  )}
                  {laudo && (laudo.ok
                    ? <span className="badge ok">íntegro</span>
                    : <span className="badge ruim">adulterado</span>)}
                </div>
                <div className="mono">hash {b.hash}</div>
                {(b.transacoes || []).map((tx) => <Transacao key={tx.id} tx={tx} />)}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function Estado({ nos, situacoes }) {
  const vivos = nos.filter((u) => situacoes[u]);
  const [estado, setEstado] = useState(null);
  const [origem, setOrigem] = useState(null);
  const [busca, setBusca] = useState("");
  const [conta, setConta] = useState(null);
  const avisar = useToast();

  async function carregar(url) {
    setOrigem(url);
    const e = await estadoDoNo(url);
    setEstado(e);
    if (!e) avisar("nó não respondeu", "erro");
  }
  async function procurar() {
    if (origem && busca.trim()) {
      setConta(await contaDoNo(origem, busca.trim()));
    }
  }
  return (
    <section>
      <h2>Estado derivado da cadeia</h2>
      <p className="sub">Saldos, escrows e reputação não são armazenados em
        lugar nenhum: todo nó os deriva reaplicando as transações. Leia de
        nós diferentes e compare.</p>
      <div className="linha-nos">
        {vivos.map((u) => (
          <button key={u} onClick={() => carregar(u)}
            className={origem === u ? "" : "secundario"}>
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
                <tr key={e}>
                  <td><Endereco hex={e} n={20} /></td>
                  <td><Dinheiro centavos={s} /></td>
                </tr>
              ))}
            </tbody>
          </table>
          <h3>Escrows (pagamentos de itinerários)</h3>
          {Object.keys(estado.escrows).length === 0
            ? <Vazio>Nenhum itinerário pago ainda.</Vazio>
            : (
              <table>
                <thead><tr><th>itinerário</th><th>status</th><th>total</th>
                  <th>viagem</th><th>passageiro</th><th>trechos</th></tr></thead>
                <tbody>
                  {Object.entries(estado.escrows).map(([itin, e]) => (
                    <tr key={itin}>
                      <td className="mono">{itin}</td>
                      <td><BadgeStatus valor={e.status} /></td>
                      <td><Dinheiro centavos={e.total} /></td>
                      <td>{quandoViagem(e.data_viagem)}</td>
                      <td><Endereco hex={e.passageiro} /></td>
                      <td>{e.trechos.map((t) => (
                        <div key={t.carona} className="mono">
                          {t.carona}: <Dinheiro centavos={t.valor} /> →{" "}
                          <Endereco hex={t.motorista} />
                        </div>
                      ))}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          <h3>Reputação (pública e permanente)</h3>
          {Object.keys(estado.reputacao).length === 0
            ? <Vazio>Nenhum evento de reputação ainda.</Vazio>
            : (
              <table>
                <thead><tr><th>usuário</th><th>eventos</th></tr></thead>
                <tbody>
                  {Object.entries(estado.reputacao).map(([e, eventos]) => (
                    <tr key={e}>
                      <td><Endereco hex={e} n={14} /></td>
                      <td>{eventos.map((ev, i) => (
                        <EventoReputacao key={i} evento={ev} />
                      ))}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          <h3>Consultar um endereço</h3>
          <div className="linha-nos">
            <input placeholder="endereço (64 hex)" value={busca}
              onChange={(e) => setBusca(e.target.value)} spellCheck={false} />
            <button className="secundario" onClick={procurar}>Consultar</button>
          </div>
          {conta && (
            <p>saldo <Dinheiro centavos={conta.saldo} /> ·{" "}
              {conta.reputacao.length} evento(s) de reputação · emissão de
              cadastro: {conta.emitido ? "sim" : "não"}</p>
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
