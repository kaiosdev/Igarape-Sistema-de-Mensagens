// IGARAPE - 02_seed.js
// Carga inicial: 4 usuarios, 2 conversas e 121 mensagens alternando os 5 tipos.
// Uso:  mongosh "mongodb://localhost:27017/?directConnection=true" scripts/02_seed.js

db = db.getSiblingDB("igarape");

db.usuarios.deleteMany({});
db.conversas.deleteMany({});
db.mensagens.deleteMany({});

db.usuarios.insertMany([
  { _id: "usr-0001", nome: "Edson Silva (Adm)", telefone: "+5592990000001" },
  { _id: "usr-0002", nome: "Gustavo Souza", telefone: "+5592990000002" },
  { _id: "usr-0003", nome: "Marcelo Barros", telefone: "+5592990000003" },
  { _id: "usr-0004", nome: "Kaio Sobral", telefone: "+5592990000004" }
]);

const agora = new Date();
const minutos = function (n) { return new Date(agora.getTime() - n * 60000); };

db.conversas.insertOne({
  _id: "cnv-8f3a21",
  tipo: "grupo",
  nome: "Turma SI 2026",
  criada_em: minutos(60 * 24 * 60),
  participantes: [
    { usuario_id: "usr-0001", papel: "admin",  nao_lidas: 0, ultima_leitura: agora },
    { usuario_id: "usr-0002", papel: "membro", nao_lidas: 3, ultima_leitura: minutos(30) },
    { usuario_id: "usr-0003", papel: "membro", nao_lidas: 1, ultima_leitura: minutos(10) },
    { usuario_id: "usr-0004", papel: "membro", nao_lidas: 0, ultima_leitura: agora }
  ],
  ultima_mensagem: {
    de: "usr-0001", tipo: "texto",
    previa: "Mensagem de demonstracao numero 119.", ts: minutos(1)
  }
});

db.conversas.insertOne({
  _id: "cnv-11bb02",
  tipo: "individual",
  nome: null,
  criada_em: minutos(60 * 24 * 30),
  participantes: [
    { usuario_id: "usr-0002", papel: "membro", nao_lidas: 0, ultima_leitura: agora },
    { usuario_id: "usr-0003", papel: "membro", nao_lidas: 0, ultima_leitura: minutos(120) }
  ],
  ultima_mensagem: {
    de: "usr-0002", tipo: "texto", previa: "Combinado, ate amanha.", ts: minutos(60)
  }
});

// RN01: midia nunca entra no banco; o documento guarda URL e metadados.
const conteudoDe = function (tipo, i) {
  return {
    texto:       { texto: "Mensagem de demonstracao numero " + i + "." },
    imagem:      { url: "/midia/exemplo.svg", mime: "image/svg+xml",
                   largura: 480, altura: 320, bytes: 695, nome_arquivo: "exemplo.svg" },
    audio:       { url: "/midia/exemplo.wav", mime: "audio/wav",
                   duracao_s: 1.4, bytes: 22444, nome_arquivo: "exemplo.wav" },
    localizacao: { lat: -3.1386, lon: -58.4449, rotulo: "ICET/UFAM" }
  }[tipo];
};

const tipos = ["texto", "imagem", "audio", "texto", "localizacao"];
const lote = [];
for (let i = 0; i < 120; i++) {
  const tipo = tipos[i % 5];
  lote.push({
    conversa_id: "cnv-8f3a21",
    client_msg_id: "cli-" + String(i).padStart(4, "0"),
    de: i % 2 ? "usr-0001" : "usr-0002",
    ts: minutos(120 - i),
    tipo: tipo,
    conteudo: conteudoDe(tipo, i),
    reacoes: [],
    status: { entregue_a: [], lida_por: [] },
    apagada: null
  });
}
lote.push({
  conversa_id: "cnv-11bb02",
  client_msg_id: "cli-ind-0001",
  de: "usr-0002",
  ts: minutos(60),
  tipo: "texto",
  conteudo: { texto: "Combinado, ate amanha." },
  reacoes: [],
  status: { entregue_a: ["usr-0003"], lida_por: ["usr-0003"] },
  apagada: null
});

const inseridas = db.mensagens.insertMany(lote).insertedIds;
// Liga a previa de cada conversa a sua ultima mensagem.
[lote.length - 2, lote.length - 1].forEach(function (i) {
  db.conversas.updateOne(
    { _id: lote[i].conversa_id },
    { $set: { "ultima_mensagem.mensagem_id": inseridas[i] } }
  );
});
print("usuarios: " + db.usuarios.countDocuments({}));
print("conversas: " + db.conversas.countDocuments({}));
print("mensagens: " + db.mensagens.countDocuments({}));
