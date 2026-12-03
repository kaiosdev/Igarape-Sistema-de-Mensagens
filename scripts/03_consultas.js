// IGARAPE - 03_consultas.js
// Executa as cinco consultas criticas (secao 4.2) e as operacoes das regras de
// negocio, imprimindo o plano de execucao de cada uma.
// Uso:  mongosh "mongodb://localhost:27017/?directConnection=true" scripts/03_consultas.js

db = db.getSiblingDB("igarape");

const CONVERSA = "cnv-8f3a21";
const EU = "usr-0003";

function titulo(t) { print("\n=== " + t + " ==="); }

// Mostra se o plano usou indice (IXSCAN) ou varreu a colecao (COLLSCAN).
function plano(explicacao) {
  const stats = explicacao.executionStats || {};
  let no = explicacao.queryPlanner ? explicacao.queryPlanner.winningPlan : {};
  let estagio = "?", indice = "-";
  while (no) {
    if (no.indexName) { indice = no.indexName; }
    if (no.stage === "IXSCAN" || no.stage === "COLLSCAN") { estagio = no.stage; break; }
    no = no.inputStage || no.queryPlan || (no.inputStages ? no.inputStages[0] : null);
  }
  print("  plano: " + estagio + " (" + indice + ")" +
        " | devolvidos: " + stats.nReturned +
        " | examinados: " + stats.totalDocsExamined +
        " | ms: " + stats.executionTimeMillis);
}

// --------------------------------------------------------------------------
titulo("Q1 - 50 mensagens mais recentes da conversa (RF01.4)");
const q1 = db.mensagens.find({ conversa_id: CONVERSA })
             .sort({ ts: -1 }).limit(50);
print("  retornou: " + q1.toArray().length + " mensagens");
plano(db.mensagens.find({ conversa_id: CONVERSA }).sort({ ts: -1 }).limit(50)
        .explain("executionStats"));

// --------------------------------------------------------------------------
titulo("Q2 - conversas do usuario, por atividade (RF02)");
const pipelineQ2 = [
  { $match: { "participantes.usuario_id": EU } },
  { $sort:  { "ultima_mensagem.ts": -1 } },
  { $limit: 30 },
  { $addFields: {
      eu: { $arrayElemAt: [
        { $filter: { input: "$participantes", as: "p",
                     cond: { $eq: ["$$p.usuario_id", EU] } } }, 0] } } },
  { $project: { nome: 1, tipo: 1, ultima_mensagem: 1, nao_lidas: "$eu.nao_lidas" } }
];
db.conversas.aggregate(pipelineQ2).forEach(function (c) {
  print("  " + c._id + " | nao lidas: " + c.nao_lidas +
        " | previa: " + (c.ultima_mensagem ? c.ultima_mensagem.previa : "-"));
});
plano(db.conversas.explain("executionStats").aggregate(pipelineQ2));

// --------------------------------------------------------------------------
titulo("Q3 - galeria de midias da conversa (RN01)");
const filtroQ3 = { conversa_id: CONVERSA,
                   tipo: { $in: ["imagem", "audio", "documento"] },
                   apagada: null };
print("  retornou: " + db.mensagens.find(filtroQ3).sort({ ts: -1 }).limit(30).toArray().length);
plano(db.mensagens.find(filtroQ3).sort({ ts: -1 }).limit(30).explain("executionStats"));

// --------------------------------------------------------------------------
titulo("Q4 - a mensagem ja foi gravada? (RNF07)");
const achada = db.mensagens.findOne({ conversa_id: CONVERSA, client_msg_id: "cli-0007" });
print("  encontrada: " + (achada ? achada._id : "nenhuma"));
plano(db.mensagens.find({ conversa_id: CONVERSA, client_msg_id: "cli-0007" })
        .explain("executionStats"));

// --------------------------------------------------------------------------
titulo("RNF07 - o reenvio da mesma mensagem nao duplica");
try {
  db.mensagens.insertOne({
    conversa_id: CONVERSA, client_msg_id: "cli-0007", de: "usr-0001",
    ts: new Date(), tipo: "texto", conteudo: { texto: "reenvio" },
    reacoes: [], status: { entregue_a: [], lida_por: [] }, apagada: null
  });
  print("  ATENCAO: a duplicata foi aceita. Confira o indice ux_msg_client.");
} catch (e) {
  print("  OK: o indice unico rejeitou (codigo " + e.code + ")");
}

// --------------------------------------------------------------------------
titulo("RF03 - reagir, sem duplicar o contador");
const alvo = db.mensagens.findOne({ conversa_id: CONVERSA, tipo: "texto" });
db.mensagens.updateOne({ _id: alvo._id, "reacoes.emoji": { $ne: "\u{1F44D}" } },
                       { $push: { reacoes: { emoji: "\u{1F44D}", usuarios: ["usr-0002"] } } });
// Mesmo usuario reage de novo: $addToSet mantem a contagem em 1.
db.mensagens.updateOne({ _id: alvo._id, "reacoes.emoji": "\u{1F44D}" },
                       { $addToSet: { "reacoes.$.usuarios": "usr-0002" } });
const comReacao = db.mensagens.findOne({ _id: alvo._id });
print("  reacoes: " + JSON.stringify(comReacao.reacoes));
print("  contador do emoji: " + comReacao.reacoes[0].usuarios.length + " (esperado: 1)");

// --------------------------------------------------------------------------
titulo("Q5 / RN02 - apagar para todos so dentro de 15 minutos");
const limite = new Date(Date.now() - 15 * 60 * 1000);

const recente = db.mensagens.findOne({ conversa_id: CONVERSA, ts: { $gte: limite },
                                       apagada: null });
const antiga  = db.mensagens.findOne({ conversa_id: CONVERSA, ts: { $lt: limite },
                                       apagada: null });

[["recente", recente], ["antiga", antiga]].forEach(function (par) {
  const nome = par[0], m = par[1];
  if (!m) { print("  " + nome + ": nenhuma mensagem para testar"); return; }
  const r = db.mensagens.updateOne(
    { _id: m._id, de: m.de, ts: { $gte: limite }, apagada: null },
    { $set: { apagada: { em: new Date(), por: m.de, escopo: "todos" }, conteudo: {} } }
  );
  print("  " + nome + " (" + m.ts.toISOString() + "): " +
        (r.modifiedCount ? "apagou" : "recusou - so e possivel apagar no aparelho"));
});

// --------------------------------------------------------------------------
titulo("RN03 - status de leitura (assincrono, idempotente)");
db.mensagens.updateMany(
  { conversa_id: CONVERSA, de: { $ne: EU } },
  { $addToSet: { "status.lida_por": EU } },
  { writeConcern: { w: 1 } }
);
db.conversas.updateOne(
  { _id: CONVERSA, "participantes.usuario_id": EU },
  { $set: { "participantes.$.nao_lidas": 0, "participantes.$.ultima_leitura": new Date() } }
);
print("  mensagens marcadas como lidas por " + EU + ": " +
      db.mensagens.countDocuments({ "status.lida_por": EU }));

titulo("Badge - total de nao lidas do usuario");
const badge = db.conversas.aggregate([
  { $match: { "participantes.usuario_id": EU } },
  { $unwind: "$participantes" },
  { $match: { "participantes.usuario_id": EU } },
  { $group: { _id: null, total: { $sum: "$participantes.nao_lidas" } } }
]).toArray();
print("  total: " + (badge.length ? badge[0].total : 0));

print("\nFim. Todas as consultas acima devem aparecer como IXSCAN.");
