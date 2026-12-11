const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const code=fs.readFileSync('runtime/beta_static/beta.js','utf8');
const fn=code.slice(code.indexOf('function syncCardOpeningDue()'),code.indexOf('function clearCardPreview()'));
for(const [balance,hidden,expected] of [['0,00',true,''],['100,00',true,''],['-0,00',true,''],['-100,00',false,'2026-11-20']]){
 const label={hidden:false},due={value:'2026-11-20',closest:()=>label};
 vm.runInNewContext(fn+';syncCardOpeningDue()', {byId:()=>({elements:{initial_balance:{value:balance},opening_due:due}})});
 assert.equal(label.hidden,hidden);assert.equal(due.value,expected);
}
console.log('APROVADO: vencimento inicial condicional, zero/credito limpos e divida preservada');
