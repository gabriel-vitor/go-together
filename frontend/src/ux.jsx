// Componentes de interface compartilhados: toasts de feedback, badges,
// endereços truncados com cópia, dinheiro, estrelas e estados vazios.

import { createContext, useCallback, useContext, useState } from "react";

// ------------------------------- toasts -------------------------------
const ContextoToast = createContext(() => {});

export function ProvedorToast({ children }) {
  const [toasts, setToasts] = useState([]);
  const avisar = useCallback((texto, tom = "info") => {
    const id = Math.random().toString(36).slice(2);
    setToasts((lista) => [...lista, { id, texto, tom }]);
    setTimeout(() => setToasts((lista) =>
      lista.filter((t) => t.id !== id)), 5500);
  }, []);
  return (
    <ContextoToast.Provider value={avisar}>
      {children}
      <div className="toasts">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.tom}`}>{t.texto}</div>
        ))}
      </div>
    </ContextoToast.Provider>
  );
}

export const useToast = () => useContext(ContextoToast);

// ----------------------------- identidade -----------------------------
export const CORES_EMPRESA = {
  vaijunto: "var(--vaijunto)",
  expresso: "var(--expresso)",
  rotasul: "var(--rotasul)",
};

export function corDaEmpresa(nome) {
  return CORES_EMPRESA[nome] || "var(--destaque)";
}

export function BadgeEmpresa({ nome }) {
  return (
    <span className="badge empresa" style={{ background: corDaEmpresa(nome) }}>
      {nome}
    </span>
  );
}

const TONS_STATUS = {
  comprometido: ["alerta", "pagamento retido (escrow)"],
  liberado: ["ok", "motoristas pagos"],
  cancelado: ["neutro", "devolvido pela regra da rede"],
  confirmada: ["ok", ""],
  cancelada: ["neutro", ""],
  cancelada_pelo_motorista: ["ruim", ""],
  cancelada_por_falha: ["ruim", ""],
};

export function BadgeStatus({ valor }) {
  const [tom, titulo] = TONS_STATUS[valor] || ["neutro", ""];
  return <span className={`badge ${tom}`} title={titulo}>{valor}</span>;
}

// Cor determinística por endereço (hash -> matiz): ajuda a RECONHECER o
// mesmo usuário em telas diferentes sem ler 64 caracteres de hex.
function matiz(hex) {
  return parseInt(String(hex).slice(0, 6) || "0", 16) % 360;
}

export function Endereco({ hex, n = 8 }) {
  const avisar = useToast();
  if (!hex) return <span className="mono">—</span>;
  const copiar = () => {
    navigator.clipboard?.writeText(hex)
      .then(() => avisar("endereço copiado", "info"))
      .catch(() => {});
  };
  return (
    <span className="endereco" title={`${hex}\n(clique para copiar)`}
      onClick={copiar}>
      <span className="cor"
        style={{ background: `hsl(${matiz(hex)} 65% 55%)` }} />
      {hex.slice(0, n)}…
    </span>
  );
}

// ------------------------------- valores -------------------------------
export function Dinheiro({ centavos }) {
  return (
    <span className="dinheiro">
      {(Number(centavos || 0) / 100).toFixed(2)}&nbsp;VJC
    </span>
  );
}

export function Estrelas({ valor, aoMudar }) {
  const estrelas = [1, 2, 3, 4, 5];
  if (!aoMudar) {
    return (
      <span className="estrelas">
        {estrelas.map((n) => (
          <span key={n} className={n <= valor ? "cheia" : "vazia"}>★</span>
        ))}
      </span>
    );
  }
  return (
    <span className="estrelas">
      {estrelas.map((n) => (
        <button key={n} type="button"
          className={n <= valor ? "cheia" : ""}
          onClick={() => aoMudar(n)}
          aria-label={`nota ${n}`}>★</button>
      ))}
    </span>
  );
}

// ------------------------------ diversos -------------------------------
export function Vazio({ children }) {
  return <div className="vazio">{children}</div>;
}

export function Girando() {
  return <span className="girando" aria-label="carregando" />;
}

export function EventoReputacao({ evento }) {
  const tons = { avaliacao: "ok", denuncia: "ruim",
                 ausencia: "ruim", cancelamento_tardio: "alerta" };
  return (
    <div style={{ display: "flex", gap: 8, alignItems: "baseline",
                  flexWrap: "wrap", padding: "3px 0" }}>
      <span className={`badge ${tons[evento.categoria] || "neutro"}`}>
        {evento.categoria.replace("_", " ")}
      </span>
      {"nota" in evento && <Estrelas valor={evento.nota} />}
      {evento.comentario && <span>“{evento.comentario}”</span>}
      <span className="mono">{evento.itinerario}</span>
    </div>
  );
}
