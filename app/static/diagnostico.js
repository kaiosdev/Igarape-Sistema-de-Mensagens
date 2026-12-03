(function () {
  const area = document.getElementById("replicas");
  const recado = document.getElementById("replica-recado");
  const botao = document.getElementById("derrubar");
  let primarioAnterior = null;

  function cartao(icone, titulo, detalhe, classe) {
    const el = document.createElement("div");
    el.className = "replica " + classe;
    [["span", icone], ["b", titulo], ["small", detalhe]].forEach(function (par) {
      const filho = document.createElement(par[0]);
      filho.textContent = par[1];
      el.appendChild(filho);
    });
    return el;
  }

  function desenhar(dados) {
    area.replaceChildren();
    if (!dados.nos.length) {
      area.appendChild(cartao("🗄️", "Um nó só", "sem réplicas", "primario"));
      recado.textContent = "Para ver réplicas e eleição, rode: python scripts/replicaset.py iniciar";
      botao.classList.add("escondido");
      return;
    }
    dados.nos.forEach(function (no) {
      const porta = "porta " + no.host.split(":").pop();
      if (!no.vivo) area.appendChild(cartao("💤", "Fora do ar", porta, "morto"));
      else if (no.papel === "PRIMARY") area.appendChild(cartao("👑", "Primário", porta, "primario"));
      else if (no.papel === "SECONDARY") {
        const atraso = no.atraso_s === null ? "sem primário" : "atraso " + no.atraso_s + " s";
        area.appendChild(cartao("📄", "Secundário", porta + " · " + atraso, "secundario"));
      } else area.appendChild(cartao("⏳", no.papel, porta, "morto"));
    });
    const primario = dados.nos.find(function (n) { return n.papel === "PRIMARY" && n.vivo; });
    if (primario && primarioAnterior && primario.host !== primarioAnterior) {
      recado.textContent = "🗳️ Houve eleição: a porta " + primario.host.split(":").pop() + " é o novo primário.";
    }
    if (primario) primarioAnterior = primario.host;
    botao.classList.toggle("escondido", dados.nome !== "igarape-local" || !primario);
  }

  async function atualizar() {
    try {
      const resposta = await fetch("/api/replicas");
      if (resposta.ok) desenhar(await resposta.json());
      else recado.textContent = "🗳️ Elegendo um novo primário…";
    } catch (e) {
      recado.textContent = "Sem resposta da aplicação.";
    }
    setTimeout(atualizar, 2000);
  }

  botao.addEventListener("click", async function () {
    botao.classList.add("escondido");
    const resposta = await fetch("/api/replicas/derrubar-primario", { method: "POST" });
    recado.textContent = resposta.ok
      ? "💥 Primário desligado. Aguarde a eleição. Para religá-lo: python scripts/replicaset.py iniciar"
      : "Só é possível pelo próprio computador, no replica set local.";
  });

  desenhar(JSON.parse(area.dataset.inicial));
  setTimeout(atualizar, 2000);
})();
