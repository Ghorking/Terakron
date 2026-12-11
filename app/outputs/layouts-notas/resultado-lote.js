 const resultDialog=byId('note-result-dialog');
 let receiptReview=null;
 const receiptReturn=elNote('button','Resultado do lote');receiptReturn.type='button';receiptReturn.hidden=true;
 notePreview.querySelector('.note-secondary-actions').append(receiptReturn);
 receiptReturn.onclick=()=>{if(receiptReview?.batch===noteBatch)batchReceipt();};
 function reviewReceiptNote(batch,index){
   if(batch!==noteBatch||lotRunning)return;
   const n=batch.notes[index];if(!n||n.savedMessage||n.previous_note||n.duplicateOf)return;
   receiptReview={batch,index};receiptReturn.hidden=false;
   resultDialog.close();openNotePage('portfolio-note');
   noteForm.hidden=true;noteSelector.selectedIndex=index;showSelectedNote();
   for(const tab of document.querySelectorAll('.investment-area-tabs button')){
     if(tab.textContent==='Importar notas de corretagem')tab.setAttribute('aria-current','page');
     else tab.removeAttribute('aria-current');
   }
   requestAnimationFrame(()=>{if(receiptReview?.batch===noteBatch){noteSelector.focus();noteSelector.scrollIntoView({block:'center'});}});
 }
 function reviewReceiptContinue(batch,index){
   if(receiptReview?.batch!==batch)return false;
   const n=batch?.notes[index];if(!n?.savedMessage&&!n?.skipped)return false;
   if(batch.assisted?.waiting===index)batch.assisted.waiting=null;
   batchReceipt();return true;
 }
 for(const button of resultDialog.querySelectorAll('button'))button.onclick=()=>resultDialog.close();
 resultDialog.addEventListener('close',()=>{
   const target=byId('note-finish');
   if(!target.disabled&&target.offsetWidth)target.focus();
   else if(noteReview.offsetWidth)noteReview.focus();
 });
 function batchReceipt(){
   if(!noteBatch)return;
   const body=byId('note-result-body'), groups=new Map();
   function add(group,title,detail){
     if(!groups.has(group))groups.set(group,[]);
     const item=elNote('li',title);
     if(detail)item.append(elNote('small',detail));
     groups.get(group).push(item);
   }
   const batch=noteBatch;
   for(const [index,n] of batch.notes.entries()){
     let group='pending',reason=n.error||'Aguardando importação';
     if(n.duplicateOf){group='duplicate';reason='Repetida no lote · '+n.duplicateOf;}
     else if(n.previous_note){group='existing';reason=n.previous_note.match==='other_account'?'Cadastrada em outra conta':'';}
     else if(n.savedMessage){group='saved';reason=n.savedMessage;}
     else if(n.skipped)reason='Nota pulada';
     else if(n.review?.pending?.length)reason='Ticker a conferir · '+n.review.pending.join(', ');
     if(group==='pending'&&!n.skipped)reason=n.error||notePendingDecision(n)||n.lotPendingReason||reason;
     if(group==='pending'&&n.difference_cents)reason+=' · diferença '+money.format(n.difference_cents/100);
     add(group,'Nota '+n.number,[reason,noteBatch.filesCount>1?n.document.file.name:''].filter(Boolean).join(' · '));
     if(group==='pending'){
       const link=elNote('button','Revisar nota');link.type='button';link.className='note-result-review';
       link.setAttribute('aria-label','Revisar nota '+n.number);link.onclick=()=>reviewReceiptNote(batch,index);
       groups.get(group).at(-1).append(link);
     }
     for(const w of n.negativeWarnings||[]){
       const line=elNote('small','Saldo negativo em '+w.account+' em '+noteDay(w.day)+' · '),value=elNote('span');
       signed(w.cents,value);line.append(value);groups.get(group).at(-1).append(line);
     }
   }
   for(const f of noteBatch.failed)add(f.message==='PDF protegido · pulado'?'skipped':'failed',f.file,f.message);
   const notes=noteBatch.notes.length,files=noteBatch.filesCount;
   body.replaceChildren(elNote('p',notes+(notes===1?' nota em ':' notas em ')+files+(files===1?' arquivo':' arquivos')));
   for(const [key,one,many] of [
     ['pending','nota pendente','notas pendentes'],['saved','nota importada','notas importadas'],
     ['existing','nota já cadastrada','notas já cadastradas'],['duplicate','nota repetida','notas repetidas'],
     ['skipped','arquivo pulado','arquivos pulados'],['failed','arquivo com erro','arquivos com erro']]){
     const items=groups.get(key);
     if(!items)continue;
     const group=elNote('details'),list=elNote('ul');
     group.open=key==='pending'||key==='failed'||(key==='saved'&&noteBatch.notes.some(n=>n.negativeWarnings?.length));
     group.append(elNote('summary',items.length+' '+(items.length===1?one:many)),list);
     list.append(...items);body.append(group);
   }
   if(!resultDialog.open)resultDialog.showModal();
 }
 // 08/12/2026: encerrar o lote (ou terminar todas as notas) leva ao Histórico de notas, com o resumo por cima.
 function finishNoteBatch(){
   try{if(resultDialog.open)resultDialog.close();}catch(error){}
   byId('note-history-open').click();
   for(const tab of document.querySelectorAll('.investment-area-tabs button')){
     if(tab.textContent==='Histórico de notas')tab.setAttribute('aria-current','page');
     else tab.removeAttribute('aria-current');
   }
   try{batchReceipt();}
   catch(error){console.error(error);}
 }
