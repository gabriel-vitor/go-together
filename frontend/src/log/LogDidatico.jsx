// Aba LOG: observa os nós da rede e NARRA o comportamento da blockchain em
// linguagem didática, evento a evento — blocos fechando, transações saindo
// da sala de espera (mempool), nós caindo e voltando, adulteração detectada,
// consenso divergindo e convergindo. É a "legenda ao vivo" da demonstração.
//
// Tudo aqui é derivado das MESMAS consultas públicas da auditoria
// (/cadeia/resumo e /blocos): a página não recebe nada especial dos nós —
// ela interpreta o que qualquer auditor consegue ver.

import { useEffect, useRef, useState } from "react";

import { abreviar, blocosDoNo, nosPadrao, resumoDoNo } from "../api.js";
import { useToast } from "../ux.jsx";

const MAX_EVENTOS = 300;
const INTERVALO = 2500;

const vjc = (c) => (Number(c || 0) / 100).toFixed(2) + " VJC";

// ---------------------------------------------------------------- narrações
function narrarTransacao(tx, bloco, contexto) {
  const d = tx.dados || {};
  const { escrows, validadores, regras } = contexto;
  switch (tx.tipo) {
    case "emissao":
      return {
        tom: "ok", titulo: "Moeda emitida (cadastro de usuário)",
        texto: `O nó validador creditou ${vjc(d.valor)} ao endereço `
          + `${abreviar(d.destino)} — a moeda SÓ nasce assim: no cadastro, `
          + "valor fixo da ata de fundação, uma única vez por endereço. "
          + "Qualquer emissão fora dessa regra seria recusada por todos os nós.",
      };
    case "transferencia":
      return {
        tom: "info", titulo: "Transferência de créditos",
        texto: `${vjc(d.valor)} mudaram de dono (${abreviar(tx.autor)} → `
          + `${abreviar(d.destino)}). O número de sequência ${tx.nonce} do autor `
          + "foi consumido: reapresentar esta transação (replay) agora é impossível.",
      };
    case "compromisso": {
      const total = (d.trechos || []).reduce((s, t) => s + (t.valor || 0), 0);
      escrows[d.itinerario] = { total, data_viagem: d.data_viagem,
        trechos: d.trechos || [] };
      return {
        tom: "alerta", titulo: "Escrow criado (reserva paga)",
        texto: `${vjc(total)} saíram do saldo do passageiro e ficaram PRESOS `
          + `ao itinerário ${d.itinerario} — nem dele, nem dos ${d.trechos?.length} `
          + "motorista(s) — até a viagem concluir ou cancelar. É o cofre com "
          + "juiz, e o juiz é a rede: as regras de abertura são código que os "
          + "três nós executam igual.",
      };
    }
    case "liberacao": {
      const escrow = escrows[d.itinerario];
      const automatica = Object.values(validadores).includes(tx.autor);
      return {
        tom: "ok", titulo: "Escrow liberado (viagem concluída)",
        texto: `O cofre do itinerário ${d.itinerario} abriu: UMA única `
          + `transação pagou ${escrow ? `os ${escrow.trechos.length} ` : "os "}`
          + `motorista(s)${escrow ? ` (total ${vjc(escrow.total)})` : ""} de uma `
          + "vez — por construção, não existe itinerário em que metade recebeu "
          + "e metade não."
          + (automatica ? " E quem liberou foi um VALIDADOR: a liberação "
            + "automática pós-viagem — o motorista não fica refém de "
            + "passageiro sumido." : ""),
      };
    }
    case "cancelamento": {
      const escrow = escrows[d.itinerario];
      let regra = "";
      if (escrow && regras) {
        const antecedencia = escrow.data_viagem - bloco.timestamp;
        regra = antecedencia >= regras.prazo_cancelamento
          ? ` Antecedência de ${Math.floor(antecedencia / 3600)} h (≥ `
            + `${regras.prazo_cancelamento / 3600} h): a rede devolveu TUDO `
            + "ao passageiro."
          : " Cancelamento EM CIMA DA HORA: a rede reteve "
            + `${regras.retencao_tardia_pct}% de cada trecho para os motoristas, `
            + "devolveu o resto e registrou — na mesma transação — o evento "
            + "público na reputação do passageiro.";
      }
      return {
        tom: "alerta", titulo: "Cancelamento julgado pela rede",
        texto: `O itinerário ${d.itinerario} foi cancelado. Quem decide a `
          + "devolução não é a empresa que recebeu o pedido: é a regra da ata "
          + "de fundação, avaliada contra o carimbo de hora DESTE bloco."
          + regra,
      };
    }
    case "reputacao": {
      const rotulos = { avaliacao: "avaliação", denuncia: "denúncia",
        ausencia: "registro de ausência" };
      return {
        tom: "info", titulo: `Reputação: ${rotulos[d.categoria] || d.categoria}`,
        texto: `Um(a) ${rotulos[d.categoria] || d.categoria}`
          + `${d.nota ? ` (nota ${d.nota})` : ""} foi gravado(a) de forma `
          + `PÚBLICA E PERMANENTE no endereço ${abreviar(d.alvo)} — preso ao `
          + "usuário, não à empresa: mudar de cadastro não apaga, e apagar "
          + "não existe como operação (seria reescrever a blockchain).",
      };
    }
    default:
      return { tom: "info", titulo: `Transação ${tx.tipo}`,
        texto: `Transação ${abreviar(tx.id)} confirmada.` };
  }
}

function narrarBloco(bloco) {
  const assinantes = Object.keys(bloco.assinaturas || {});
  return {
    tom: "ok",
    titulo: `Bloco #${bloco.indice} fechado — escrivão da vez: ${bloco.proponente}`,
    texto: `O proponente juntou ${bloco.transacoes.length} transação(ões) da `
      + `sala de espera (mempool), assinou e colheu votos. Assinaturas: `
      + `${assinantes.join(", ")} — quórum atingido: a página é DEFINITIVA e `
      + "está replicada nos nós. O campo 'anterior' dela prende-a ao bloco "
      + `#${bloco.indice - 1}: editar o passado agora quebraria este elo.`,
    mono: `hash ${abreviar(bloco.hash, 20)} · anterior ${abreviar(bloco.anterior, 20)}`,
  };
}

// ------------------------------------------------------------------ eventos
export default function LogDidatico() {
  const [nos] = useState(nosPadrao);
  const [eventos, setEventos] = useState([]);
  const [observando, setObservando] = useState(true);
  const memoria = useRef({
    iniciado: false, vivos: {}, avisos: {}, alturaVista: 0,
    escrows: {}, validadores: {}, regras: null, divergente: false,
    pendentes: 0,
  });
  const avisar = useToast();

  function registrar(evento) {
    setEventos((lista) => [
      { id: Math.random().toString(36).slice(2),
        hora: new Date().toLocaleTimeString("pt-BR"), ...evento },
      ...lista,
    ].slice(0, MAX_EVENTOS));
  }

  useEffect(() => {
    if (!observando) return undefined;
    let ativo = true;

    async function ciclo() {
      const m = memoria.current;
      const resumos = await Promise.all(
        nos.map(async (u) => [u, await resumoDoNo(u)]));
      if (!ativo) return;
      const vivos = resumos.filter(([, s]) => s);

      // --- quedas e voltas de nós ---
      for (const [url, s] of resumos) {
        const antes = m.vivos[url];
        const nome = s?.empresa || url.split(":").pop();
        if (m.iniciado && antes === true && !s) {
          registrar({ tom: "ruim", titulo: `Nó fora do ar`,
            texto: `O nó em ${url} parou de responder. A rede NÃO para: os `
              + "nós vivos ainda fazem quórum (2 de 3 bastam). Se o caído era "
              + "o escrivão da vez, em 6 segundos a vez passa ao próximo — "
              + "blocos continuam fechando sem ele." });
        }
        if (m.iniciado && antes === false && s) {
          registrar({ tom: "ok", titulo: `Nó ${nome} voltou ao ar`,
            texto: "Ele agora compara a própria altura com a dos vizinhos; se "
              + "estiver atrás, baixa a cadeia mais longa e CONFERE tudo "
              + "(lacres, elos, quórum, cada transação) antes de adotar — "
              + "sincronização por verificação, nunca por confiança." });
        }
        if (s?.aviso_adulteracao && !m.avisos[url]) {
          registrar({ tom: "ruim",
            titulo: `⚠ Nó ${nome} detectou ADULTERAÇÃO no próprio histórico`,
            texto: "Ao religar, ele revalidou a cadeia do disco e os lacres "
              + "não bateram: alguém editou o arquivo. O histórico falso foi "
              + "para a QUARENTENA (blocos.jsonl.adulterado-*, a prova fica "
              + "guardada) e o nó está ressincronizando a cadeia honesta dos "
              + "vizinhos — sem nenhuma intervenção manual. A rede rejeitou a "
              + "fraude sozinha." });
          m.avisos[url] = true;
        }
        m.vivos[url] = Boolean(s);
      }

      // --- consenso (topos iguais ou divergentes) ---
      const topos = new Set(vivos.map(([, s]) => s.topo));
      if (m.iniciado && vivos.length > 1) {
        if (topos.size > 1 && !m.divergente) {
          registrar({ tom: "alerta", titulo: "Topos divergentes (momentâneo)",
            texto: "Nem todo nó recebeu a última página ainda — normal logo "
              + "após um bloco fechar ou um nó voltar. O consenso converge "
              + "sozinho nos próximos segundos." });
        }
        if (topos.size === 1 && m.divergente) {
          registrar({ tom: "ok", titulo: "Consenso restabelecido",
            texto: `Os ${vivos.length} nós vivos apontam para o MESMO topo de `
              + "cadeia: a mesma história, byte a byte, nas três empresas." });
        }
        m.divergente = topos.size > 1;
      }

      // --- transações chegando à sala de espera ---
      const pendentes = vivos.reduce((s, [, r]) => s + (r.pendentes || 0), 0);
      if (m.iniciado && m.pendentes === 0 && pendentes > 0) {
        registrar({ tom: "info", titulo: "Transação na sala de espera (mempool)",
          texto: "Chegou assinada, foi pré-validada e repassada aos outros nós "
            + "(gossip). Agora aguarda o escrivão da vez juntá-la num bloco e "
            + "colher o quórum — só então vira definitiva." });
      }
      m.pendentes = pendentes;

      // --- blocos novos (lidos do nó vivo mais alto) ---
      const melhor = vivos.sort((a, b) => b[1].altura - a[1].altura)[0];
      if (melhor && melhor[1].altura > m.alturaVista) {
        const corpo = await blocosDoNo(melhor[0]);
        if (!ativo || !corpo?.blocos?.length) return;
        const blocos = corpo.blocos;
        const genese = blocos[0];
        m.validadores = genese?.config?.validadores || {};
        m.regras = genese?.config?.regras || null;

        if (!m.iniciado) {
          // primeira leitura: aprende o histórico sem narrar bloco a bloco
          for (const b of blocos) {
            for (const tx of b.transacoes || []) {
              if (tx.tipo === "compromisso") {
                const dd = tx.dados || {};
                m.escrows[dd.itinerario] = {
                  total: (dd.trechos || []).reduce((s, t) => s + (t.valor || 0), 0),
                  data_viagem: dd.data_viagem, trechos: dd.trechos || [],
                };
              }
            }
          }
          registrar({ tom: "info", titulo: "Observação iniciada",
            texto: `A cadeia já tem ${blocos.length} bloco(s) (gênese incluso) `
              + `e ${vivos.length} nó(s) vivo(s). Daqui em diante, cada `
              + "acontecimento da rede será narrado aqui — faça uma operação "
              + "em outra aba (um cadastro, uma reserva) e volte para ler o "
              + "que a blockchain fez com ela." });
        } else {
          const novos = blocos.filter(
            (b) => b.indice >= m.alturaVista && b.indice > 0);
          for (const b of novos) {
            registrar(narrarBloco(b));
            for (const tx of b.transacoes || []) {
              registrar(narrarTransacao(tx, b, {
                escrows: m.escrows, validadores: m.validadores,
                regras: m.regras,
              }));
            }
          }
        }
        m.alturaVista = melhor[1].altura;
      }
      // Só considera a observação "iniciada" depois de um ciclo que de fato
      // enxergou a rede E aprendeu o histórico — senão, um primeiro ciclo
      // sem resposta faria o seguinte narrar a cadeia inteira desde o bloco 1.
      if (vivos.length > 0 && m.alturaVista > 0) {
        m.iniciado = true;
      }
    }

    ciclo();
    const temporizador = setInterval(ciclo, INTERVALO);
    return () => { ativo = false; clearInterval(temporizador); };
  }, [nos, observando]);

  async function narrarHistorico() {
    const resumos = await Promise.all(
      nos.map(async (u) => [u, await resumoDoNo(u)]));
    const vivos = resumos.filter(([, s]) => s)
      .sort((a, b) => b[1].altura - a[1].altura);
    if (!vivos.length) {
      avisar("nenhum nó alcançável para ler a cadeia", "erro");
      return;
    }
    const corpo = await blocosDoNo(vivos[0][0]);
    if (!corpo?.blocos?.length) return;
    const blocos = corpo.blocos;
    const contexto = { escrows: {},
      validadores: blocos[0]?.config?.validadores || {},
      regras: blocos[0]?.config?.regras || null };
    registrar({ tom: "info",
      titulo: "Narração do histórico (do gênese ao topo)",
      texto: `Relendo os ${blocos.length} blocos existentes e narrando o que `
        + "cada um fez. Os eventos abaixo desta marca são o PASSADO da "
        + "cadeia, do mais antigo (embaixo) ao mais recente (em cima)." });
    for (const b of blocos.slice(1)) {
      registrar(narrarBloco(b));
      for (const tx of b.transacoes || []) {
        registrar(narrarTransacao(tx, b, contexto));
      }
    }
  }

  return (
    <section>
      <p className="sub">
        O diário da rede, narrado em tempo real: blocos fechando, dinheiro
        entrando e saindo do escrow, nós caindo, voltando e sendo pegos em
        adulteração — cada evento com a explicação do que a blockchain fez e
        por quê. A observação começa quando o site abre (mesmo com você em
        outra aba); para contar o que aconteceu ANTES, use "Narrar o
        histórico".
      </p>
      <div className="linha-nos">
        <button onClick={narrarHistorico}>
          📖 Narrar o histórico (do gênese ao topo)
        </button>
        <button className="secundario" onClick={() => setObservando(!observando)}>
          {observando ? "⏸ Pausar narração" : "▶ Retomar narração"}
        </button>
        <button className="fantasma" onClick={() => {
          setEventos([]);
          avisar("log limpo (os blocos continuam na cadeia — isto aqui é só a narração)", "info");
        }}>Limpar</button>
      </div>
      {eventos.length === 0 && (
        <div className="vazio">Aguardando o primeiro contato com os nós…</div>
      )}
      <div className="eventos">
        {eventos.map((e) => (
          <div key={e.id} className={`evento ${e.tom}`}>
            <div className="cabecalho-evento">
              <span className="hora-evento">{e.hora}</span>
              <b>{e.titulo}</b>
            </div>
            <div>{e.texto}</div>
            {e.mono && <div className="mono">{e.mono}</div>}
          </div>
        ))}
      </div>
    </section>
  );
}
