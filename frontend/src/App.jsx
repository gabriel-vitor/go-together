import { useState } from "react";

import Auditor from "./auditor/Auditor.jsx";
import Acesso from "./sistema/Acesso.jsx";
import Motorista from "./sistema/Motorista.jsx";
import Passageiro from "./sistema/Passageiro.jsx";

const ABAS = ["Passageiro", "Motorista", "Auditor"];

export default function App() {
  const [aba, setAba] = useState("Passageiro");
  const [sessao, setSessao] = useState(null);

  const precisaLogin = aba !== "Auditor" && !sessao;
  return (
    <main>
      <header className="topo">
        <h1>VAIJUNTO — Consórcio de Caronas</h1>
        <nav className="abas">
          {ABAS.map((nome) => (
            <button key={nome}
              className={aba === nome ? "aba ativa" : "aba"}
              onClick={() => setAba(nome)}>{nome}</button>
          ))}
        </nav>
        {sessao && (
          <div className="sessao">
            <span>{sessao.usuario}@{sessao.empresa}</span>
            <button className="secundario" onClick={() => setSessao(null)}>
              Sair
            </button>
          </div>
        )}
      </header>
      {aba === "Auditor" && <Auditor />}
      {precisaLogin && <Acesso aoEntrar={setSessao} />}
      {sessao && aba === "Passageiro" && (
        <Passageiro key={sessao.token} sessao={sessao} />
      )}
      {sessao && aba === "Motorista" && (
        <Motorista key={sessao.token} sessao={sessao} />
      )}
    </main>
  );
}
