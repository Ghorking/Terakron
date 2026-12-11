const layoutNames = ['TeraKron', 'Painel de conferência', 'Compacto', 'Visão do lote', 'Mesa de conferência',
  'Lote e mesa sem tarja', 'Compacto do arquivo original'];
const baseSide = document.querySelector('.side');
const metrics = baseSide.querySelector('.panel');
const feePanel = document.querySelector('#fees').parentElement;
const choices = document.querySelector('.note-choices');
const [ratePanel, taxPanel] = choices.children;
const assetPanel = document.querySelector('#assets').parentElement;
const reconcilePanel = document.querySelector('#reconcile');
metrics.classList.add('metrics-section');
feePanel.classList.add('fee-section');
ratePanel.classList.add('rate-section');
assetPanel.classList.add('asset-section');
const columns = el('div', undefined, 'alt-columns');
columns.setAttribute('aria-hidden', 'true');
for (const label of ['Ativo','Operação','Qtd.','Preço médio (R$)','Valor bruto','Taxas B3','Outros custos']) columns.append(el('span',label));
assetPanel.insertBefore(columns,$('assets'));
const pending = el('aside',undefined,'alt-pending');
const pendingTitle = el('h2');
const tickerLink = el('a','Conferir ticker','alt-ticker');
tickerLink.href='#ticker1';
pending.append(pendingTitle,tickerLink);
document.querySelector('.layout').append(pending);
const switcher = el('nav');
switcher.id='layouts';
switcher.setAttribute('aria-label','Propostas de layout');
for (const [index,name] of layoutNames.entries()) {
  const link=el('a',String(index+1));
  link.href='#layout-'+(index+1);
  link.title='Layout '+(index+1)+' · '+name;
  link.setAttribute('aria-label',link.title);
  link.addEventListener('click',()=>selectLayout(index+1));
  switcher.append(link);
}
document.querySelector('header').append(switcher);
function updateLayoutFields() {
  const n=notes[idx], a=calc(n);
  const box=$('fees');
  const fees=Array.from(box.querySelectorAll('.fact:not(.fee-total)'));
  fees.forEach((node,i)=>{
    node.classList.add(i<3?'b3':'other');
    node.style.setProperty('--fee-row',String(2+(i<3?i:i-3)));
  });
  for (const [label,column] of [['Taxas B3','b3'],['Outros custos','other']]) {
    if (!box.querySelector('.alt-fee.'+column)) box.append(el('div',label,'alt-fee '+column));
  }
  if (!$('facts').querySelector('.alt-total')) fact($('facts'),'Total das despesas',-total(a.fees)).classList.add('alt-total');
  const missing=n.orders.findIndex(o=>!o.auto && !catalog.some(x=>x.id===o.asset && x.issuer===o.custodyIssuer));
  tickerLink.hidden=missing<0;
  if(missing>=0) tickerLink.href='#ticker'+missing;
  const count=reasons(n).length;
  pendingTitle.textContent=document.body.classList.contains('compact-mode')?(count===1?'1 pendência':count+' pendências'):'Conferência da importação';
}
function selectLayout(number) {
  const alt=[2,3,7].includes(number);
  const compact=[3,7].includes(number);
  document.body.classList.toggle('desk-mode',number===5||number===6);
  document.body.classList.toggle('hybrid-mode',number===6);
  document.body.classList.toggle('source-compact',number===7);
  document.body.classList.toggle('batch-mode',number===4);
  document.body.classList.remove('review-open');
  $('batch-view').hidden=number!==4 || !$('final').hidden;
  if(number===4) updateBatch();
  if(number===5||number===6) updateDesk();
  if(number===6) updateHybridNotes();
  document.body.classList.toggle('alternate',alt);
  document.body.classList.toggle('compact-mode',compact);
  if(alt) {
    pending.append(reconcilePanel,taxPanel);
    feePanel.append(ratePanel);
  } else {
    feePanel.insertBefore(reconcilePanel,$('adjust'));
    choices.append(ratePanel,taxPanel);
  }
  Array.from(switcher.children).forEach((link,i)=>link.setAttribute('aria-current',String(i+1===number)));
  updateLayoutFields();
}
function readLayout() {
  const match=/^#layout-([1-7])$/.exec(location.hash);
  if(match) selectLayout(Number(match[1]));
}
window.addEventListener('hashchange',readLayout);
window.addEventListener('nota-atualizada',updateLayoutFields);


const batch=$('batch-view');
function updateBatch() {
  const metrics=[notes.length,cash(total(notes.map(n=>n.printed))),total(notes.map(n=>n.orders.length)),total(notes.filter(n=>!n.saved).map(n=>reasons(n).length))];
  batch.querySelectorAll('.metric').forEach((node,i)=>node.textContent=metrics[i]);
  batch.querySelector('.alert').hidden=!metrics[3];
  const rows=batch.querySelector('tbody');
  rows.replaceChildren();
  for(const [index,n] of notes.entries()) for(const o of n.orders){
    const asset=catalog.find(item=>item.id===o.asset);
    const row=el('tr');
    const assetButton=el('button',asset?.code || 'Conferir ticker','asset-jump');
    assetButton.onclick=()=>{idx=index;render();openBatchReview();};
    for(const value of [n.day.split('-').reverse().join('/'),'Corretora Exemplo',assetButton,el('span',o.side,'badge '+o.side.toLowerCase()),String(total(o.fills.map(f=>f[0]))),amount(gross(o)*(o.side==='Compra'?-1:1))]){
      const cell=el('td');cell.append(value);row.append(cell);
    }
    rows.append(row);
  }
}
function openBatchReview(){
  batch.hidden=true;document.body.classList.add('review-open');$('which').focus();
}
batch.querySelector('.upload-area').onclick=openBatchReview;
batch.querySelector('.btn-primary').onclick=openBatchReview;
batch.querySelector('.footer-actions button').onclick=openBatchReview;
batch.querySelector('.btn-secondary').onclick=()=>{batch.hidden=true;finish();};
const backToBatch=el('button','Voltar ao lote','batch-back');
backToBatch.onclick=()=>{selectLayout(4);batch.querySelector('.upload-area').focus();};
document.querySelector('main .head').append(backToBatch);
$('resume').addEventListener('click',()=>{if(document.body.classList.contains('batch-mode'))openBatchReview();});

const desk=el('section',undefined,'desk-summary');
desk.setAttribute('aria-label','Conferência da nota selecionada');
const deskValues=el('div',undefined,'desk-values'),deskAction=el('button',undefined,'desk-action');
desk.append(deskValues,deskAction);
document.querySelector('#work>.panel').after(desk);
const hybridNotes=el('nav',undefined,'hybrid-notes');
hybridNotes.setAttribute('aria-label','Notas no PDF');
desk.before(hybridNotes);
function updateHybridNotes(){
  hybridNotes.replaceChildren();
  for(const [index,n] of notes.entries()){
    const button=el('button',(index+1)+'/'+notes.length+' · '+n.id+' · '+(n.saved?'Importada':(n.skipped?'Pulada':(reasons(n).length?'Pendente':'Pronta'))));
    button.type='button';
    button.setAttribute('aria-current',String(index===idx));
    button.onclick=()=>{idx=index;render();hybridNotes.children[index]?.focus()};
    hybridNotes.append(button);
  }
}
function updateDesk(){
  const n=notes[idx], a=calc(n);
  deskValues.replaceChildren();
  fact(deskValues,'Líquido impresso',n.printed,true);
  fact(deskValues,'Líquido calculado',a.net??'A decidir');
  fact(deskValues,'Diferença',a.diff??'A decidir');
  desk.dataset.matched=String(a.diff===0);
  let action,control;
  const tickerIndex=n.orders.findIndex(o=>!o.auto&&!catalog.some(x=>x.id===o.asset&&x.issuer===o.custodyIssuer));
  if(n.saved){action='Ver resultado do lote';control=$('finish');}
  else if(n.discount===null){action='Definir desconto do IRRF';control=document.querySelector('#taxchoice input');}
  else if(tickerIndex>=0){action='Conferir ticker';control=$('ticker'+tickerIndex);}
  else if(a.diff){action='Escolher despesa para o ajuste';control=$('targetFee');}
  else if(!n.saved && n.postTax===null && n.ir+n.dt){action='Decidir lançamento do IRRF';control=document.querySelector('#postchoice input');}
  else {action='Ir para importar nota';control=$('commit');}
  deskAction.textContent=action+' →';
  deskAction.onclick=()=>{control.scrollIntoView({block:'center'});control.focus({preventScroll:true});};
}
window.addEventListener('nota-atualizada',()=>{
 if(document.body.classList.contains('batch-mode'))updateBatch();
 if(document.body.classList.contains('desk-mode'))updateDesk();
 if(document.body.classList.contains('hybrid-mode'))updateHybridNotes();
});
selectLayout(1);
readLayout();

