const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('runtime/beta_static/beta.js','utf8');
// A expressão ocupa mais de uma linha desde a 1.0085; captura até o ponto e vírgula final.
const match=source.match(/const isOverdue = ([\s\S]*?);\r?\n/);assert.ok(match);
const fn=vm.runInNewContext('('+match[1]+')',{overdueToday:'2026-11-12'});
for(const [item,expected] of [[{state:'Previsto',day:'2026-11-11'},true],[{state:'Confirmado · previsto',day:'2026-11-11'},true],[{state:'Previsto',day:'2026-11-12'},false],[{state:'Previsto',day:'2026-11-13'},false],[{state:'Confirmado',day:'2026-11-11'},false],[{state:'Previsto',day:''},false],[{state:'Previsto',day:'2026-11-11',projected_invoice:true},false]])assert.equal(fn(item),expected);
console.log('APROVADO: alerta considera somente previsoes vencidas com data, exclui realizados e projecoes de fatura');
