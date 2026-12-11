// Importação sequencial. Cada confirmação exige uma prévia nova do servidor.
 const lotDialog=byId('note-batch-settings'), lotAction=elNote('button','Importar em lote');
 lotAction.type='button';lotAction.hidden=true;
 notePreview.querySelector('.note-secondary-actions').prepend(lotAction);
 const lotField=name=>lotDialog.querySelector('[name="'+name+'"]');
 const lotUi=name=>lotDialog.querySelector('[data-'+name+']');
 let lotRunning=false,lotStop=false;
 function lotState(batch){
   return batch.assisted||(batch.assisted={ignored:new Set(),done:new Set(),defaults:null,key:null,pending:null});
 }
 function lotStore(s){
   try{sessionStorage.setItem(s.key,JSON.stringify({defaults:s.defaults,pending:s.pending,ignored:[...s.ignored]}));}
   catch(e){throw Error('O progresso não pôde ser guardado nesta aba. Confira a nota individualmente.');}
 }
 async function lotLoad(batch){
   const state=lotState(batch);if(state.key)return state;
   const docs=[...new Set(batch.notes.map(n=>n.document))],hash=async data=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),x=>x.toString(16).padStart(2,'0')).join('');
   const hashes=new Map();for(const doc of docs)hashes.set(doc,await hash(await doc.file.arrayBuffer()));
   const ids=batch.notes.map(n=>[hashes.get(n.document),n.note_index,String(n.number)]);
   state.key='tk-note-batch-'+await hash(new TextEncoder().encode(JSON.stringify([workspace,batch.account_id,ids])));
   let last;try{last=JSON.parse(sessionStorage.getItem(state.key)||'null');}catch(e){}
   if(last){state.pending=Number.isInteger(last.pending)?last.pending:null;state.defaults=last.defaults;state.ignored=new Set(Array.isArray(last.ignored)?last.ignored:[]);}
   return state;
 }
 function lotBusy(value){
   lotRunning=value;lotUi('settings').disabled=value;lotUi('run').hidden=value;
   lotUi('individual').hidden=value;lotUi('pause').hidden=!value;lotUi('pause').disabled=false;
 }
 lotDialog.addEventListener('cancel',e=>{if(lotRunning){e.preventDefault();lotStop=true;}});
 lotUi('pause').onclick=()=>{lotStop=true;lotUi('pause').disabled=true;};
 lotUi('individual').onclick=()=>{if(noteBatch)lotState(noteBatch).waiting=null;lotDialog.close();};
 async function offerLot(batch){
   if(!batch||batch.notes.length<=3)return;
   lotAction.hidden=false;
   try{const state=await lotLoad(batch);if(noteBatch!==batch||noteDialog.hidden)return;
     const d=state.defaults||{attach:true,deduct:false,post:true,method:'value',duplicates:'skip'};
     for(const name of ['attach','deduct','post'])lotField(name).checked=d[name]===true;
     for(const name of ['method','duplicates'])lotField(name).value=d[name];
     lotUi('count').textContent=batch.notes.length+' notas · '+noteAccount.selectedOptions[0].textContent;
     lotUi('progress').textContent=batch.failed.length?batch.failed.length+' arquivo(s) sem leitura estão fora do lote. Consulte o resultado para ver quais.':state.pending!==null?'Existe uma confirmação anterior a verificar.':'';
     lotBusy(false);if(!lotDialog.open)lotDialog.showModal();
   }catch(e){if(noteBatch===batch)noteStatus.textContent=e.message;}
 }
 lotAction.onclick=()=>{if(!lotRunning)offerLot(noteBatch);};
 function lotConflict(n,batch){
   const market=t=>['vista','fracionario'].includes(t.market)?'avista':t.market;
   const comparable=t=>['avista','opcao de compra','opcao de venda'].includes(market(t));
   const available=t=>(t.quantity||0)-(t.day_trade_quantity||0)>0;
   return batch.notes.some(o=>o!==n&&!o.duplicateOf&&!o.error&&
     String(o.broker||'').trim().toLowerCase()===String(n.broker||'').trim().toLowerCase()&&
     !(o.number===n.number&&o.broker===n.broker)&&o.trading_day===n.trading_day&&
     o.trades?.some(b=>n.trades.some(a=>comparable(a)&&comparable(b)&&available(a)&&available(b)&&
       a.side!==b.side&&market(a)===market(b)&&(a.option_month||'')===(b.option_month||'')&&
       ((a.instrument?.ticker&&b.instrument?.ticker)?a.instrument.ticker===b.instrument.ticker:
         Boolean(a.security&&a.security===b.security)))));
 }
 function lotReason(n,d,batch){
   if(n.error)return n.error;
   if(n.previous_note||n.duplicateOf)return 'Possível duplicidade. Confira a identidade e a conta.';
   if(!n.signature||!n.review||!Array.isArray(n.trades)||!n.trades.length)return 'Leitura incompleta.';
   const r=n.review;
   if(n.trade_edit_volume_difference_cents||n.trade_edit_gross_difference_cents)return 'Os valores editados divergem da nota.';
   const decision=notePendingDecision(n);if(decision)return decision;
   if(r.deduct===null||r.post_irrf===null||(n.withholding_cents&&r.deduct!==d.deduct&&!r.deduct_inferred))return 'Confira o IRRF desta nota.';
   if(lotConflict(n,batch))return 'Confira possíveis operações entre notas do mesmo pregão.';
   return '';
 }
 function notePendingDecision(n){
   const reasons=[],r=n.review||{};
   if(n.partial_day_trade&&!r.choices?.confirm_day_trade_split)reasons.push('Confirme a divisão entre day trade e operação comum.');
   if(n.ai_repair&&!r.choices?.confirm_ai_reading)reasons.push('Confira e confirme a leitura feita pela IA.');
   if(n.tradeDraft)reasons.push('Confira as alterações de quantidade e preço antes de importar.');
   if(r.pending?.length)reasons.push('Confira os códigos dos ativos: '+r.pending.join(', ')+'.');
   return reasons.join(' ');
 }
 function lotHalt(i,reason){
   lotState(noteBatch).waiting=i;
   lotDialog.close();noteSelector.selectedIndex=i;showSelectedNote();
   const existing=noteBatch.notes[i].previous_note;
   if(existing?.id&&existing.match!=='other_account'){
     const edit=elNote('button','Revisar nota cadastrada');edit.type='button';edit.onclick=()=>openNoteEdit(existing.id,()=>{noteStatus.textContent='Nota atualizada. Pule a cópia para continuar o lote.';});
     byId('note-registered').append(' ',edit);
   }
   noteStatus.textContent='Lote pausado · '+reason+' Ao confirmar ou pular esta nota, as próximas seguem com as escolhas do lote.';
 }
 function lotContinue(batch,index){
   const s=batch?.assisted;
   if(!s?.defaults||s.waiting!==index||lotRunning||batch!==noteBatch)return false;
   const note=batch.notes[index];
   if(!note?.savedMessage&&!note?.skipped&&!s.ignored.has(index))return false;
   s.waiting=null;
   const scope=workspace;
   queueMicrotask(()=>{if(noteBatch!==batch||workspace!==scope||noteDialog.hidden||lotRunning)return;
     if(!lotDialog.open)lotDialog.showModal();void runAssistedLot(s.defaults,index+1);});
   return true;
 }
 lotUi('run').onclick=()=>runAssistedLot();
 async function runAssistedLot(defaults,resumeAt=0){
   if(lotRunning||!noteBatch)return;
   const batch=noteBatch,scope=workspace,gen=noteRequest,state=lotState(batch);
   const current=()=>noteBatch===batch&&workspace===scope&&noteRequest===gen&&!noteDialog.hidden;
   const d=defaults||{method:lotField('method').value,duplicates:lotField('duplicates').value,attach:lotField('attach').checked,deduct:lotField('deduct').checked,post:lotField('post').checked};
   state.waiting=null;
   lotBusy(true);lotStop=false;let i=0;const deferred=[];
   function defer(n,reason){n.lotPendingReason=reason;deferred.push(i);}
   try{
     state.defaults=d;lotStore(state);
     const order=batch.notes.map((_,index)=>index).filter(index=>index>=resumeAt);
     for(let j=0;j<resumeAt;j++){const previous=batch.notes[j];if(previous.lotPendingReason&&!previous.savedMessage&&!previous.skipped&&!state.done.has(j)&&!state.ignored.has(j))deferred.push(j);}if(order.includes(state.pending)){order.splice(order.indexOf(state.pending),1);order.unshift(state.pending);}
     for(i of order){
       if(!current())return;
       if(lotStop){lotDialog.close();noteStatus.textContent='Lote pausado por você. Use Importar em lote para continuar.';return;}
       let n=batch.notes[i];
       if(n.savedMessage||n.skipped||state.ignored.has(i)||state.done.has(i)){if(state.pending===i){state.pending=null;lotStore(state);}continue;}
       lotUi('progress').textContent='Conferindo nota '+(i+1)+' de '+batch.notes.length+' · '+n.number;
       const dup=batch.notes.find(o=>o!==n&&!o.duplicateOf&&o.number===n.number&&o.broker===n.broker&&o.trading_day===n.trading_day);
       if(n.duplicateOf&&d.duplicates==='skip'&&dup?.document_sha256&&n.document_sha256===dup.document_sha256){state.done.add(i);continue;}
       if(n.error||n.duplicateOf||n.tradeDraft){defer(n,n.error||'Confira os dados da nota repetida ou editada.');continue;}
       const src=await noteDocumentSource(n.document,batch.account_id);if(!current())return;
       let reply;
       try {
         reply=await api('/api/workspaces/'+scope+'/investment-notes/preview',{...src,list_notes:true,note_index:n.note_index,...(n.ai_repair?{ai_repair:n.ai_repair}:{}),conference:{...n.review?.choices,method:d.method,deduct:d.deduct,post_irrf:d.post,remember:false}});
       } catch(error) {
         if(!current())return;
         if(state.pending!==i && /^(?:204 - )?A leitura do PDF excedeu o tempo disponível\. Exporte um período menor\.$/.test(error.message)){
           defer(n,'A leitura do PDF excedeu o tempo disponível. Confira esta nota e tente novamente.');continue;
         }
         throw error;
       }
       if(!current())return;
       const f=reply.notes?.[0];if(!f||String(f.number)!==String(n.number)||f.trading_day!==n.trading_day||f.note_index!==n.note_index)throw Error('A identidade da nota mudou na reconferência.');
       n=batch.notes[i]={...f,document:n.document,attachPdf:d.attach,duplicateOf:n.duplicateOf};
       if(f.previous_note?.match==='same_pdf'&&d.duplicates==='skip'){
         if(state.pending===i){state.pending=null;lotStore(state);state.done.add(i);lotHalt(i,'O histórico confirmou a gravação anterior. Confira a liquidação antes de prosseguir.');return;}state.done.add(i);continue;
       }
       if(state.pending===i){lotHalt(i,'A última confirmação não teve resposta comprovada. Consulte o histórico antes de tentar novamente.');return;}
       const why=lotReason(n,d,batch);if(why){defer(n,why);continue;}
       noteSelector.selectedIndex=i;showSelectedNote();
       if(noteConfirm.disabled||!noteDraft||noteDraft.link_tracking||noteDraft.balance_confirmation){defer(n,'A nota precisa de uma escolha específica.');continue;}
       if(lotStop){lotDialog.close();noteStatus.textContent='Lote pausado por você. Use Importar em lote para continuar.';return;}
       const payload={...noteDraft,...src};state.pending=i;lotStore(state);
       let result,negativeWarnings=[];try{result=await api('/api/workspaces/'+scope+'/investment-notes/commit',payload);}
       catch(e){
         if(!current())return;
         if(String(e.code)!=='204'||!e.balanceConfirmation||!Array.isArray(e.balanceWarnings)||!e.balanceWarnings.length||
            !e.balanceWarnings.every(w=>typeof w.account==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(w.day)&&Number.isSafeInteger(w.cents)&&w.cents<0))throw e;
         if(lotStop){state.pending=null;lotStore(state);lotDialog.close();noteStatus.textContent='Lote pausado por você.';return;}
         negativeWarnings=e.balanceWarnings;
         // A autorização só vale para a mesma nota, a mesma prévia e o saldo conferido no servidor.
         try{result=await api('/api/workspaces/'+scope+'/investment-notes/commit',{...payload,balance_confirmation:e.balanceConfirmation});}
         catch(again){if(current()&&String(again.code)==='204'&&again.balanceConfirmation){state.pending=null;lotStore(state);}throw again;}
       }
       if(!current())return;
       if(!result.id)throw Error('Resposta de gravação sem identificador.');
       n.savedId=result.id;n.savedMessage=result.already_saved?'Já confirmada anteriormente.':'Importada no lote.';homeDirty=true;
       if(negativeWarnings.length&&!result.already_saved)n.negativeWarnings=negativeWarnings;
       state.pending=null;lotStore(state);
       if(n.difference_cents)n.savedMessage+=' Divergência registrada. Foi usado o líquido impresso na nota.';
       if(result.settlement_state==='review')n.savedMessage+=' Liquidação pendente de conferência.';
     }
     if(current()){
       sessionStorage.removeItem(state.key);lotDialog.close();
       if(deferred.length){
         const first=deferred[0];noteSelector.selectedIndex=first;showSelectedNote();
         noteStatus.textContent='Lote processado. Confira as pendências do resultado. '+batch.notes[first].lotPendingReason;
         batchReceipt();
       }else finishNoteBatch();
     }
   }catch(e){if(current()&&i<batch.notes.length)lotHalt(i,e.message);}
   finally{lotBusy(false);}
 };
 noteSkip.addEventListener('click',()=>{
   const batch=noteBatch,s=batch?.assisted;if(!s?.key)return;
   const i=noteSelector.selectedIndex;s.ignored.add(i);if(s.pending===i)s.pending=null;lotStore(s);
 },{capture:true});
