const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname,'runtime/beta_static/beta.js'),'utf8');
const start = source.indexOf('const dailyCourse =');
const end = source.indexOf('async function showReleaseNotice',start);
const values = new Map(), nodes = {};
let day = '2026-11-22T23:45:00-03:00';
let storageBlocked = false;
class Clock extends Date {constructor(){super(day)}}
const ctx={
  Date:Clock,Intl,
  document:{addEventListener(){}},setInterval(){},
  localStorage:{
    getItem(key){if(storageBlocked)throw Error('Armazenamento indisponível');return values.get(key)??null;},
    setItem(key,value){if(storageBlocked)throw Error('Armazenamento indisponível');values.set(key,value);},
  },
  byId:id=>nodes[id]??={addEventListener(){}},
};
vm.runInNewContext(source.slice(start,end),ctx);
function tip(user){ctx.showDailyTip(user);return nodes['daily-guide'].href}
assert.equal(tip('A'),'/tutorial#conta');
assert.equal(tip('A'),'/tutorial#conta');
day='2026-11-23T00:01:00-03:00';
assert.equal(tip('A'),'/tutorial#receita');
assert.equal(tip('B'),'/tutorial#conta');
day='2026-11-29T12:00:00-03:00';
assert.equal(tip('A'),'/tutorial#despesa');
values.set('terakron:curso:antigo',JSON.stringify({date:'2026-11-28',index:4}));
assert.equal(tip('antigo'),'/tutorial#aparencia');
assert.equal(nodes['daily-topic'].textContent,'Mudar o tema e o layout');
assert.match(nodes['daily-steps'].textContent,/Menu → Aparência/);
assert.equal(tip('C'),'/tutorial#conta');
assert.equal(tip('antigo'),'/tutorial#aparencia');
day='2026-11-30T00:01:00-03:00';
assert.equal(tip('antigo'),'/tutorial#fluxo');
day='2026-12-01T00:01:00-03:00';
assert.equal(tip('antigo'),'/tutorial#conciliar');
storageBlocked=true;
assert.equal(tip('privado'),'/tutorial#conta');
day='2026-12-02T00:01:00-03:00';
assert.equal(tip('privado'),'/tutorial#receita');
console.log('Dica validada na virada de Brasília, em cadastros novos e antigos e com armazenamento bloqueado na aba.');
