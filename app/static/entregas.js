/* IGARAPE - confirmacao de entrega (RN03), ativa em todas as telas logadas. */

(function () {
  "use strict";

  if (typeof io === "undefined") return;

  io().on("mensagem_recebida", function (dados) {
    fetch("/api/conversa/" + encodeURIComponent(dados.conversa_id) + "/entregue", { method: "POST" })
      .catch(function () { /* a proxima abertura da lista confirma de novo */ });
  });
})();
