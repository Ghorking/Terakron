const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = readFileSync(path.join(__dirname, 'outputs/layouts-notas/investimentos.js'), 'utf8');
class Element {
  constructor() { this.children = []; this.textContent = ''; }
  append(...children) { this.children.push(...children); }
  text() { return this.textContent + this.children.map(c => typeof c === 'string' ? c : c.text()).join(''); }
}
const context = {document:{createElement:() => new Element()}, leveDonut:() => null};
vm.createContext(context);
vm.runInContext(source.slice(source.indexOf('function investmentDistribution('),
  source.indexOf('function investmentPositionCard(')), context);
const records = {assets:[{id:1,kind:'Fundo'},{id:2,kind:'Ação'},{id:3,kind:'CDB'}]};
function rows(values) {
  const section = context.investmentDistribution(values.map(([asset,cents])=>({asset,cents})), records,
    (cents,element)=>{element.textContent=String(cents);});
  return section.children.map(child=>child.text());
}
assert.deepEqual(rows([[1,3000],[2,1000],[1,null],[3,null]]).slice(1),
  ['Fundo3000 · 75% do valor coberto · 1 sem cotação','Ação1000 · 25% do valor coberto','CDBSem cotação · 1 sem cotação','2 posições sem cotaçãoFundo · 1 sem cotaçãoCDB · 1 sem cotação']);
assert.deepEqual(rows([[1,3000],[2,1000]]).slice(1),['Fundo3000 · 75%','Ação1000 · 25%']);
assert.deepEqual(rows([[1,5000],[2,-1000]]).slice(1),['Fundo5000 · 125% do valor coberto','Ação-1000 · -25% do valor coberto']);
assert.deepEqual(rows([[2,1000],[1,3000]]).slice(1),['Fundo3000 · 75%','Ação1000 · 25%']);
assert(!rows([[1,0],[2,null]]).join(' ').includes('%'));
console.log('APROVADO: distribuição por classe com cobertura integral, parcial, posições negativas e denominador zero.');
