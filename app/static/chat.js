/* IGARAPE - interface do chat.
   Fala com a API em /api/... e recebe eventos em tempo real por WebSocket.
   Se o cliente Socket.IO nao carregar, cai para atualizacao periodica. */

(function () {
  "use strict";

  const painel = document.querySelector(".chat");
  const CONVERSA = painel.dataset.conversa;
  const EU = painel.dataset.usuario;
  const NOMES = JSON.parse(painel.dataset.nomes || "{}");

  const PARTICIPANTES = JSON.parse(painel.dataset.participantes || "[]");

  // crypto.randomUUID so existe em HTTPS ou localhost; pelo IP da rede local
  // (celular) geramos o identificador com getRandomValues.
  function novoId() {
    if (crypto.randomUUID) return crypto.randomUUID();
    return Array.from(crypto.getRandomValues(new Uint8Array(16)), function (b) {
      return b.toString(16).padStart(2, "0");
    }).join("");
  }

  function nomeDe(id) {
    return NOMES[id] || id;
  }

  const lista = document.getElementById("mensagens");
  const aviso = document.getElementById("aviso");
  const botaoMais = document.getElementById("carregar-mais");

  const EMOJIS = ["\u{1F44D}", "❤️", "\u{1F602}", "\u{1F62E}", "\u{1F622}"];

  let maisAntiga = null;   // ts da mensagem mais antiga ja carregada
  let temMais = true;
  const porId = new Map();

  function mostrarAviso(texto, erro) {
    aviso.textContent = texto;
    aviso.className = "aviso" + (erro ? " erro" : "");
    clearTimeout(mostrarAviso.timer);
    mostrarAviso.timer = setTimeout(function () {
      aviso.className = "aviso escondido";
    }, 6000);
  }

  function hora(iso) {
    const d = new Date(iso);
    return d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  }

  function marcaDeStatus(m) {
    if (!m.minha) return "";
    // "Lida" so quando todos os outros participantes leram.
    const lidaPor = m.status.lida_por || [];
    const outros = PARTICIPANTES.filter(function (id) { return id !== m.de; });
    const lida = outros.length > 0 && outros.every(function (id) { return lidaPor.includes(id); });
    const entregue = (m.status.entregue_a || []).length > 0;
    if (lida) return '<span class="status status-read" title="Lida">✓✓</span>';
    if (entregue) return '<span class="status" title="Entregue">✓✓</span>';
    return '<span class="status" title="Enviada">✓</span>';
  }

  function corpoDaMensagem(m) {
    if (m.apagada) {
      return '<em class="deleted-message">⊘ Esta mensagem foi apagada.</em>';
    }
    const c = m.conteudo || {};
    switch (m.tipo) {
      case "texto":
        return escapar(c.texto || "");
      case "imagem":
        return '<a href="' + escapar(c.url) + '" target="_blank">' +
               '<img class="miniatura" src="' + escapar(c.url) + '" alt=""></a>' +
               '<small>' + escapar(c.nome_arquivo || "") + " · " + bytes(c.bytes) +
               (c.largura ? " · " + c.largura + "x" + c.altura : "") + "</small>";
      case "audio":
        return '<audio controls src="' + escapar(c.url) + '"></audio>' +
               "<small>" + (c.duracao_s ? c.duracao_s + "s · " : "") + bytes(c.bytes) + "</small>";
      case "documento":
        return '<div class="document-card"><span class="file-icon">\u{1F4C4}</span><span><b><a href="' +
               escapar(c.url) + '" target="_blank">' + escapar(c.nome_arquivo || "documento") +
               "</a></b><small>" + bytes(c.bytes) + "</small></span></div>";
      case "localizacao":
        return '<div class="location-card"><span class="location-pin">\u{1F4CD}</span><span><b>' +
               escapar(c.rotulo || "Localização") + "</b><small>" + c.lat + ", " + c.lon + "</small>" +
               '<a target="_blank" href="https://www.openstreetmap.org/?mlat=' + c.lat + "&mlon=" + c.lon +
               "#map=16/" + c.lat + "/" + c.lon + '">Abrir no mapa</a></span></div>';
      default:
        return escapar(m.tipo);
    }
  }

  function bytes(n) {
    if (!n) return "";
    if (n < 1024) return n + " B";
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
    return (n / 1048576).toFixed(1) + " MB";
  }

  function escapar(texto) {
    const div = document.createElement("div");
    div.textContent = texto == null ? "" : String(texto);
    return div.innerHTML;
  }

  function desenhar(m) {
    let li = porId.get(m.id);
    if (!li) {
      li = document.createElement("li");
      li.dataset.id = m.id;
      porId.set(m.id, li);
    }
    li.className = "mensagem message-row " + (m.minha ? "minha own" : "dele other");

    const reacoes = (m.reacoes || [])
      .map(function (r) {
        return '<button class="reacao reaction' + (r.eu ? " selected" : "") +
               '" data-emoji="' + escapar(r.emoji) + '">' +
               escapar(r.emoji) + " <b>" + r.total + "</b></button>";
      })
      .join("");

    const menu = m.apagada ? "" :
      '<button class="reaction-add" aria-label="Adicionar reação">＋</button>' +
      '<div class="reaction-menu">' +
        EMOJIS.map(function (e) {
          return '<button class="add-reacao" data-emoji="' + e + '">' + e + "</button>";
        }).join("") +
      "</div>";

    const botaoApagar = m.pode_apagar
      ? '<button class="apagar delete-action" title="Apagar para todos (RN02)">Apagar para todos</button>'
      : "";
    const botaoApagarParaMim =
      '<button class="apagar-para-mim delete-action" title="Apagar só para mim (RN02)">Apagar para mim</button>';

    li.innerHTML =
      "<div>" +
        '<div class="bubble">' +
          (m.minha ? "" : '<b class="author">' + escapar(nomeDe(m.de)) + "</b>") +
          "<div>" + corpoDaMensagem(m) + "</div>" +
          '<span class="message-meta">' + hora(m.ts) + " " + marcaDeStatus(m) + "</span>" +
        "</div>" +
        '<div class="message-actions">' +
          '<div class="reaction-wrap">' + reacoes + menu + "</div>" +
          botaoApagar +
          botaoApagarParaMim +
        "</div>" +
      "</div>";
    return li;
  }

  function inserir(m, noFim) {
    const li = desenhar(m);
    if (!li.isConnected) {
      if (noFim) lista.appendChild(li);
      else lista.insertBefore(li, lista.firstChild);
    }
  }

  function noFim() {
    lista.scrollTop = lista.scrollHeight;
  }

  async function carregar(antesDe) {
    const url = "/api/conversa/" + encodeURIComponent(CONVERSA) + "/mensagens" +
                (antesDe ? "?antes_de=" + encodeURIComponent(antesDe) : "");
    const resposta = await fetch(url);
    if (!resposta.ok) {
      mostrarAviso("Falha ao carregar mensagens (HTTP " + resposta.status + ").", true);
      return;
    }
    const dados = await resposta.json();
    temMais = dados.tem_mais;

    if (antesDe) {
      // Pagina anterior: insere no topo, de baixo para cima.
      for (let i = dados.mensagens.length - 1; i >= 0; i--) inserir(dados.mensagens[i], false);
    } else {
      dados.mensagens.forEach(function (m) { inserir(m, true); });
      noFim();
    }
    if (dados.mensagens.length) {
      maisAntiga = dados.mensagens[0].ts;
    }
    botaoMais.style.display = temMais ? "" : "none";
    const haNaoLida = dados.mensagens.some(function (m) {
      return !m.minha && !(m.status.lida_por || []).includes(EU);
    });
    if (haNaoLida) confirmarLeitura();
  }

  // RN03: so publica o evento; a interface nao espera a gravacao.
  function confirmar(evento) {
    fetch("/api/conversa/" + encodeURIComponent(CONVERSA) + "/" + evento, { method: "POST" })
      .catch(function () { /* a proxima abertura da conversa confirma de novo */ });
  }

  let leituraPendente = false;

  // "Lida" so vale com a conversa visivel; se estiver oculta, fica para depois.
  function confirmarLeitura() {
    leituraPendente = document.visibilityState !== "visible";
    if (!leituraPendente) confirmar("lida");
  }

  document.addEventListener("visibilitychange", function () {
    if (leituraPendente) confirmarLeitura();
  });

  function remover(id) {
    const li = porId.get(id);
    if (li) li.remove();
    porId.delete(id);
  }

  async function recarregarMensagem(id) {
    const resposta = await fetch("/api/mensagem/" + encodeURIComponent(id));
    if (resposta.status === 404) remover(id);
    if (!resposta.ok) return;
    const dados = await resposta.json();
    desenhar(dados.mensagem);
  }

  async function enviar(corpo) {
    const resposta = await fetch("/api/conversa/" + encodeURIComponent(CONVERSA) + "/mensagens", {
      method: "POST",
      body: corpo,
    });
    if (!resposta.ok) {
      const texto = await resposta.text();
      mostrarAviso("Não foi possível enviar: " + texto, true);
      return null;
    }
    const dados = await resposta.json();
    // Se o WebSocket ja desenhou, nao sobrescreve com um status mais antigo.
    if (!porId.has(dados.mensagem.id)) inserir(dados.mensagem, true);
    noFim();
    return dados;
  }

  // ---------- formularios ----------

  document.getElementById("forma-texto").addEventListener("submit", async function (e) {
    e.preventDefault();
    const campo = document.getElementById("texto");
    const texto = campo.value.trim();
    if (!texto) return;
    const corpo = new FormData();
    corpo.append("tipo", "texto");
    corpo.append("texto", texto);
    corpo.append("client_msg_id", novoId());
    campo.value = "";
    await enviar(corpo);
  });

  document.getElementById("forma-arquivo").addEventListener("submit", async function (e) {
    e.preventDefault();
    const tipo = document.getElementById("tipo-arquivo").value;
    const entrada = document.getElementById("arquivo");
    const arquivo = entrada.files[0];
    if (!arquivo) return;

    const corpo = new FormData();
    corpo.append("tipo", tipo);
    corpo.append("arquivo", arquivo);
    corpo.append("client_msg_id", novoId());

    // Metadados medidos aqui e gravados no documento (RN01).
    try {
      if (tipo === "imagem") {
        const dim = await dimensoesDaImagem(arquivo);
        corpo.append("largura", dim.largura);
        corpo.append("altura", dim.altura);
      } else if (tipo === "audio") {
        corpo.append("duracao_s", await duracaoDoAudio(arquivo));
      }
    } catch (erro) {
      /* metadados sao opcionais; segue sem eles */
    }

    const dados = await enviar(corpo);
    if (dados) {
      entrada.value = "";
      e.target.classList.add("escondido");
      noFim();
    }
  });

  document.getElementById("forma-local").addEventListener("submit", async function (e) {
    e.preventDefault();
    const corpo = new FormData();
    corpo.append("tipo", "localizacao");
    corpo.append("lat", document.getElementById("lat").value);
    corpo.append("lon", document.getElementById("lon").value);
    corpo.append("rotulo", document.getElementById("rotulo").value);
    corpo.append("client_msg_id", novoId());
    // Fecha o painel so se o envio deu certo.
    if (await enviar(corpo)) {
      e.target.classList.add("escondido");
      noFim();
    }
  });

  document.getElementById("forma-reenvio").addEventListener("submit", async function (e) {
    e.preventDefault();
    const texto = document.getElementById("texto-reenvio").value.trim();
    const mesmoId = novoId();

    function montar() {
      const c = new FormData();
      c.append("tipo", "texto");
      c.append("texto", texto);
      c.append("client_msg_id", mesmoId);   // mesmo identificador nas duas vezes
      return c;
    }
    const primeira = await enviar(montar());
    const segunda = await enviar(montar());
    if (segunda && segunda.duplicada) {
      mostrarAviso("Segunda tentativa recusada pelo índice único: nada foi duplicado (RNF07/Q4).");
    } else if (primeira && segunda) {
      mostrarAviso("Atenção: a segunda gravação NÃO foi recusada. Confira o índice ux_msg_client.", true);
    }
  });

  botaoMais.addEventListener("click", function () {
    if (maisAntiga) carregar(maisAntiga);
  });

  // ---------- reacoes e exclusao ----------

  lista.addEventListener("click", async function (e) {
    const alvo = e.target.closest("button");
    if (!alvo) return;
    const li = e.target.closest("li.mensagem");
    if (!li) return;
    const id = li.dataset.id;

    if (alvo.classList.contains("reaction-add")) {
      alvo.nextElementSibling.classList.toggle("aberto");
      return;
    }

    if (alvo.classList.contains("add-reacao") || alvo.classList.contains("reacao")) {
      const corpo = new FormData();
      corpo.append("emoji", alvo.dataset.emoji);
      const resposta = await fetch("/api/mensagem/" + encodeURIComponent(id) + "/reacao", {
        method: "POST", body: corpo,
      });
      if (resposta.ok) {
        const dados = await resposta.json();
        desenhar(dados.mensagem);
      }
      return;
    }

    if (alvo.classList.contains("apagar-para-mim")) {
      const resposta = await fetch("/api/mensagem/" + encodeURIComponent(id) + "/apagar-para-mim", {
        method: "POST",
      });
      if (resposta.ok) {
        remover(id);
        mostrarAviso("Mensagem apagada só para você.");
      } else {
        mostrarAviso("Não foi possível apagar (HTTP " + resposta.status + ").", true);
      }
      return;
    }

    if (alvo.classList.contains("apagar")) {
      const resposta = await fetch("/api/mensagem/" + encodeURIComponent(id) + "/apagar", {
        method: "POST",
      });
      const dados = await resposta.json();
      if (dados.apagou) {
        await recarregarMensagem(id);
        mostrarAviso("Mensagem apagada para todos.");
      } else {
        mostrarAviso(dados.motivo, true);
      }
    }
  });

  // ---------- menu de anexos e teste de reenvio ----------

  const menuAnexo = document.getElementById("menu-anexo");
  const formaArquivo = document.getElementById("forma-arquivo");
  const formaLocal = document.getElementById("forma-local");
  const ACEITOS = {
    imagem: [".png,.jpg,.jpeg,.gif,.webp,.svg", "Imagem"],
    audio: [".ogg,.mp3,.m4a,.wav,.webm", "Áudio"],
    documento: [".pdf,.txt,.csv,.zip,.docx,.xlsx,.pptx", "Documento"],
  };

  document.getElementById("abrir-anexo").addEventListener("click", function () {
    menuAnexo.classList.toggle("escondido");
  });

  menuAnexo.addEventListener("click", function (e) {
    const botao = e.target.closest("button");
    if (!botao) return;
    const tipo = botao.dataset.anexo;
    menuAnexo.classList.add("escondido");
    formaLocal.classList.toggle("escondido", tipo !== "localizacao");
    formaArquivo.classList.toggle("escondido", tipo === "localizacao");
    if (tipo === "localizacao") mostrarMapa();
    if (tipo !== "localizacao") {
      document.getElementById("tipo-arquivo").value = tipo;
      document.getElementById("rotulo-arquivo").textContent = ACEITOS[tipo][1];
      const entrada = document.getElementById("arquivo");
      entrada.value = "";
      entrada.accept = ACEITOS[tipo][0];
    }
  });

  // ---------- escolha da localizacao ----------

  const campoLat = document.getElementById("lat");
  const campoLon = document.getElementById("lon");
  let mapa = null;
  let pino = null;

  function marcar(lat, lon) {
    campoLat.value = lat.toFixed(6);
    campoLon.value = lon.toFixed(6);
    if (mapa) pino.setLatLng([lat, lon]);
  }

  // Sem internet o Leaflet nao carrega, e os campos continuam funcionando.
  function mostrarMapa() {
    if (typeof L === "undefined") return;
    if (!mapa) {
      const inicio = [Number(campoLat.value), Number(campoLon.value)];
      mapa = L.map("mapa").setView(inicio, 14);
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19, attribution: "&copy; OpenStreetMap",
      }).addTo(mapa);
      pino = L.circleMarker(inicio, { radius: 9, color: "#086b62", fillOpacity: 0.7 }).addTo(mapa);
      mapa.on("click", function (e) {
        const ponto = e.latlng.wrap();
        marcar(ponto.lat, ponto.lng);
        document.getElementById("rotulo").value = "Local escolhido no mapa";
      });
    }
    mapa.invalidateSize();
  }

  document.getElementById("usar-posicao").addEventListener("click", function () {
    // O navegador so libera o GPS em HTTPS ou localhost.
    if (!window.isSecureContext || !navigator.geolocation) {
      mostrarAviso("Neste endereço o navegador bloqueia o GPS. Toque no mapa para escolher o local.", true);
      return;
    }
    navigator.geolocation.getCurrentPosition(function (posicao) {
      marcar(posicao.coords.latitude, posicao.coords.longitude);
      document.getElementById("rotulo").value = "Minha localização";
      if (mapa) mapa.setView([posicao.coords.latitude, posicao.coords.longitude], 16);
    }, function () {
      mostrarAviso("Não foi possível obter sua posição. Toque no mapa para escolher o local.", true);
    }, { timeout: 10000 });
  });

  document.getElementById("abrir-reenvio").addEventListener("click", function () {
    document.getElementById("forma-reenvio").classList.toggle("escondido");
  });

  // ---------- tempo real ----------

  function ligarTempoReal() {
    if (typeof io === "undefined") {
      mostrarAviso("Tempo real indisponível (Socket.IO não carregou). Atualizando a cada 3 s.", true);
      setInterval(function () { carregar(); }, 3000);
      return;
    }
    const socket = io();
    socket.on("connect", function () {
      socket.emit("entrar", { conversa_id: CONVERSA });
    });
    socket.on("mensagem_nova", function (dados) {
      if (dados.conversa_id !== CONVERSA) return;
      if (porId.has(dados.mensagem.id)) return;
      const m = dados.mensagem;
      // A carga e transmitida do ponto de vista do autor; ajusta para quem recebe.
      m.minha = m.de === EU;
      m.pode_apagar = m.minha && m.pode_apagar;
      inserir(m, true);
      noFim();
      if (!m.minha) confirmarLeitura();
    });
    socket.on("mensagem_alterada", function (dados) {
      if (dados.conversa_id !== CONVERSA) return;
      recarregarMensagem(dados.mensagem_id);
    });
    socket.on("status_atualizado", function (dados) {
      if (dados.conversa_id !== CONVERSA) return;
      // O worker gravou entrega/leitura: recarrega as marcas das minhas mensagens.
      porId.forEach(function (li, id) {
        if (li.classList.contains("minha")) recarregarMensagem(id);
      });
    });
  }

  // ---------- utilitarios de metadados ----------

  function dimensoesDaImagem(arquivo) {
    return new Promise(function (resolver, rejeitar) {
      const url = URL.createObjectURL(arquivo);
      const img = new Image();
      img.onload = function () {
        resolver({ largura: img.naturalWidth, altura: img.naturalHeight });
        URL.revokeObjectURL(url);
      };
      img.onerror = function () { URL.revokeObjectURL(url); rejeitar(new Error("imagem")); };
      img.src = url;
    });
  }

  function duracaoDoAudio(arquivo) {
    return new Promise(function (resolver, rejeitar) {
      const url = URL.createObjectURL(arquivo);
      const a = document.createElement("audio");
      a.preload = "metadata";
      a.onloadedmetadata = function () {
        resolver(a.duration);
        URL.revokeObjectURL(url);
      };
      a.onerror = function () { URL.revokeObjectURL(url); rejeitar(new Error("audio")); };
      a.src = url;
    });
  }

  carregar().then(ligarTempoReal);
})();
