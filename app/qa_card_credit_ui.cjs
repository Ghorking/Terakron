const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const src=fs.readFileSync('runtime/beta_static/beta.js','utf8');const f=src.slice(src.indexOf('function renderCardPurchases('),src.indexOf('async function loadMoreCardPurchases()'));
// Elemento mínimo com os recursos usados pela listagem atual (rótulos, botões e versão móvel).
const node=()=>({textContent:'',className:'',dataset:{},hidden:false,children:[],append(...c){this.children.push(...c)},prepend(...c){this.children.unshift(...c)},setAttribute(){},addEventListener(){}});
const rows=[];const body={rows,insertRow(){const row={...node(),cells:[],insertCell(){const c=node();this.cells.push(c);return c;}};rows.push(row);return row;}};
const table={tBodies:[body],hidden:false},more=node(),message=node();
const ctx={workspace:'ws-qa',classifications:{categories:[{id:7,label:'Mercado'}]},cardPurchaseActionGeneration:0,purchaseHistoryQueries:new Map(),
  window:{matchMedia:()=>({matches:false})},glyphIcons:{},setUiGlyph(button,_icon,text){button.textContent=text},
  byId:id=>({'card-purchases':table,'card-purchases-more':more,'card-purchase-message':message}[id]),document:{createElement:node},
  appendSecondary:(c,k,t)=>{c.note=(c.note||'')+' '+t},signed:(n,c)=>{c.amount=n},openCardRefund(){},openCardRealization(){},openCardPlanCancel(){},
  openCardPurchaseSchedule(){},openCardPurchaseEdit(){},openCardPurchaseClone(){},openCardDeleteReview(){}};
vm.runInNewContext(f+';this.renderCardPurchases=renderCardPurchases',ctx);
ctx.renderCardPurchases({id:1,active:true},{rows:[{id:9,installments:1,first_installment:1,entry:{realized_day:'2026-11-10',description:'Compra',cents:237100,label:'Confirmado',category_id:7,revision:1},credits:[{day:'2026-11-11',cents:237100,reason:'Correção',cancellation_reason:null},{day:'2026-11-12',cents:100,reason:'Ajuste',cancellation_reason:'Revertido'}]}],next_before:null});
assert.equal(rows.length,3);assert.match(rows[0].cells[1].note,/Mercado/);assert.equal(rows[0].cells[4].amount,-237100);
assert.equal(rows[1].cells[1].textContent,'↳ Crédito: Compra');assert.equal(rows[1].cells[4].amount,237100);assert.equal(rows[1].cells[2].textContent,'Crédito');
assert.equal(rows[2].cells[2].textContent,'Crédito cancelado');assert.match(rows[2].cells[1].note,/Cancelado: Revertido/);
assert.equal(more.hidden,true);assert.equal(message.textContent,'');
console.log('APROVADO: créditos e cancelamento exibidos junto à compra');
