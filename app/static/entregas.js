/* IGARAPE - confirmacao de entrega (RN03), ativa em todas as telas logadas. */

(function () {
  "use strict";

  if (typeof io === "undefined") return;

  const socket = io();
  let espera = null;
  let pedido = 0;

  // Busca a coluna ja montada pelo servidor (Q2: ordem, previa e contador,
  // respeitando o que o usuario apagou so para ele) e troca o conteudo.
  async function atualizarLista() {
    const atualPedido = ++pedido;
    const resposta = await fetch("/conversas");
    if (!resposta.ok) return;
    const html = await resposta.text();
    if (atualPedido !== pedido) return;   // ja existe um pedido mais novo
    const nova = new DOMParser().parseFromString(html, "text/html");
    ["#titulo-conversas", ".conversation-list"].forEach(function (seletor) {
      const atual = document.querySelector(seletor);
      const recente = nova.querySelector(seletor);
      if (!atual || !recente) return;
      recente.querySelectorAll("a.conversation").forEach(function (a) {
        a.classList.toggle("active", location.pathname.startsWith(a.getAttribute("href")));
      });
      atual.innerHTML = recente.innerHTML;
    });
  }

  // Junta eventos proximos em uma unica busca.
  function agendarLista() {
    clearTimeout(espera);
    espera = setTimeout(atualizarLista, 300);
  }

  // "connect" cobre o que mudou enquanto a pagina carregava ou reconectava.
  ["connect", "mensagem_recebida", "mensagem_nova", "mensagem_alterada", "status_atualizado"]
    .forEach(function (evento) { socket.on(evento, agendarLista); });

  socket.on("mensagem_recebida", function (dados) {
    fetch("/api/conversa/" + encodeURIComponent(dados.conversa_id) + "/entregue", { method: "POST" })
      .catch(function () { /* a proxima abertura da lista confirma de novo */ });
  });
})();
