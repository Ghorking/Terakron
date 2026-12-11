const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const src=fs.readFileSync(path.join(__dirname,'outputs/layouts-notas/lote-assistido.js'),'utf8');
const a=src.indexOf(' function lotConflict'),b=src.indexOf(' function lotHalt');
const c={};vm.createContext(c);vm.runInContext(src.slice(a,b),c);
const trade=(side,extra={})=>({market:'vista',side,quantity:10,day_trade_quantity:0,security:'EMPRESA ON',instrument:{ticker:'EXMP3'},...extra});
const note=(number,trades)=>({number,broker:'XP',trading_day:'2026-05-28',signature:'ok',trades,review:{choices:{},pending:[],deduct:false,post_irrf:true}});
let n=note('1',[trade('C')]),o=note('2',[trade('V')]),d={deduct:false};
assert(c.lotConflict(n,{notes:[n,o]}));
for(const extra of [{market:'futuros'},{instrument:{ticker:'OUTR3'}},{day_trade_quantity:10},{option_month:'12/26'}]){
 assert(!c.lotConflict(n,{notes:[n,note('2',[trade('V',extra)])]}));
}
assert(!c.lotConflict(n,{notes:[n,{...o,broker:'BTG'}]}));
assert(!c.lotConflict(n,{notes:[n,{...o,error:'falha',trades:[]}]}));
assert(c.lotConflict(n,{notes:[n,note('2',[trade('V',{market:'fracionario'})])]}));
assert.equal(c.lotReason(n,d,{notes:[n]}),'');
n={...n,withholding_cents:10,review:{...n.review,deduct:true,deduct_inferred:true}};
assert.equal(c.lotReason(n,d,{notes:[n]}),'');
n.review.deduct_inferred=false;assert.match(c.lotReason(n,d,{notes:[n]}),/IRRF/);
n=note('1',[trade('C')]);n.partial_day_trade=[{}];
assert.match(c.lotReason(n,d,{notes:[n]}),/day trade/);
n.review.choices.confirm_day_trade_split=true;assert.equal(c.lotReason(n,d,{notes:[n]}),'');
n.ai_repair={};assert.match(c.lotReason(n,d,{notes:[n]}),/IA/);
n.review.choices.confirm_ai_reading=true;assert.equal(c.lotReason(n,d,{notes:[n]}),'');
n.review.pending=['EXMP3'];assert.match(c.lotReason(n,d,{notes:[n]}),/códigos/);
console.log('APROVADO: mercados, corretoras, quantidade residual, IRRF inferido, confirmação parcial e leitura assistida.');
