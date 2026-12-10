import { useState } from "react";

import Auditor from "./auditor/Auditor.jsx";
import LogDidatico from "./log/LogDidatico.jsx";
import Acesso from "./sistema/Acesso.jsx";
import Motorista from "./sistema/Motorista.jsx";
import Passageiro from "./sistema/Passageiro.jsx";
import { corDaEmpresa, ProvedorToast } from "./ux.jsx";

const ABAS = ["Passageiro", "Motorista", "Auditor", "Log"];
const ABAS_SEM_LOGIN = new Set(["Auditor", "Log"]);

export default function App() {
  const [aba, setAba] = useState("Passageiro");
  const [sessao, setSessao] = useState(null);

  const precisaLogin = !ABAS_SEM_LOGIN.has(aba) && !sessao;
  return (
    <ProvedorToast>
      <main>
        <header className="topo">
          <div className="marca">
            <div className="logotipo">VJ</div>
            <div>
              <h1>VAIJUNTO</h1>
              <small>consórcio de caronas · ledger distribuído</small>
            </div>
          </div>
          <nav className="abas">
            {ABAS.map((nome) => (
              <button key={nome}
                className={aba === nome ? "aba ativa" : "aba"}
                onClick={() => setAba(nome)}>{nome}</button>
            ))}
          </nav>
          {sessao && (
            <div className="sessao">
              <span className="chip-usuario">
                <span className="ponto"
                  style={{ background: corDaEmpresa(sessao.empresa) }} />
                {sessao.usuario}@{sessao.empresa}
              </span>
              <button className="secundario" onClick={() => setSessao(null)}>
                Sair
              </button>
            </div>
          )}
        </header>
        {aba === "Auditor" && <Auditor />}
        {/* O Log fica SEMPRE montado (só escondido): ele observa a rede desde
            que o site abre, então o que você fizer nas outras abas aparece
            narrado quando voltar aqui. */}
        <div style={{ display: aba === "Log" ? "block" : "none" }}>
          <LogDidatico />
        </div>
        {precisaLogin && <Acesso aoEntrar={setSessao} />}
        {sessao && aba === "Passageiro" && (
          <Passageiro key={sessao.token} sessao={sessao} />
        )}
        {sessao && aba === "Motorista" && (
          <Motorista key={sessao.token} sessao={sessao} />
        )}
      </main>
    </ProvedorToast>
  );
}
