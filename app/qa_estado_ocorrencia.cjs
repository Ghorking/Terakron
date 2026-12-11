const fs = require('node:fs');
const assert = require('node:assert/strict');
const source = fs.readFileSync('runtime/beta_static/beta.js', 'utf8');
function handler(marker) {
  const start = source.indexOf(marker);
  const end = source.indexOf('\n});', start);
  assert(start >= 0 && end > start, 'Manipulador não encontrado');
  return source.slice(start + marker.length, end);
}
// Desde a regra de 26/11/2026 (preservar o rascunho), trocar o estado não sobrescreve a data digitada.
const statusHandler = new Function('event', 'editingEntry', 'renderRecurrence', 'renderOccurrenceAction', 'editableStandaloneEntry',
  handler("byId('entry-form').elements.status.addEventListener('change', event => {"));
const realizeHandler = new Function('event', 'editingEntry', 'renderOccurrenceAction',
  handler("byId('entry-form').elements.realize.addEventListener('change', event => {"));
const fields = {day:{value:'2026-11-03'},status:{value:'movements'},realize:{checked:false}};
const entry = {occurrence:{number:1},realized:false,day:'2026-11-03',expected_day:'2026-11-03'};
let actions = 0;
statusHandler({target:{form:{elements:fields}}},entry,()=>{},()=>{actions++},()=>false);
assert.equal(fields.realize.checked, true);
assert.equal(fields.day.value, '2026-11-03');
fields.status.value = 'planned';
statusHandler({target:{form:{elements:fields}}},entry,()=>{},()=>{actions++},()=>false);
assert.equal(fields.realize.checked, false);
assert.equal(fields.day.value, '2026-11-03');
fields.day.value = '';
statusHandler({target:{form:{elements:fields}}},entry,()=>{},()=>{actions++},()=>false);
assert.equal(fields.day.value, '2026-11-03', 'data vazia volta para a data prevista');
fields.day.value = '2026-11-20';
realizeHandler({target:{checked:true,form:{elements:fields}}},entry,()=>{actions++});
assert.equal(fields.status.value, 'movements');
assert.equal(fields.day.value, '2026-11-20', 'data digitada é preservada');
realizeHandler({target:{checked:false,form:{elements:fields}}},entry,()=>{actions++});
assert.equal(fields.status.value, 'planned');
assert.equal(actions, 5);
const outsider = {realized:true,day:'2026-11-03'};
fields.realize.checked = false; fields.status.value = 'movements';
statusHandler({target:{form:{elements:fields}}},outsider,()=>{},()=>{actions++},()=>false);
assert.equal(fields.realize.checked, false, 'lançamento realizado sem ocorrência não é alterado');
assert(source.includes("(editingEntry?.occurrence && !editingEntry.realized)"));
console.log('APROVADO: estado e confirmação de ocorrência sincronizados, preservando a data digitada.');
