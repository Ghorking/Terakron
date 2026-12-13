'use strict';
(() => {
  const byId = id => document.getElementById(id);
  const money = new Intl.NumberFormat('pt-BR', {style:'currency',currency:'BRL'});
  const decimal = new Intl.NumberFormat('pt-BR', {minimumFractionDigits:2});
  const searchableRows = new WeakMap();
  const dialog = byId('import-dialog');
  const form = byId('import-form');
  const importTable = byId('import-preview');
  const importHeader = importTable.querySelector('thead');
  const visibleImportRows = 'tbody tr[data-line]:not([hidden],.column-filtered)';
  const importList=importTable.parentElement;
  const compactFixedList=matchMedia('(max-width:900px) and (min-height:740px)');
  let layoutFrame=0;
  function scheduleListLayout(){
    if(layoutFrame)return;
    layoutFrame=requestAnimationFrame(()=>{
      layoutFrame=0;
      if(!compactFixedList.matches||!importTable.offsetWidth){
        importList.classList.remove('import-scroll-section');
        return;
      }
      const firstRow=importTable.querySelector(visibleImportRows);
      const panelStyle=getComputedStyle(importList);
      const number=value=>parseFloat(value)||0;
      let space=importList.clientHeight-number(panelStyle.paddingTop)-number(panelStyle.paddingBottom);
      for(const child of importList.children){
        if(child===importTable||!child.offsetHeight)continue;
        const style=getComputedStyle(child);
        space-=child.getBoundingClientRect().height+number(style.marginTop)+number(style.marginBottom)+number(panelStyle.rowGap);
      }
      importList.classList.toggle('import-scroll-section',Boolean(firstRow)&&
        space<importHeader.getBoundingClientRect().height+firstRow.getBoundingClientRect().height);
    });
  }
  const listGeometry=new ResizeObserver(scheduleListLayout);
  function observeListGeometry(){
    listGeometry.disconnect();
    for(const element of [importList,importHeader,importTable.querySelector('tbody'),...importList.children]){
      if(element!==importTable)listGeometry.observe(element);
    }
    scheduleListLayout();
  }
  observeListGeometry();
  new MutationObserver(observeListGeometry).observe(importList,{childList:true});
  compactFixedList.addEventListener('change',scheduleListLayout);
  function syncWarningColumns(){
    const warnings=importTable.querySelectorAll('.import-warning-row > td');
    if(!warnings.length||importTable.hidden)return;
    const columns=[...importHeader.rows[0].cells].filter(cell=>getComputedStyle(cell).display!=='none').length;
    for(const cell of warnings)if(cell.colSpan!==columns)cell.colSpan=columns;
  }
  new ResizeObserver(syncWarningColumns).observe(importTable);
  new ResizeObserver(()=>{
    importTable.style.setProperty('--import-header-height',`${importHeader.offsetHeight}px`);
  }).observe(importHeader);
  new MutationObserver(syncWarningColumns).observe(importHeader,{attributes:true,subtree:true,attributeFilter:['class','hidden']});
  const profileSelector=byId('import-profile');
  let explicitProfile=true;
  let invoiceCard=null;
  function updateProfileDestination(preserveSelection=false){
    const option=profileSelector.querySelector('input:checked');
    const target=byId('import-account'), selected=target.value;
    const selectedLabel=target.selectedOptions[0]?.text;
    const card=option.value.startsWith('card-');
    byId('import-profile-hint').textContent=option.dataset.hint;
    target.replaceChildren(new Option('Não definir',''));
    for(const account of catalog.accounts){
      if(!explicitProfile||Boolean(account.card_id)===card){
        target.add(new Option(account.name+(account.card_id?' · Cartão':''),String(account.id)));
      }
    }
    if(preserveSelection&&selected&&![...target.options].some(item=>item.value===selected)){
      target.add(new Option(selectedLabel,selected));
    }
    target.value=Array.from(target.options).some(item=>item.value===selected)?selected:'';
    if(preserveSelection){
      renderInstitutionSelect(target,catalog.accounts.find(account=>String(account.id)===target.value));
      return;
    }
    if(explicitProfile&&!card)byId('import-invoice-month').value='';
    updateInvoiceField();
  }
  const comparisonDialog=byId('import-comparison-dialog');
  const paymentDialog=byId('import-payment-dialog');
  const correctionDialog=byId('import-correction-dialog');
  let paymentReview=null, pendingPaymentReview=null;
  const suggestionBox=byId('import-classification-suggestions');
  let renderedSuggestions='';
  let workspace = null, preview = null, filePayload = null, editingLine = null, previewHint='',autoSource='';
  let importMemberRead=null;
  const catalog={accounts:[],categories:[],contacts:[],cards:[],methods:[]};
  let correctionTouched=new Set();
  let historyByScope=new Map();
  let controlSnapshot=new Map();
  let draftDirty=false,editVersion=0,validationBusy=false,validationQueued=false,validationTimer=null,catalogRefreshNeeded=false;
  let pendingAttempt=null,checkingAttempt=null,discardArmed=false;
  const sendingWorkspaces = new Set();
  const previewingWorkspaces = new Map();
  const corrections = new Map();
  const selectionToReview = new Set();
  let displayedRows = new Map();
  let replaceablePreviewId=null, previewSession=0, previewRequest=0, validationGeneration=0;
  const comparisonChoices={existing_links:new Map(),planning_realizations:new Map(),conference_choices:new Map(),card_part_links:new Map()};
  const bankChoiceLabels={
    existing_links:'Usar realizado · pendente do lote',
    planning_realizations:'Realizar previsão · pendente do lote',
    conference_choices:'Conciliação escolhida · pendente do lote',
  };
  const forecastNewLabel='Criar um novo lançamento ao confirmar o lote.';
  const forecastNewChoices=new Set();
  let comparisonRow=null,comparisonBusy=false,comparisonGeneration=0,quickCreateTarget=null,quickCreateSignature='',quickCreateRequestKey=null;
  let comparisonRequest=null;
  let quickCreateGeneration=0;
  const correctionFields = [
    ['data','Data'],['data_prevista','Data prevista'],['tipo','Tipo'],['estado','Status'],
    ['valor','Valor previsto'],['conta','Conta de origem'],['cartao','Cartão / portador'],['mes_fatura','Mês da fatura (opcional)'],['parcelas','Parcelas'],['parcela_inicial','Parcela inicial'],
    ['modo_valor','Valor informado'],['gerar_previstas','Criar parcelas futuras'],['descricao','Descrição'],['categoria','Categoria'],['subcategoria','Subcategoria'],['pessoa','Contato'],
    ['repeticao_cartao','Repetição'],['frequencia_cartao','Periodicidade'],['intervalo_cartao','Intervalo'],['ocorrencias_cartao','Ocorrências'],
    ['conta_destino','Conta de destino'],['data_conferencia','Data de conferência'],['id_externo','ID externo'],
  ];
  const suggestionLists={conta:'import-accounts-list',conta_destino:'import-accounts-list',categoria:'import-categories-list',subcategoria:'import-subcategories-list',pessoa:'import-contacts-list',cartao:'import-cards-list'};
  let cardLimitScope='';
  function showError(message = '') { const n=byId('import-error'); n.textContent=message; n.hidden=!message; }
  function showMessage(message = '') { byId('import-message').textContent=message; }
  function lineErrors(row){return row.payment?[]:(row.errors||[]).map(error=>webErrorMessage({error,code:row.error_code||(row.error_field?'202':'204')},400));}
  function forecastPending(row){
    return row.possible_forecast&&!forecastNewChoices.has(row.line)&&
      !Object.values(comparisonChoices).some(choices=>choices.has(row.line));
  }
  function isBulkSelectable(row){return !row.rule_ignored&&!row.payment&&!row.errors.length&&!row.requires_reconciliation&&!forecastPending(row)&&(!row.duplicates.length||comparisonChoices.card_part_links.has(row.line)||byId('import-allow-duplicates').checked);}
  function updateCommitButton() {
    if(!preview)return;
    const inlineInvalid=Boolean(importTable.querySelector('input.import-cell-field:invalid'));
    filterPreviewRows();
    const chosen=new Set([...byId('import-preview').querySelectorAll('tbody input[type=checkbox][data-line]:checked')].map(n=>Number(n.dataset.line)));
    const reusesExisting=line=>comparisonChoices.existing_links.has(line)||comparisonChoices.card_part_links.has(line)||
      (comparisonChoices.conference_choices.has(line)&&!comparisonChoices.conference_choices.get(line).reference.startsWith('p:'));
    const selectedDuplicates=preview.rows.filter(row=>chosen.has(row.line)&&row.duplicates.length&&!reusesExisting(row.line));
    const needsDuplicateConsent=selectedDuplicates.length>0;
    const missingConference=preview.rows.some(row=>chosen.has(row.line)&&row.requires_reconciliation&&!comparisonChoices.conference_choices.has(row.line));
    const totals=new Map(),peaks=new Map(),available=new Map(),cardNames=new Map();
    const selectedCardRows=preview.rows.filter(row=>chosen.has(row.line)&&row.card_id&&!row.planned);
    for(const row of selectedCardRows){
      const running=totals.get(row.card_id)||0;
      if(row.kind==='invoice_refund'){
        totals.set(row.card_id,running-row.cents);
        continue;
      }
      const consumed=running+(row.card_committed_cents??row.cents);
      totals.set(row.card_id,consumed);
      peaks.set(row.card_id,Math.max(peaks.get(row.card_id)??-Infinity,consumed));
      available.set(row.card_id,row.card_available_cents||0);
      cardNames.set(row.card_id,row.account||`Cartão ${row.card_id}`);
    }
    const cardOverages=[...peaks].filter(([id,total])=>total>available.get(id));
    const cardLimitWarning=cardOverages.length>0;
    const cardLimitConsent=cardLimitWarning&&!preview.mapped_invoice;
    const scope=cardLimitConsent?JSON.stringify([preview.preview_id,[...chosen].sort((a,b)=>a-b),cardOverages]):'';
    if(scope!==cardLimitScope){
      cardLimitScope=scope;
      byId('import-confirm-card-limit').checked=false;
    }
    byId('import-card-limit-field').hidden=!cardLimitWarning;
    byId('import-confirm-card-limit').hidden=Boolean(preview.mapped_invoice);
    byId('import-card-limit-field').lastChild.textContent=cardLimitWarning?
      ` Confirmo as compras selecionadas acima do limite: ${cardOverages.map(([id,total])=>`${cardNames.get(id)} · ${money.format((total-available.get(id))/100)} excedente`).join('; ')}.`:
      ' Confirmo as compras realizadas selecionadas cujo total excede o limite disponível do cartão.';
    byId('import-commit-button').disabled=inlineInvalid||draftDirty||validationBusy||!!pendingAttempt||!chosen.size||selectionToReview.size>0||needsDuplicateConsent&&!byId('import-allow-duplicates').checked||missingConference||cardLimitConsent&&!byId('import-confirm-card-limit').checked;
    const visibleLines=new Set([...importTable.querySelectorAll(visibleImportRows)].map(tr=>Number(tr.dataset.line)));
    const selectable=preview.rows.filter(row=>visibleLines.has(row.line)&&isBulkSelectable(row));
    const blockedDuplicates=preview.rows.filter(row=>row.duplicates.some(note=>note.startsWith('ID externo já utilizado'))).length;
    const errors=preview.rows.filter(row=>row.errors.length&&!row.payment).length,duplicates=preview.rows.filter(row=>row.duplicates.length).length,comparison=preview.rows.filter(row=>row.requires_reconciliation||forecastPending(row)).length;
    byId('import-select-valid').disabled=!selectable.length;
    byId('import-clear-selection').disabled=!chosen.size&&!selectionToReview.size;
    byId('import-selection-count').textContent=`${chosen.size} selecionada(s) · ${selectable.length} pronta(s) visíveis · ${errors} com erro · ${duplicates} duplicata(s)/possível(is) repetição(ões)${blockedDuplicates?` (${blockedDuplicates} bloqueada(s) por ID externo)`:''} · ${comparison} a conferir`;
    // P_CONCILIACAO_EXTRATO_AUTO_01 (11/12/2026): linhas do extrato iguais a lançamentos já realizados conciliam o existente.
    const reconcilable=preview.rows.filter(row=>row.reconcile_existing&&!row.reconcile_done);
    let reconcileButton=byId('import-reconcile-existing');
    if(!reconcileButton){
      reconcileButton=document.createElement('button');reconcileButton.type='button';reconcileButton.id='import-reconcile-existing';reconcileButton.className='secondary';
      byId('import-selection-count').after(reconcileButton);
      reconcileButton.addEventListener('click',async()=>{
        const rows=preview.rows.filter(row=>row.reconcile_existing&&!row.reconcile_done),owner=workspace;if(!rows.length)return;
        const items=[...new Map(rows.map(row=>[row.reconcile_existing.id,{id:row.reconcile_existing.id,revision:row.reconcile_existing.revision}])).values()];
        reconcileButton.disabled=true;
        try{
          const result=await request(`/api/workspaces/${owner}/ledger-bulk-conference`,{items,reconciled:true,day:'',request_key:crypto.randomUUID()});
          for(const row of rows)row.reconcile_done=true;updateCommitButton();
          showMessage((result.count??items.length)+' lançamento(s) já registrado(s) conciliado(s) pelo extrato. As linhas repetidas continuam fora da importação.');
        }catch(error){showMessage(error.message);}
        finally{reconcileButton.disabled=false;}
      });
    }
    reconcileButton.hidden=!reconcilable.length;
    reconcileButton.textContent='Conciliar '+reconcilable.length+(reconcilable.length===1?' lançamento já registrado':' lançamentos já registrados');
    reconcileButton.title='Marca como conciliados os lançamentos realizados que já existem e correspondem a linhas do extrato.';    updateImportSummarySelection(chosen.size);
    const reasons=[];if(draftDirty||validationBusy)reasons.push('Conferindo alterações da linha.');if(!chosen.size)reasons.push('Selecione ao menos uma linha válida.');if(needsDuplicateConsent&&!byId('import-allow-duplicates').checked)reasons.push('Confira as possíveis duplicatas selecionadas nas linhas '+selectedDuplicates.map(row=>row.line).join(', ')+'.');if(missingConference)reasons.push('Conclua a comparação assistida das linhas selecionadas.');if(cardLimitConsent&&!byId('import-confirm-card-limit').checked)reasons.push('Confira o aceite do limite do cartão.');
    if(selectionToReview.size){
      const lines=[...selectionToReview].join(', ');
      const selectedLine=selectionToReview.size===1
        ?`A linha ${lines} precisa de nova seleção.`
        :`As linhas ${lines} precisam de nova seleção.`;
      reasons.push(selectedLine+' Revise os avisos da linha ou use Limpar todas as seleções para refazer o lote.');
    }
    byId('import-commit-reason').textContent=reasons.join(' ');
    showMessage(previewHint+(missingConference?' Linhas marcadas como Conciliado precisam de uma correspondência escolhida na comparação assistida.':''));
  }
  const searchKey = text => text.toLocaleLowerCase('pt-BR').normalize('NFD').replace(/[\u0300-\u036f]/g,'');

  function matchesRowSearch(row, query) {
    if (!query) return true;
    const related=[];
    for(let next=row.nextElementSibling;next&&!next.hasAttribute('data-line');next=next.nextElementSibling)related.push(next.textContent);
    const description = row.querySelector('td[data-import-field="descricao"] input[type=text]')?.value||'';
    const text = row.textContent+' '+description+' '+related.join(' ');
    let cached = searchableRows.get(row);
    if (!cached || cached.text !== text) {
      cached = {text, normalized:searchKey(text)};
      searchableRows.set(row, cached);
    }
    return cached.normalized.includes(query);
  }

  function filterPreviewRows(){
    if(!preview)return;const mode=byId('import-filter').value,query=searchKey(byId('import-search').value.trim()),rows=[...importTable.querySelectorAll('tbody tr[data-line]')],byLine=new Map(preview.rows.map(item=>[item.line,item]));let shown=0,selectable=0,checked=0;
    let reviewVisibilityChanged=false;
    for(const tr of rows){
      const required=selectionToReview.has(Number(tr.dataset.line));
      if(tr.hasAttribute('data-review-required')===required)continue;
      tr.toggleAttribute('data-review-required',required);
      reviewVisibilityChanged=true;
    }
    if(reviewVisibilityChanged)importTable.querySelector('table').dispatchEvent(new Event('terakron:apply-column-filters'));
    for(const tr of rows){const row=byLine.get(Number(tr.dataset.line)),selected=tr.querySelector('input[type=checkbox]').checked;
      const modeMatch=mode==='all'||mode==='valid'&&isBulkSelectable(row)||mode==='errors'&&row.errors.length>0&&!row.payment||mode==='duplicates'&&row.duplicates.length>0||mode==='planned'&&row.planned||mode==='reconciliation'&&(row.requires_reconciliation||forecastPending(row))||mode==='selected'&&selected||mode==='unselected'&&!selected;
      const visible=tr.hasAttribute('data-review-required')||modeMatch&&matchesRowSearch(tr,query);
      if(tr.hidden===visible)tr.hidden=!visible;
      for(let next=tr.nextElementSibling;next&&!next.hasAttribute('data-line');next=next.nextElementSibling)next.hidden=!visible||tr.classList.contains('column-filtered');
      if(visible&&!tr.classList.contains('column-filtered')){
        shown++;
        if(isBulkSelectable(row)){selectable++;if(selected)checked++;}
      }
    }
    const head=byId('import-select-visible');
    head.disabled=selectable===0;head.checked=selectable>0&&checked===selectable;
    head.indeterminate=checked>0&&checked<selectable;
    byId('import-filter-count').textContent=`Exibindo ${shown} de ${rows.length} linhas`;
  }
  form.addEventListener('submit',event=>{event.preventDefault();byId('import-preview-button').click();});
  function clearComparisonChoices(){for(const values of Object.values(comparisonChoices))values.clear();forecastNewChoices.clear();}
  function discardComparisonChoice(line){for(const values of Object.values(comparisonChoices))values.delete(line);forecastNewChoices.delete(line);}
  async function request(path, data, signal) {
    const options=data===undefined?{cache:'no-store',signal}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data),cache:'no-store',signal};
    let response;
    try {
      response=await fetch(path,options);
    } catch (error) {
      if (!(error instanceof TypeError)) throw error;
      const recovery=pendingAttempt?' Antes de repetir, consulte o resultado do lote.':' Depois, tente novamente.';
      throw new Error('902 - Não foi possível conectar ao TeraKron. Confira sua conexão. Se estiver na homologação, reconecte o túnel SSH.'+recovery,{cause:error});
    }
    const payload=await response.json().catch(()=>null);
    if(!response.ok){
      const reference=response.status===503&&/^[a-f0-9]{16}$/.test(payload?.reference)
        ? ' Referência: '+payload.reference+'.' : '';
      const error=new Error(webErrorMessage(payload||{},response.status)+reference);
      error.status=response.status;
      throw error;
    }
    if(!payload||typeof payload!=='object'||(path.endsWith('/imports/preview')&&
        !(payload.sheet_selection_required===true&&Array.isArray(payload.sheets))&&
        !(payload.history_format_required===true&&Array.isArray(payload.examples))&&
        !(payload.table_selection_required===true&&Array.isArray(payload.tables))&&
        !(payload.date_order_required===true&&typeof payload.example==='string')&&
        !(payload.prepaid_review_required===true&&Array.isArray(payload.conflicts))&&
        !(payload.column_mapping_required===true&&Array.isArray(payload.columns)&&Array.isArray(payload.roles))&&
        (!Array.isArray(payload.rows)||typeof payload.preview_id!=='string'))){
      throw new Error('304 - A importação recebeu uma resposta inválida. Atualize e consulte o resultado antes de reenviar.');
    }
    if(data!==undefined)notifyCatalogTabs(path);
    if(path.startsWith(`/api/workspaces/${workspace}/`)&&Array.isArray(payload.goal_notices)&&payload.goal_notices.length)
      window.dispatchEvent(new CustomEvent('terakron:goal-notices',{detail:{owner:workspace,notices:payload.goal_notices}}));
    return payload;
  }
  function recoveryKey(owner=workspace){return 'terakron.import.pending:'+owner;}
  function readPending(owner){
    const stored=localStorage.getItem(recoveryKey(owner));
    let saved;
    try{saved=JSON.parse(stored||'null');}catch{return null;}
    return saved && /^[A-Za-z0-9_-]{32}$/.test(saved.preview_id) &&
      Number.isInteger(saved.count) && saved.count>0 && saved.count<=10000 ? saved : null;
  }
  function loadPending(){
    pendingAttempt=null;discardArmed=false;
    try{pendingAttempt=readPending(workspace);}catch{}
    renderRecovery('');
  }
  function savePending(owner,id,count,stillCurrent){
    const marker={preview_id:id,count};
    const key=recoveryKey(owner), value=JSON.stringify(marker);
    const reserve=()=>{
      if(workspace!==owner||pendingAttempt||preview?.preview_id!==id||readPending(owner)||!stillCurrent())return false;
      localStorage.setItem(key,value);
      if(localStorage.getItem(key)!==value)return false;
      pendingAttempt=marker;
      return true;
    };
    try{
      return reserve();
    }catch{return false;}
  }
  async function withPendingLock(owner,run,onBusy){
    if(!navigator.locks)return run();
    return navigator.locks.request(recoveryKey(owner),{ifAvailable:true},lock=>lock?run():onBusy());
  }
  function removePending(){
    try{
      if(readPending(workspace)?.preview_id===pendingAttempt?.preview_id)localStorage.removeItem(recoveryKey());
    }catch{}
    loadPending();
  }
  function renderRecovery(message=null){
    byId('import-recovery').hidden=!pendingAttempt;
    if(message!==null||!byId('import-recovery-message').textContent)byId('import-recovery-message').textContent=message||'Há uma tentativa cujo resultado ainda precisa ser conferido. Consulte o resultado antes de iniciar outro lote. Nenhum reenvio automático será feito.';
    byId('import-recovery-check').disabled=Boolean(pendingAttempt&&checkingAttempt===pendingAttempt);
    byId('import-recovery-discard').disabled=sendingWorkspaces.has(workspace);
    byId('import-preview-button').disabled=!!pendingAttempt||previewingWorkspaces.has(workspace);
    if(preview)updateCommitButton();
    else byId('import-commit-button').disabled=true;
    byId('import-recovery-discard').textContent=discardArmed?'Liberar nova importação mesmo assim':'Já conferi o extrato';
  }
  function importSucceeded(result,recovered=false){
    removePending();showError();
    if(workspace&&result.contact_catalog_changed)broadcastCatalogChange(workspace);
    if(workspace&&result.count)markLedgerBalancesChanged(workspace);
    const purchases=(result.records||[]).filter(row=>row.record_type==='card_purchase');
    const invoices=[...new Set(purchases.map(row=>row.first_invoice_due?.slice(0,7)).filter(Boolean))].sort();
    const cardNote=purchases.length?' Compras no cartão: '+purchases.length+'.'
      +(invoices.length?' Fatura inicial: '+invoices.map(month=>month.split('-').reverse().join('/')).join(', ')+'.':''):'';
    const credits=(result.records||[]).filter(row=>row.record_type==='card_invoice_credit');
    const dueDates=[...new Set(credits.map(row=>row.invoice_due))].sort().map(day=>day.split('-').reverse().join('/'));
    const creditNote=credits.length?' Créditos de estorno: '+credits.length+' · vencimento: '+dueDates.join(', ')+'.':'';
    const settledForecasts=(result.records||[]).filter(row=>
      row.action==='realized_plan'||row.action==='realized_reconciled_plan').length;
    const breakdown = Number.isInteger(result.created_count) && Number.isInteger(result.linked_count)
      ? ` Novos: ${result.created_count-settledForecasts}. Vinculados a registros existentes: ${result.linked_count}.`
        +(settledForecasts?` Previsões realizadas: ${settledForecasts}.`:'') : '';
    showMessage(`${recovered?'Importação já concluída':'Importação concluída'}: ${result.count} lançamento(s).`+breakdown+cardNote+creditNote+' Confira o extrato.');
    replaceablePreviewId=null;
    clearPreview();resetSetup();window.dispatchEvent(new CustomEvent('terakron:refresh'));
  }
  async function checkPending(){
    if(!pendingAttempt||checkingAttempt===pendingAttempt)return false;
    const owner=workspace,pending=pendingAttempt;checkingAttempt=pending;renderRecovery('Consultando o lote, sem reenviar lançamentos…');
    try{
      const path=`/api/workspaces/${owner}/imports/result?preview_id=${encodeURIComponent(pending.preview_id)}`;
      let result;
      for(const delay of [0,300,900]){
        if(delay)await new Promise(resolve=>setTimeout(resolve,delay));
        if(workspace!==owner||pendingAttempt!==pending)return false;
        try{result=await request(path);break;}
        catch(error){if(delay===900||![502,503,504].includes(error.status))throw error;}
      }
      if(workspace!==owner||pendingAttempt!==pending)return false;
      if(result?.batch_id===pending.preview_id&&result.count===pending.count){importSucceeded(result,true);return true;}
      renderRecovery(result?'O resultado não corresponde à tentativa. Confira o extrato antes de liberar outro lote.':'Ainda não foi encontrado um resultado confirmado. Isso não autoriza reenviar o arquivo: consulte novamente ou confira o extrato.');
    }catch(error){if(workspace===owner&&pendingAttempt===pending)renderRecovery('Não foi possível conferir o resultado. A tentativa foi preservada. '+error.message);}
    finally{
      if(checkingAttempt===pending){
        checkingAttempt=null;
        if(workspace===owner&&pendingAttempt===pending)renderRecovery();
      }
    }
    return false;
  }
  byId('import-recovery-check').addEventListener('click',checkPending);
  byId('import-recovery-discard').addEventListener('click',()=>{
    if(!pendingAttempt||sendingWorkspaces.has(workspace))return;
    if(!discardArmed){discardArmed=true;renderRecovery('Confirme somente após conferir o extrato e se certificar de que não há importação em andamento. Liberar outro lote pode duplicar dados caso o primeiro tenha sido concluído.');return;}
    const owner=workspace, pending=pendingAttempt;
    const onBusy=()=>{
      if(workspace!==owner||pendingAttempt!==pending)return;
      discardArmed=false;
      renderRecovery('Aguarde a importação em andamento na outra aba antes de liberar um novo lote.');
    };
    void withPendingLock(owner,()=>{
      if(workspace!==owner||pendingAttempt!==pending)return;
      if(readPending(owner)?.preview_id!==pending.preview_id){loadPending();return;}
      removePending();clearPreview();resetSetup();showError();showMessage('Conferência encerrada por sua escolha. Nenhum lançamento foi apagado ou reenviado.');
    },onBusy).catch(onBusy);
  });
  function closeCorrectionPanel(){
    if(draftDirty){byId('import-correction-message').textContent='Aplique e confira ou use a linha original antes de fechar a edição.';return;}
    importMemberRead?.abort();
    importMemberRead=null;
    fillSuggestionList('import-members-list',[]);
    const closedLine=editingLine;
    editingLine=null;
    if(correctionDialog.open)correctionDialog.close();
    correctionDialog.hidden=true;
    updateImportSummaryLine();
    if(!dialog.hidden&&closedLine!==null)byId('import-preview').querySelector(`tr[data-line="${closedLine}"] button`)?.focus();
  }
  function clearPreview() {
    setImportColumnReview(false);
    activeRuleDraft=null;
    ruleCreateDraft=null;
    if(ruleCreate.open)ruleCreate.close();
    if(ruleDialog.open)ruleDialog.close();
    ruleDrafts.clear();
    ruleForm.reset();
    for(const name of ['contact_id','category_id','destination_id','payment_method_id'])ruleForm.elements[name].replaceChildren();
    byId('import-rule-error').textContent='';
    byId('import-rule-save').disabled=false;
    for(const history of historyByScope.values())history.controller?.abort();
    historyByScope=new Map();
    previewingWorkspaces.get(workspace)?.abort();
    previewingWorkspaces.delete(workspace);
    byId('import-preview-button').disabled=!!pendingAttempt;
    editVersion++;clearTimeout(validationTimer);validationQueued=false;
    ++validationGeneration;validationBusy=false;
    byId('import-correction-reset').disabled=false;
    byId('import-correction-apply').disabled=false;
    draftDirty=false;
    if(comparisonDialog.open)closeComparison();
    paymentReview?.controller?.abort();
    if(paymentDialog.open)paymentDialog.close();
    paymentReview=null;pendingPaymentReview=null;
    if(byId('import-quick-create').open)byId('import-quick-create').close();
    byId('import-workbench').hidden=true;byId('import-setup').open=true;closeCorrectionPanel();
    preview=null; filePayload=null; corrections.clear(); selectionToReview.clear(); displayedRows.clear(); clearComparisonChoices(); editingLine=null;
    suggestionBox.replaceChildren();suggestionBox.hidden=true;renderedSuggestions='';
    byId('import-preview').hidden=true; byId('import-preview').querySelector('tbody').replaceChildren();
    byId('import-preview').querySelector('table').dispatchEvent(new Event('terakron:clear-column-filters'));
    byId('import-search').value='';
    byId('import-filter').value='all';
    byId('import-selection-tools').hidden=true;
    byId('import-commit-button').hidden=true; byId('import-preview-button').hidden=false;
    byId('import-duplicates-field').hidden=true; byId('import-allow-duplicates').checked=false;
    cardLimitScope='';byId('import-card-limit-field').hidden=true;byId('import-confirm-card-limit').checked=false;
  }
  let openGeneration=0,setupSuspended=false,setupCard=null;
  function resetSetup(){
    form.reset();
    explicitProfile=true;
    autoSource='';
    updateProfileDestination();
  }
  async function open(cardId=null) {
    if(preview&&filePayload&&!pendingAttempt&&(!cardId||catalog.cards.find(card=>String(card.id)===String(cardId))?.account_id===filePayload.default_account_id)){setupSuspended=false;dialog.hidden=false;document.body.classList.add('import-active');window.scrollTo(0,0);fitImportPage();history.replaceState(null,'','#importacao');if(catalogRefreshNeeded)handleCatalogChange();return;}
    const owner=workspace,generation=++openGeneration;
    const resumeSetup=setupSuspended&&!preview&&!pendingAttempt&&(!cardId||String(cardId)===setupCard);
    setupSuspended=false;
    showError(); showMessage(''); clearPreview();
    if(!resumeSetup){
      setupCard=cardId?String(cardId):null;
      resetSetup();
      try{byId("import-auto-fill").checked=localStorage.getItem("terakron.import.auto-fill:"+owner)==="true";}
      catch{byId("import-auto-fill").checked=false;}
    }
    const aiOwner=workspace;
    byId('import-ai').disabled=true;
    byId('import-use-rules').disabled=true;
    try{
      const [settings,rules]=await Promise.all([
        request(`/api/workspaces/${aiOwner}/imports/ai-settings`,{}),
        request(`/api/workspaces/${aiOwner}/imports/rule-settings`,{})
      ]);
      if(workspace!==aiOwner||generation!==openGeneration)return;
      byId('import-ai').checked=settings.enabled;
      byId('import-ai-status').textContent=settings.enabled?'IA ativada.':'Modo normal · IA desativada.';
      byId('import-use-rules').checked=rules.enabled;
      byId('import-rules-status').textContent=rules.enabled?'Regras ativadas.':'Regras desativadas para suas importações neste espaço.';
    }catch(error){showError(error.message);return;}
    finally{if(workspace===aiOwner&&generation===openGeneration){byId('import-ai').disabled=false;byId('import-use-rules').disabled=false;}}
    loadPending();
    try {
      if(!await refreshImportCatalog(owner,generation))return;
      const card=catalog.cards.find(c=>String(c.id)===String(cardId));
      if(!resumeSetup){
        if(card)form.elements.import_profile.value='card-auto';
        byId('import-invoice-month').value='';
      }
      updateProfileDestination();
      if(card&&!resumeSetup)byId('import-account').value=String(card.account_id);
      updateInvoiceField();
    } catch(error) {
      if(workspace!==owner||openGeneration!==generation)return;
      showError(error.message);
    }
    byId('import-title').textContent='Importar lançamentos';dialog.hidden=false;document.body.classList.add('import-active');window.scrollTo(0,0);fitImportPage();history.replaceState(null,'','#importacao');if(pendingAttempt)await checkPending();
    void refreshCatalogFromAnotherTab();
  }
  function fillSuggestionList(id,values){
    let list=byId(id);if(!list){list=document.createElement('datalist');list.id=id;byId('import-correction-form').append(list);}
    list.replaceChildren();for(const value of [...new Set(values.filter(Boolean))].sort((a,b)=>a.localeCompare(b,'pt-BR'))){const option=document.createElement('option');option.value=value;list.append(option);}
  }
  function canonicalDate(value){
    const text=String(value??'').trim();
    const dated=/^(\d{4}-\d{2}-\d{2}|\d{1,2}\/\d{1,2}\/(?:\d{4}|\d{2}))(?:[ T](?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:[.,]\d{1,9})?)?(?:Z|[+-](?:[01]\d|2[0-3]):?[0-5]\d)?)?$/.exec(text);
    if(!dated)return text;
    const day=dated[1];
    if(!day.includes('/'))return day;
    const [d,m,y]=day.split('/');
    return [y.length===2?'20'+y:y,m.padStart(2,'0'),d.padStart(2,'0')].join('-');
  }
  function displayDate(value){
    const day=canonicalDate(value);
    return /^\d{4}-\d{2}-\d{2}$/.test(day)?day.split('-').reverse().join('/'):String(value??'');
  }
  function reviewMoney(value){
    try{
      const cents=MoneyInput.cents(value ?? '');
      return cents===null?'':MoneyInput.format(cents);
    }catch{
      return String(value??'');
    }
  }
  function canonicalReviewMoney(value){
    const text=String(value??'').trim();
    const normalized=text.includes(',')&&/^[+-]?(?:\d+|[1-9]\d{0,2}(?:\.\d{3})+),\d+$/.test(text)
      ? text.replaceAll('.','').replace(',','.') : text;
    const parts=/^([+-]?)(\d{1,9})(?:\.(\d+))?$/.exec(normalized);
    if(!parts)return text;
    const fraction=(parts[3]||'').padEnd(3,'0');
    const cents=Number(parts[2])*100+Number(fraction.slice(0,2))+(Number(fraction[2])>=5?1:0);
    return (parts[1]==='-'?'-':'')+Math.floor(cents/100)+'.'+String(cents%100).padStart(2,'0');
  }
  function correctionInput(key,raw){
    let input;
    if(key==='tipo'){
      input=document.createElement('select');input.id='correction-kind';input.add(new Option('Escolha o tipo',''));
      for(const [value,title] of [['receita','Receita'],['despesa','Despesa'],['transferencia','Transferência']])input.add(new Option(title,value));
      const kind=String(raw||'').trim().toLocaleLowerCase('pt-BR').normalize('NFD').replace(/[\u0300-\u036f]/g,'');
      input.value=kind==='transf'||kind==='transfer'?'transferencia':kind==='deb'||kind==='debito'?'despesa':kind==='cred'||kind==='credito'?'receita':kind;
    }else if(key==='registro'){
      input=document.createElement('select');input.add(new Option('Usar o arquivo',''));input.add(new Option('Realizado','realizado'));input.add(new Option('Planejado','planejado'));
      input.value=String(raw||'').toLocaleLowerCase('pt-BR');
    }else if(key==='estado'){
      input=document.createElement('select');
      input.add(new Option('Previsto','previsto'));input.add(new Option('Realizado','confirmado'));
      input.value=String(raw||'')==='confirmado'?'confirmado':'previsto';
    }else if(key==='mes_fatura'){
      input=document.createElement('input');input.type='month';input.value=String(raw??'');input.title='Deixe vazio para calcular pela data e pelas regras do cartão.';
    }else if(key==='parcelas'){
      input=document.createElement('input');input.type='number';input.min='1';input.max='1200';input.step='1';input.inputMode='numeric';input.placeholder='1';input.value=String(raw??'');
    }else{
      input=document.createElement('input');
      if(['data','data_prevista','data_conferencia'].includes(key)){input.inputMode='numeric';input.placeholder='DD/MM/AAAA';input.maxLength=10;}
      else if(key==='valor'){input.inputMode='decimal';input.placeholder='Ex.: 125,50';}
      else input.maxLength=key==='descricao'?160:key==='pessoa'?120:key==='id_externo'?120:80;
      if(suggestionLists[key])input.setAttribute('list',suggestionLists[key]);
      input.value=['data','data_prevista','data_conferencia'].includes(key)?displayDate(raw):key==='valor'?reviewMoney(raw):String(raw??'');
    }
    if(key!=='tipo')input.id=`correction-${key}`;
    if(['data','data_prevista','data_conferencia'].includes(key))input.setAttribute('aria-describedby','import-date-help');
    return input;
  }
  function reviewCategoryOptions(kind){
    const categories=catalog.categories.filter(item=>categorySupports(item,kind));
    const roots=new Map(categories.filter(item=>item.parent_id===null).map(item=>[item.id,item.name]));
    return categories.flatMap(item=>{
      if(item.parent_id===null)return [{id:item.id,root:item.name,child:'',label:item.name}];
      const root=roots.get(item.parent_id);
      return root?[{id:item.id,root,child:item.name,label:root+' / '+item.name}]:[];
    });
  }
  function renderCorrectionCategoryLists(kind){
    const categoryKind=kind==='receita'?'income':kind==='despesa'?'expense':null;
    const roots=catalog.categories.filter(item=>item.parent_id===null&&(!categoryKind||categorySupports(item,categoryKind)));
    fillSuggestionList('import-categories-list',roots.map(item=>item.name));
    const selected=roots.find(item=>item.name.trim().toLocaleLowerCase('pt-BR')===byId('correction-categoria').value.trim().toLocaleLowerCase('pt-BR'));
    fillSuggestionList('import-subcategories-list',selected?catalog.categories.filter(item=>item.parent_id===selected.id).map(item=>item.name):[]);
  }
  function updateQuickCreateHelp(target){
    const kind=byId('correction-kind').value;
    const nature=({receita:'receitas',despesa:'despesas',transferencia:'transferências'})[kind]||'uma natureza compatível';
    byId('import-quick-create-help').textContent=target==='categoria'?'Categoria principal de '+nature+'. O cadastro será salvo antes da importação.':
      target==='subcategoria'?'Subcategoria de '+nature+', vinculada à categoria principal selecionada. O cadastro será salvo antes da importação.':

      'Contato será salvo no workspace antes da importação; a linha continuará como rascunho.';
  }
  function showQuickCreate(target,inline=false){
    if(target==='categoria'||target==='subcategoria'){
      showImportCategory(target,inline);
      return;
    }
    quickCreateTarget=target;const panel=byId('import-quick-create');
    quickCreateGeneration++;
    quickCreateSignature='';quickCreateRequestKey=null;
    byId('import-quick-create-save').disabled=false;
    byId('import-quick-create-title').textContent=({categoria:'Nova categoria',subcategoria:'Nova subcategoria',pessoa:'Novo contato'})[target];
    byId('import-quick-create-name').value=byId(({categoria:'correction-categoria',subcategoria:'correction-subcategoria',pessoa:'correction-pessoa'})[target]).value.trim();byId('import-quick-create-message').textContent='';
    updateQuickCreateHelp(target);
    const kind=byId('correction-kind').value;
    panel.hidden=kind==='transferencia';
    if(!panel.hidden){panel.returnFocus=document.activeElement;panel.returnTarget=target;panel.inlineCreate=inline;if(!panel.open)panel.showModal();byId('import-quick-create-name').focus();}
  }
  async function saveQuickCreate(){
    const target=quickCreateTarget,name=byId('import-quick-create-name').value.trim(),kind=byId('correction-kind').value;
    const message=byId('import-quick-create-message'),save=byId('import-quick-create-save'),panel=byId('import-quick-create');
    if(save.disabled)return;
    if(!target||!name){message.textContent='Informe um nome para o cadastro.';return;}
    const isCategory=target==='categoria'||target==='subcategoria',categoryKind=kind==='receita'?'income':kind==='despesa'?'expense':null;
    if(isCategory&&!categoryKind){message.textContent='Transferências não usam categoria ou subcategoria.';return;}
    if(target==='pessoa'&&kind==='transferencia'){message.textContent='Transferências não usam contato.';return;}
    let path='/categories',data={name};
    if(isCategory){
      data.kind=categoryKind;
      if(target==='subcategoria'){
        const parent=catalog.categories.find(item=>item.parent_id===null&&categorySupports(item,categoryKind)&&item.name.trim().toLocaleLowerCase('pt-BR')===byId('correction-categoria').value.trim().toLocaleLowerCase('pt-BR'));
        if(!parent){message.textContent='Para cadastrar esta subcategoria, selecione ou cadastre a categoria principal. Isso é opcional para importar.';return;}
        data.parent_id=parent.id;
      }
    }else if(target==='pessoa'){path='/contacts';data.match_existing=true;}

    else{message.textContent='Tipo de cadastro não reconhecido.';return;}
    const owner=workspace, line=editingLine, original=preview, inline=panel.inlineCreate,generation=quickCreateGeneration;
    const stillEditing=()=>generation===quickCreateGeneration&&workspace===owner&&editingLine===line&&preview===original&&panel.open;
    const signature=JSON.stringify([target,name,kind,data.parent_id??null]);
    if(signature!==quickCreateSignature){quickCreateSignature=signature;quickCreateRequestKey=crypto.randomUUID();}
    data.request_key=quickCreateRequestKey;
    save.disabled=true;
    try{
      const normalized=name.normalize('NFC').toLocaleLowerCase('pt-BR');
      const existing=isCategory ? catalog.categories.find(item=>categorySupports(item,categoryKind)
        &&item.parent_id===(data.parent_id??null)
        &&item.name.trim().normalize('NFC').toLocaleLowerCase('pt-BR')===normalized) : null;
      const saved=existing||await request(`/api/workspaces/${owner}${path}`,data);
      if(!stillEditing())return;
      const resource=isCategory?'categories':'contacts',serial=++catalogRequest;
      const updates=await request(`/api/workspaces/${owner}/${resource}`);
      if(!stillEditing())return;
      updateCatalogResource(resource,updates,serial);
      const contact=isCategory?null:catalog.contacts.find(item=>item.id===saved.id&&!item.archived);
      if(!isCategory&&!contact){
        message.textContent='O contato deixou de estar disponível. Escolha um contato ativo.';
        return;
      }

      const field=({categoria:'correction-categoria',subcategoria:'correction-subcategoria',pessoa:'correction-pessoa'})[target];
      byId(field).value=contact?.name??name;correctionTouched.add(target);draftDirty=true;updateCommitButton();const input=byId(field);input.classList.remove('import-unmatched');input.title='';input.closest('label').querySelectorAll('.import-field-warning').forEach(n=>n.remove());
      if(target==='pessoa')updateClassificationCell(line,'pessoa');
      if(isCategory)renderCorrectionCategoryLists(kind);
      if(target==='pessoa')fillSuggestionList('import-contacts-list',catalog.contacts.filter(item=>!item.archived).map(item=>item.name));

      renderClassificationSuggestions();
      const notice=(existing||saved.matched_existing?'Cadastro existente selecionado.':'Cadastro salvo no workspace.')+
        (inline?' Conferindo a linha.':' A linha permanece em rascunho até ser conferida e o lote confirmado.');
      message.textContent=notice;byId('import-correction-message').textContent=notice;
      panel.close();quickCreateTarget=null;quickCreateSignature='';quickCreateRequestKey=null;
      if(isCategory&&!existing)window.dispatchEvent(new CustomEvent('terakron:category-created',{
        detail:{id:saved.id,name,owner}
      }));
      if(inline)void validateCorrection('pessoa');
    }catch(error){if(stillEditing())message.textContent=error.message;}
    finally{if(generation===quickCreateGeneration)save.disabled=false;}
  }
  function isTransferRow(row){
    if(row.kind==='transfer')return true;
    const kind=String(row.raw?.tipo||'').trim().toLocaleLowerCase('pt-BR').normalize('NFD').replace(/[\u0300-\u036f]/g,'');
    return ['transferencia','transf','transfer'].includes(kind);
  }
  function showImportCategory(target,inline=false){
    const kind=byId('correction-kind').value;
    if(!['receita','despesa'].includes(kind))return;
    const categoryKind=kind==='receita'?'income':'expense';
    const categoryName=byId('correction-categoria').value.trim();
    const rootCategories=catalog.categories.filter(item=>item.parent_id===null&&categorySupports(item,categoryKind));
    const categoryKey=name=>name.trim().normalize('NFC').replace(/\s+/gu,' ').toLocaleLowerCase('pt-BR');
    const sameName=rootCategories.filter(item=>categoryKey(item.name)===categoryKey(categoryName));
    const parent=target==='subcategoria'&&(rootCategories.find(item=>item.name===categoryName)||
      (sameName.length===1?sameName[0]:null));
    const owner=workspace,line=editingLine,file=filePayload,version=editVersion,fields=byId('correction-kind');
    const current=()=>workspace===owner&&editingLine===line&&filePayload===file&&!dialog.hidden&&
      editVersion===version&&byId('correction-kind')===fields;
    const onSaved=async data=>{
      if(!current())return;
      try{
        if(!await refreshImportCatalog(owner)||!current())return;
        const selectedParent=catalog.categories.find(item=>item.id===data.parent_id);
        if(data.kind!==categoryKind){
          byId('import-correction-message').textContent='Categoria salva. O tipo do cadastro é diferente do tipo do lançamento.';
          return;
        }
        setReviewValue('categoria',selectedParent?.name||data.name);
        setReviewValue('subcategoria',selectedParent?data.name:'');
        updateClassificationCell(line,'categoria');
        if(inline)await validateCorrection('categoria');
      }catch(error){
        if(!current())return;
        byId('import-correction-message').textContent='Categoria salva. '+error.message;
        catalogRefreshNeeded=true;
      }
    };
    window.dispatchEvent(new CustomEvent('terakron:new-category',{detail:{
      name:byId('correction-'+target).value.trim(),kind:categoryKind,parentId:parent?.id,
      rootName:target==='subcategoria'?categoryName:'',onSaved,
    }}));
  }
  function setReviewValue(key,value){
    const input=byId(key==='tipo'?'correction-kind':'correction-'+key);
    input.value=value;
    input.dispatchEvent(new Event('change',{bubbles:true}));
  }
  function beginInlineReview(row){
    if(validationBusy||pendingAttempt)return false;
    if(draftDirty){
      byId('import-correction-message').textContent='Confira ou restaure as alterações do painel antes de editar na tabela.';
      return false;
    }
    if(editingLine!==row.line)openCorrection(row,false,false);
    return editingLine===row.line;
  }
  function updateClassificationCell(line,key){
    const row=byId('import-preview').querySelector(`tr[data-line="${line}"]`);
    const button=row?.querySelector(`td[data-import-field="${key}"] .import-cell-edit`);
    if(!button)return;
    button.textContent=key==='categoria'
      ? ['categoria','subcategoria'].map(field=>byId('correction-'+field).value.trim()).filter(Boolean).join(' / ')||'—'
      : byId('correction-pessoa').value.trim()||'—';
    button.title=button.textContent;
    button.classList.toggle('import-empty',button.textContent==='—');
    searchableRows.delete(row);
  }
  function inlineField(row,key,button){
    if(!beginInlineReview(row))return;
    const primary=byId('correction-'+key);
    let input;
    if(key==='categoria'||key==='pessoa'){
      input=document.createElement('select');
      function refreshOptions(){
        const selected=input.selectedOptions[0];
        input.replaceChildren(new Option('—',''));
        if(key==='pessoa'){
          for(const item of catalog.contacts.filter(contact=>!contact.archived))input.add(new Option(item.name,item.name));
          const current=row.raw?._bradesco_statement_contact?(row.contact||primary.value):primary.value;
          if(row.raw?._bradesco_statement_contact&&current&&![...input.options].some(option=>option.value===current)){
            input.add(new Option(current,current));
          }
          input.value=selected?.value??current;
        }else{
          const kind=byId('correction-kind').value==='receita'?'income':'expense';
          for(const item of reviewCategoryOptions(kind)){
            const option=new Option(item.label,String(item.id));
            option.dataset.root=item.root;option.dataset.child=item.child;
            input.add(option);
          }
          const child=byId('correction-subcategoria').value;
          const match=[...input.options].find(option=>option.dataset.root===primary.value&&option.dataset.child===child);
          input.value=selected?.value??match?.value??'';
        }
        if(selected?.value&&!input.value){input.add(selected);input.value=selected.value;}
      }
      input.addEventListener('terakron:refresh-import-options',refreshOptions);
      refreshOptions();
    }else if(key==='mes_fatura'){
      input=document.createElement('input');input.inputMode='numeric';input.maxLength=7;
      input.placeholder='MM/AAAA';input.value=primary.value?primary.value.split('-').reverse().join('/'):'';
    }else{
      input=correctionInput(key,primary.value);
      if(key==='descricao'&&row.description_suggestion)input.value=row.description_suggestion;
      input.removeAttribute('id');
    }
    input.className='import-cell-field';
    input.setAttribute('aria-label',button.getAttribute('aria-label'));
    if(key==='data')input.addEventListener('input',event=>maskDate(input,event));
    if(key==='mes_fatura')input.addEventListener('input',()=>input.setCustomValidity(''));
    const initial=input.value;
    let finished=false;
    function finish(save){
      if(finished)return;
      let invoiceMonth='';
      if(save&&key==='mes_fatura'&&input.value!==initial&&editingLine===row.line){
        const text=input.value.trim().replace(/^([0-9]{2})([0-9]{2}|[0-9]{4})$/,'$1/$2');
        const match=/^(0[1-9]|1[0-2])\/([0-9]{2}|[0-9]{4})$/.exec(text);
        if(text&&!match){
          input.setCustomValidity('Informe a fatura como MM/AA ou MM/AAAA.');
          updateCommitButton();
          input.reportValidity();
          return;
        }
        const year=match?.[2];
        if(year)invoiceMonth=(year.length===2?'20'+year:year)+'-'+match[1];
      }
      finished=true;input.replaceWith(button);
      updateCommitButton();
      if(!save||input.value===initial||editingLine!==row.line)return;
      if(key==='categoria'){
        const option=input.selectedOptions[0];
        setReviewValue(key,option?.dataset.root||'');
        setReviewValue('subcategoria',option?.dataset.child||'');
      }else setReviewValue(key,key==='mes_fatura'?invoiceMonth:input.value);
      if(key==='categoria'||key==='pessoa')updateClassificationCell(row.line,key);
      else if(key==='mes_fatura')button.textContent=primary.value?primary.value.split('-').reverse().join('/'):'—';
      else if(key==='estado')button.textContent=input.selectedOptions[0]?.text||'—';
      else button.textContent=input.value||'—';
      button.classList.toggle('import-empty',button.textContent==='—');
      searchableRows.delete(button.closest('tr'));
      if(draftDirty)void validateCorrection(key);
    }
    input.addEventListener('keydown',event=>{
      if(event.key==='Enter'||event.key==='Escape'){
        event.preventDefault();finish(event.key==='Enter');if(button.isConnected)button.focus();
      }
    });
    input.addEventListener('blur',()=>finish(true));
    if(key==='categoria'||key==='pessoa')input.addEventListener('change',()=>{finish(true);button.focus();});
    button.replaceWith(input);input.focus();
    if(input instanceof HTMLSelectElement&&typeof input.showPicker==='function'&&navigator.userActivation?.isActive)input.showPicker();
  }
  function importCell(tr,row,key,value,label){
    const cell=tr.insertCell();cell.dataset.importField=key;
    if(row.payment||isTransferRow(row)&&['pessoa','categoria'].includes(key)){
      cell.textContent=value;
      cell.classList.toggle('import-empty',value==='—');
      return cell;
    }
    const choice=key==='pessoa'||key==='categoria';
    const button=document.createElement('button');
    button.className=choice?'import-cell-edit import-cell-picker':'import-cell-edit';
    button.type='button';button.textContent=value;button.title=value;
    button.classList.toggle('import-empty',value==='—');
    button.setAttribute('aria-label',`Editar ${label} da linha ${row.line}`);
    button.addEventListener('click',()=>inlineField(row,key,button));
    if(!choice){cell.append(button);return cell;}
    const group=document.createElement('div');group.className='import-cell-catalog';
    const add=document.createElement('button');add.className='icon import-inline-add';add.type='button';add.textContent='+';
    add.title=`Adicionar ${label.toLowerCase()} da linha ${row.line}`;
    add.setAttribute('aria-label',add.title);
    add.addEventListener('click',()=>{if(beginInlineReview(row))showQuickCreate(key,true);});
    group.append(button,add);cell.append(group);return cell;
  }
  function importSuggestion(cell,row,text,key,caption,checked,visibleCaption='Confirmar'){
    if(!text)return;
    const label=document.createElement('label');
    label.className='import-contact-suggestion';
    const check=document.createElement('input');
    check.type='checkbox';check.checked=Boolean(checked);
    check.setAttribute('aria-label',caption+' da linha '+row.line);
    label.append(check,' '+visibleCaption);
    cell.append(label);
    check.addEventListener('change',async()=>{
      if(validationBusy||draftDirty||pendingAttempt){
        check.checked=!check.checked;return;
      }
      const prior=corrections.get(row.line);
      const values={...prior?.values};
      if(check.checked)values[key]=text;else delete values[key];
      corrections.set(row.line,{line:row.line,values,absolute_value:prior?.absolute_value??false});
      const validation=++validationGeneration;
      validationBusy=true;updateCommitButton();
      try{
        const updated=await recheckPreview();
        if(updated&&key==='aceite_regra'&&check.checked){
          const accepted=displayedRows.get(row.line);
          const selection=byId('import-preview').querySelector('tbody input[data-line="'+row.line+'"]');
          if(accepted?.rule_accepted&&!accepted.rule_ignored&&selection&&!selection.disabled&&!selection.checked){
            selection.checked=true;
            if(accepted.duplicates.length)byId('import-allow-duplicates').checked=false;
            selection.dispatchEvent(new Event('change',{bubbles:true}));
          }
        }
        if(updated&&editingLine===row.line)closeCorrectionPanel();
      }catch(error){
        if(validation!==validationGeneration)return;
        if(prior)corrections.set(row.line,prior);else corrections.delete(row.line);
        check.checked=!check.checked;
        byId('import-correction-message').textContent=error.message;
      }finally{
        if(validation===validationGeneration){validationBusy=false;updateCommitButton();}
      }
    });
  }
  function importRuleControl(cell,row){
    if(row.card_adjustment_scope){
      const payment=row.card_adjustment_scope==='payment';
      if(!payment||row.rule_offer&&!row.rule_ignored){
        const button=document.createElement('button');
        button.type='button';button.className='secondary';
        button.textContent=payment?'Criar regra para ignorar':'Revisar crédito';
        button.addEventListener('click',()=>openCardAdjustment(row,button));
        const block=document.createElement('div');block.className='import-rule-suggestion';
        block.append(button);cell.append(block);
      }
    }
    const options=row.rule_suggestion;
    if(!options&&!row.rule_offer&&!row.rule_issue)return;
    const block=document.createElement('div');
    block.className='import-rule-suggestion';
    if(options){
      const original=document.createElement('small');
      original.className='import-rule-original';
      original.textContent='Original: '+options.original;
      cell.append(original);
    }else if(row.rule_offer&&!row.card_adjustment_scope){
      const prompt=document.createElement('small');
      prompt.textContent='Quer criar uma regra para esta descrição?';
      const create=document.createElement('button');
      create.type='button';create.className='secondary';
      create.textContent='Criar regra';create.setAttribute('aria-label','Criar regra para a linha '+row.line);
      create.addEventListener('click',()=>openImportRule(row,create));
      block.append(prompt,create);
    }
    if(row.rule_issue){
      const notice=document.createElement('small');notice.textContent=row.rule_issue;block.append(notice);
      if(row.stale_rule_acceptance&&!options){
        importSuggestion(block,row,'stale','aceite_regra','Confirmar regra',true,'Confirmar nesta linha');
      }
    }
    if(block.childNodes.length)cell.append(block);
  }
  function appendImportRuleRow(fragment,source,row){
    const rule=row.rule_suggestion;if(!rule)return;
    const aligned=document.createElement('tr');
    aligned.className='import-rule-row';aligned.dataset.ruleLine=String(row.line);
    aligned.classList.toggle('import-rule-confirmed',Boolean(row.rule_accepted));
    for(const original of source.cells){
      const cell=aligned.insertCell();cell.hidden=original.hidden;
      if(original.dataset.importField)cell.dataset.importField=original.dataset.importField;
    }
    const field=name=>aligned.querySelector(`[data-import-field="${name}"]`);
    field('data').textContent=row.rule_accepted?'Confirmada':'Sugestão';
    const description=field('descricao'),block=document.createElement('div');
    block.className='import-rule-suggestion import-rule-aligned';
    const heading=document.createElement('small');
    heading.textContent=(rule.action==='ignore'?'Ignorar na importação · ':'Regra · ')+rule.phrase;
    block.append(heading);
    if(!rule.automatic||row.stale_rule_acceptance){
      importSuggestion(block,row,rule.acceptance||String(rule.id),'aceite_regra','Confirmar regra',
        row.rule_accepted||row.stale_rule_acceptance,'Confirmar regra');
    }else if(row.rule_accepted){
      const applied=document.createElement('small');
      applied.className='import-rule-auto-status';
      applied.textContent=row.rule_auto_applied?'Aplicada automaticamente':'Regra aplicada';
      block.append(applied);
    }
    const automaticLabel=document.createElement('label');
    automaticLabel.className='import-contact-suggestion';
    const automatic=document.createElement('input');
    automatic.type='checkbox';
    automatic.checked=rule.automatic===true;
    automatic.setAttribute('aria-label','Não perguntar novamente para a regra '+rule.phrase+' na linha '+row.line);
    automaticLabel.append(automatic,' Não perguntar novamente');
    automatic.addEventListener('change',()=>void changeRuleAutomatic(rule,automatic,row.line));
    block.append(automaticLabel);
    const value=document.createElement('span');value.className='import-rule-value';
    value.textContent=rule.action==='ignore'?(row.rule_ignored?'Linha fora do lote.':'Confirme para deixar esta linha fora do lote.'):rule.description;
    block.append(value);
    if(rule.action!=='ignore'){
      field('pessoa').textContent=rule.contact||'—';field('categoria').textContent=rule.category||'—';
      const route=rule.destination?(rule.origin||row.account||'')+' → '+rule.destination:'';
      field('conta').textContent=route||'Manter';
      const extras=[rule.kind==='transfer'?'Transferência entre contas':'',rule.method?'Forma: '+rule.method:''].filter(Boolean);
      if(extras.length){const meta=document.createElement('small');meta.textContent=extras.join(' · ');block.append(meta);}
      const mobile=document.createElement('small');mobile.className='import-rule-mobile-fields';
      mobile.textContent=[rule.contact?'Contato: '+rule.contact:'',rule.category?'Categoria: '+rule.category:'',route].filter(Boolean).join(' · ');
      block.append(mobile);
    }
    // 1.0089 r29 (P_PREVIA_SUGESTAO_ALINHA_01): ordem fixa no bloco Sugestão: valor sugerido, regra de origem
    // e as escolhas lado a lado, sempre na mesma posição e alinhadas à coluna Descrição.
    {const actions=document.createElement('div');actions.className='import-rule-actions';
     for(const choice of [...block.children].filter(node=>node.tagName==='LABEL'||node.classList.contains('import-rule-auto-status')))actions.append(choice);
     heading.classList.add('import-rule-heading');
     block.prepend(value,heading);block.insertBefore(actions,heading.nextSibling);}
    description.append(block);
    for(const [index,cell] of [...aligned.cells].entries()){
      if(cell.textContent)source.cells[index].dataset.extraSearch=[source.cells[index].dataset.extraSearch,cell.textContent].filter(Boolean).join(' ');
    }
    fragment.append(aligned);
  }
  async function changeRuleAutomatic(rule, control, line){
    if(validationBusy||draftDirty||pendingAttempt){
      control.checked=!control.checked;
      return;
    }
    const owner=workspace,file=filePayload,enabled=control.checked;
    const validation=++validationGeneration;
    validationBusy=true;
    control.disabled=true;
    showError();
    updateCommitButton();
    let saved=false;
    try{
      await request(`/api/workspaces/${owner}/imports/rule-automatic`,
        {rule_id:rule.id,expected_revision:rule.revision,enabled});
      saved=true;
      if(workspace!==owner||filePayload!==file)return;
      const updated=await recheckPreview();
      if(updated){
        const selector=`tr[data-rule-line="${line}"] input[aria-label^="Não perguntar novamente"]`;
        importTable.querySelector(selector)?.focus({preventScroll:true});
      }
    }catch(error){
      if(workspace===owner&&filePayload===file){
        control.checked=saved?enabled:!enabled;
        if(saved)draftDirty=true;
        showError((saved?'Preferência salva. Gere uma nova prévia. ':'')+error.message);
      }
    }finally{
      if(validation===validationGeneration){
        validationBusy=false;
        control.disabled=false;
        updateCommitButton();
      }
    }
  }
  const ruleDialog=byId('import-rule-dialog'),ruleForm=byId('import-rule-form');
  const adjustmentDialog=byId('import-card-adjustment'),adjustmentForm=adjustmentDialog.querySelector('form');
  let adjustmentDraft=null;
  function syncCardAdjustment(){
    const fields=adjustmentForm.elements,draft=adjustmentDraft;
    const saveRule=draft.payment||draft.rule||fields.remember.checked;
    byId('import-card-adjustment-phrase').hidden=!saveRule;
    fields.phrase.required=Boolean(saveRule);
  }
  function openCardAdjustment(row,button,rule=null){
    if(validationBusy||draftDirty||pendingAttempt||adjustmentDialog.open)return;
    const payment=row?.card_adjustment_scope==='payment'||rule?.card_decision==='payment_ignore';
    const fields=adjustmentForm.elements;
    adjustmentForm.reset();
    adjustmentDraft={row,button,rule,payment,file:filePayload,owner:workspace};
    byId('import-card-adjustment-title').textContent=rule?'Editar regra de preenchimento':payment?'Criar regra para ignorar':'Revisar crédito';
    byId('import-card-adjustment-source').textContent=row
      ?[row.rule_offer||row.raw?.descricao,cardCreditText(row)].filter(Boolean).join(' · '):rule.phrase;
    byId('import-card-adjustment-choice').hidden=payment;
    byId('import-card-adjustment-payment').hidden=!payment;
    byId('import-card-adjustment-remember').hidden=Boolean(payment||rule||!row?.rule_offer);
    byId('import-card-adjustment-deactivate').hidden=!rule;
    byId('import-card-adjustment-error').textContent='';
    fields.decision.required=!payment;
    fields.decision.value=rule?.card_decision||row?.card_decision||'';
    fields.phrase.value=(rule?.phrase||row?.rule_offer||'').slice(0,120);
    adjustmentForm.querySelector('[type=submit]').textContent=payment||rule?'Salvar regra':'Aplicar na prévia';
    syncCardAdjustment();
    byId('import-review-columns-credit').hidden = !row || payment || !preview?.column_mapping_info;
    adjustmentDialog.showModal();
  }
  adjustmentForm.elements.remember.addEventListener('change',syncCardAdjustment);
  byId('import-card-adjustment-cancel').addEventListener('click',()=>adjustmentDialog.close());
  adjustmentDialog.addEventListener('close',()=>{
    const button=adjustmentDraft?.button;
    adjustmentDraft=null;
    if(button?.isConnected)button.focus();
  });
  function cardCreditText(row){
    return Number.isInteger(row.card_credit_cents)?'+R$ '+decimal.format(Math.abs(row.card_credit_cents)/100):'';
  }
  adjustmentForm.addEventListener('submit',async event=>{
    event.preventDefault();
    const draft=adjustmentDraft;
    if(!draft||validationBusy||pendingAttempt)return;
    const fields=adjustmentForm.elements,submit=adjustmentForm.querySelector('[type=submit]');
    const decision=draft.payment?'payment_ignore':fields.decision.value;
    const definition={phrase:fields.phrase.value,description:draft.payment?'Ignorar pagamento da fatura':fields.decision.selectedOptions[0].text,
      action:decision==='ignore'||draft.payment?'ignore':'fill',card_decision:decision};
    const prior=draft.row&&corrections.get(draft.row.line);
    const current=()=>adjustmentDraft===draft&&workspace===draft.owner&&filePayload===draft.file;
    const validation=++validationGeneration;
    submit.disabled=validationBusy=true;
    updateCommitButton();
    byId('import-card-adjustment-error').textContent='';
    try{
      if(draft.rule){
        await request(`/api/workspaces/${draft.owner}/imports/rule-edit`,
          {rule_id:draft.rule.id,expected_revision:draft.rule.revision,rule:definition});
        if(current()){adjustmentDialog.close();await loadRules();}
      }else{
        const line=draft.row.line,values={...prior?.values,card_decision:decision};
        delete values.aceite_regra;
        corrections.set(line,{line,values,absolute_value:prior?.absolute_value??false});
        const updated=await recheckPreview(editVersion,null,draft.payment||fields.remember.checked?{line,rule:definition}:null);
        if(updated&&current())adjustmentDialog.close();
      }
    }catch(error){
      if(current()){
        if(draft.row){if(prior)corrections.set(draft.row.line,prior);else corrections.delete(draft.row.line);}
        byId('import-card-adjustment-error').textContent=error.message;
      }
    }finally{
      submit.disabled=false;
      if(validation===validationGeneration){validationBusy=false;updateCommitButton();}
    }
  });
  byId('import-card-adjustment-deactivate').addEventListener('click',async event=>{
    const draft=adjustmentDraft,button=event.currentTarget;
    if(!draft?.rule||button.disabled||validationBusy)return;
    button.disabled=true;
    try{
      await request(`/api/workspaces/${draft.owner}/imports/rule-deactivate`,
        {rule_id:draft.rule.id,expected_revision:draft.rule.revision});
      if(adjustmentDraft===draft&&workspace===draft.owner){adjustmentDialog.close();await loadRules();}
    }catch(error){if(adjustmentDraft===draft)byId('import-card-adjustment-error').textContent=error.message;}
    finally{button.disabled=false;}
  });
  let activeRuleDraft=null;
  const ruleDrafts=new Map();
  function syncRuleAction(){
    const ignore=ruleForm.elements.action.value==='ignore';
    const transfer=ruleKind()==='transfer';
    for(const name of ['description','contact_id','category_id']){
      const hidden=ignore||transfer&&name!=='description';
      ruleForm.elements[name].required=name==='description'&&!hidden;
      (ruleForm.elements[name].closest('.rule-field-row')||ruleForm.elements[name].closest('label')).hidden=hidden;
    }
    ruleForm.elements.kind.closest('label').hidden=ignore;
    ruleForm.elements.destination_id.closest('label').hidden=ignore||!transfer;
    ruleForm.elements.destination_id.required=!ignore&&transfer;
    const counterpart=ruleForm.elements.destination_id;
    const label=activeRuleDraft?.mode==='edit'?'Outra conta da transferência':
      activeRuleDraft?.row.kind==='income'?'Conta de origem':'Conta de destino';
    counterpart.closest('label').firstChild.textContent=label+' ';
    counterpart.setAttribute('aria-label',label);
    const note=byId('import-rule-transfer-context'),bank=activeRuleDraft?.row.account;
    note.hidden=ignore||!transfer||!bank||activeRuleDraft?.mode==='edit';
    if(!note.hidden)note.textContent=activeRuleDraft.row.kind==='income'
      ? 'Entrada no extrato de '+bank+'. Essa conta recebe o valor. Escolha de qual conta o dinheiro veio.'
      : 'Saída no extrato de '+bank+'. Essa conta envia o valor. Escolha para qual conta o dinheiro foi.';

    if(counterpart.options.length)counterpart.options[0].text='Escolha a '+label.toLowerCase();
    ruleForm.elements.payment_method_id.closest('.rule-field-row').hidden=ignore;
  }
  function ruleKind(){return ruleForm.elements.kind.value||activeRuleDraft?.row.kind||'expense';}
  function ruleOptions(){
    const fields=ruleForm.elements,kind=ruleKind();
    const category=fields.category_id.value,method=fields.payment_method_id.value;
    fields.category_id.replaceChildren(new Option('Manter a do lançamento',''),...reviewCategoryOptions(kind).map(item=>new Option(item.label,item.id)));
    fields.category_id.value=category;
    fields.payment_method_id.replaceChildren(new Option('Manter a do arquivo',''),...catalog.methods
      .filter(item=>!item.archived&&item.kinds.includes(kind)).map(item=>new Option(item.name,item.id)));
    fields.payment_method_id.value=method;
    syncRuleAction();
  }
  ruleForm.elements.kind.addEventListener('change',ruleOptions);
  ruleForm.elements.action.addEventListener('change',syncRuleAction);
  ruleForm.elements.description.addEventListener('input',()=>{if(activeRuleDraft)activeRuleDraft.descriptionEdited=true;});
  ruleForm.elements.destination_id.addEventListener('change',()=>{
    const draft=activeRuleDraft,fields=ruleForm.elements,bank=draft?.row.account;
    if(!bank||draft.mode==='edit'||draft.descriptionEdited||!fields.destination_id.value||ruleKind()!=='transfer')return;
    const other=fields.destination_id.selectedOptions[0].text;
    fields.description.value='Transferência '+(draft.row.kind==='income'?other+' → '+bank:bank+' → '+other);
  });

  function openImportRule(row,button){
    if(validationBusy||draftDirty||pendingAttempt)return;
    const fields=ruleForm.elements;
    ruleForm.reset();
    byId('import-rule-title').textContent='Criar regra de preenchimento';
    byId('import-rule-deactivate').hidden=true;
    const original=String(row.rule_offer);
    activeRuleDraft={row,button,file:filePayload};
    fields.phrase.value=(row.contact_suggestion||original).slice(0,120);
    fields.description.value=(row.description_suggestion||row.description||original).slice(0,160);
    fields.contact_id.replaceChildren(new Option('Manter o do lançamento',''),...catalog.contacts
      .filter(contact=>!contact.archived).map(contact=>new Option(contact.name,contact.id)));
    fields.category_id.replaceChildren(new Option('Manter a do lançamento',''),
      ...reviewCategoryOptions(row.kind).map(option=>new Option(option.label,option.id)));
    const matches=catalog.contacts.filter(contact=>contact.name===row.contact_suggestion&&!contact.archived);
    if(matches.length===1)fields.contact_id.value=String(matches[0].id);
    if(row.category_suggestion)fields.category_id.value=String(row.category_suggestion.id);
    fields.destination_id.replaceChildren(new Option('Escolha a conta de destino',''),...catalog.accounts
      .filter(item=>item.active&&!item.card_id&&(!row.line||item.name!==row.account&&
        (row.account||item.id!==filePayload?.default_account_id))).map(item=>new Option(item.name,item.id)));
    for(const [name,value] of Object.entries(ruleDrafts.get(row.line)||{}))fields[name].value=value;
    if(ruleDrafts.has(row.line))activeRuleDraft.descriptionEdited=true;
    ruleOptions();
    byId('import-rule-error').textContent='';
    ruleDialog.showModal();
  }
  ruleDialog.addEventListener('close',()=>{
    const draft=activeRuleDraft;
    if(draft&&draft.mode!=='edit'&&draft.mode!=='new'&&draft.file===filePayload){
      ruleDrafts.set(draft.row.line,Object.fromEntries(new FormData(ruleForm)));
      if(draft.button.isConnected)draft.button.focus();
    }
    activeRuleDraft=null;
  });
  byId('import-rule-cancel').addEventListener('click',()=>ruleDialog.close());
  ruleForm.addEventListener('submit',async event=>{
    event.preventDefault();
    const draft=activeRuleDraft;
    if(!draft||validationBusy||pendingAttempt)return;
    const fields=ruleForm.elements, save=byId('import-rule-save'), owner=workspace;
    const definition={phrase:fields.phrase.value,description:fields.description.value,action:fields.action.value,
      kind:fields.kind.value||null,destination_id:Number(fields.destination_id.value)||null,
      payment_method_id:Number(fields.payment_method_id.value)||null,
      contact_id:Number(fields.contact_id.value)||null,category_id:Number(fields.category_id.value)||null};
    const validation=++validationGeneration;
    validationBusy=save.disabled=true;updateCommitButton();
    try{
      if(draft.mode==='new'){
        await request(`/api/workspaces/${owner}/imports/rule-create`,{rule:definition});
        if(activeRuleDraft===draft&&workspace===owner){activeRuleDraft=null;ruleDialog.close();await loadRules();}
        return;
      }
      if(draft.mode==='edit'){
        await request(`/api/workspaces/${owner}/imports/rule-edit`,{rule_id:draft.rule.id,expected_revision:draft.rule.revision,rule:definition});
        if(activeRuleDraft===draft&&workspace===owner){activeRuleDraft=null;ruleDialog.close();await loadRules();}
        return;
      }
      const updated=await recheckPreview(editVersion,null,{line:draft.row.line,rule:definition});
      if(updated&&workspace===owner&&filePayload===draft.file){
        ruleDrafts.delete(draft.row.line);
        if(activeRuleDraft===draft){activeRuleDraft=null;ruleDialog.close();}
        document.querySelector(`tr[data-rule-line="${draft.row.line}"] .import-rule-suggestion input`)?.focus();
      }
    }catch(error){
      if(activeRuleDraft===draft)byId('import-rule-error').textContent=error.message;
    }finally{
      if(validation===validationGeneration){save.disabled=validationBusy=false;updateCommitButton();}
    }
  });
  const rulesDialog=byId('import-rules-dialog');
  let rulesGeneration=0;
  async function loadRules(){
    const owner=workspace,generation=++rulesGeneration;
    byId('import-rules-message').textContent='Carregando regras…';
    const result=await request(`/api/workspaces/${owner}/imports/rules`,{});
    if(workspace!==owner||generation!==rulesGeneration||!rulesDialog.open)return;
    rulesCache=result.rules;rulesToolbar();renderRules();
  }
  // 11/12/2026: ordenar pela descrição, filtrar ao digitar e criar regra direto no pop-up.
  let rulesCache=[],rulesOrder='asc';
  function rulesToolbar(){
    if(byId('import-rules-tools'))return;
    const bar=document.createElement('div');bar.id='import-rules-tools';bar.className='import-rules-tools';
    const sort=document.createElement('button');sort.type='button';sort.id='import-rules-sort';sort.className='import-rules-sort';
    const filter=document.createElement('input');filter.type='search';filter.id='import-rules-filter';filter.placeholder='Filtrar regras';filter.setAttribute('aria-label','Filtrar regras');filter.autocomplete='off';
    const add=document.createElement('button');add.type='button';add.id='import-rules-new';add.className='primary';add.textContent='+ Nova regra';
    const label=()=>{sort.textContent='Descrição '+(rulesOrder==='asc'?'▲':'▼');sort.setAttribute('aria-label','Ordenar pela descrição, '+(rulesOrder==='asc'?'crescente':'decrescente'));};label();
    sort.addEventListener('click',()=>{rulesOrder=rulesOrder==='asc'?'desc':'asc';label();renderRules();});
    filter.addEventListener('input',renderRules);
    add.addEventListener('click',()=>{
      openImportRule({rule_offer:'',description:'',kind:'expense',line:null},add);
      if(!activeRuleDraft)return;
      activeRuleDraft.mode='new';byId('import-rule-title').textContent='Nova regra de preenchimento';
    });
    bar.append(sort,filter,add);byId('import-rules-list').before(bar);
  }
  function renderRules(){
    const list=byId('import-rules-list');list.replaceChildren();
    const fold=s=>String(s||'').normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase();
    const query=fold(byId('import-rules-filter')?.value.trim());
    const label=rule=>rule.phrase+' · '+(rule.action==='ignore'?'Ignorar na importação':rule.description);
    const rules=rulesCache.filter(rule=>!query||fold(label(rule)).includes(query))
      .sort((a,b)=>label(a).localeCompare(label(b),'pt-BR',{sensitivity:'base'})*(rulesOrder==='asc'?1:-1));
    for(const rule of rules){
      const item=document.createElement('li'),text=document.createElement('span'),edit=document.createElement('button');
      text.textContent=rule.phrase+' · '+(rule.action==='ignore'?'Ignorar na importação':rule.description)+(rule.active?'':' · Desativada');
      edit.type='button';edit.textContent='Editar';edit.disabled=!rule.active;
      edit.setAttribute('aria-label','Editar regra '+rule.phrase);
      edit.addEventListener('click',()=>{
        if(rule.card_decision){openCardAdjustment(null,edit,rule);return;}
        const category=catalog.categories.find(item=>item.id===rule.category_id);
        openImportRule({rule_offer:rule.phrase,description:rule.description,kind:rule.kind||category?.kind||'expense'},edit);
        if(!activeRuleDraft)return;
        activeRuleDraft.mode='edit';activeRuleDraft.rule=rule;
        byId('import-rule-title').textContent='Editar regra de preenchimento';
        byId('import-rule-deactivate').hidden=false;
        const fields=ruleForm.elements;
        for(const name of ['phrase','description','action','kind','destination_id','contact_id','category_id','payment_method_id'])fields[name].value=String(rule[name]??'');
        ruleOptions();
      });
      item.append(text,edit);list.append(item);
    }
    byId('import-rules-message').textContent=!rulesCache.length?'Nenhuma regra cadastrada. Use + Nova regra ou crie a partir da linha original na importação.':rules.length?'':'Nenhuma regra encontrada com esse filtro.';
  }
  byId('import-rules-close').addEventListener('click',()=>rulesDialog.close());
  rulesDialog.addEventListener('close',()=>{rulesGeneration++;});
  byId('import-rule-deactivate').addEventListener('click',async()=>{
    const draft=activeRuleDraft;if(draft?.mode!=='edit'||validationBusy)return;
    const owner=workspace,button=byId('import-rule-deactivate');button.disabled=true;
    try{
      await request(`/api/workspaces/${owner}/imports/rule-deactivate`,{rule_id:draft.rule.id,expected_revision:draft.rule.revision});
      if(activeRuleDraft===draft&&workspace===owner){activeRuleDraft=null;ruleDialog.close();await loadRules();}
    }catch(error){if(activeRuleDraft===draft)byId('import-rule-error').textContent=error.message;}
    finally{button.disabled=false;}
  });
  window.TeraKronImportRules={open:async()=>{
    if(!workspace)return;
    const owner=workspace;
    if(!rulesDialog.open)rulesDialog.showModal();
    try{if(await refreshImportCatalog(owner)&&workspace===owner)await loadRules();}
    catch(error){if(workspace===owner&&rulesDialog.open)byId('import-rules-message').textContent=error.message;}
  }};
  const ruleCreate=byId('import-rule-create-dialog'),ruleCreateForm=byId('import-rule-create-form');
  let ruleCreateDraft=null;
  ruleForm.querySelectorAll('[data-rule-create]').forEach(button=>button.addEventListener('click',()=>{
    if(!activeRuleDraft||validationBusy)return;
    let resource=button.dataset.ruleCreate;
    const kind=ruleKind();
    ruleCreateForm.reset();
    const field=fieldForRuleResource(resource);
    const typed=ruleForm.elements[field].contactPicker?.draftName()||'';
    let typedParent=null;
    const path=typed.split(/\s*\/\s*/u);
    if(resource==='categories'&&path.length===2){
      const key=value=>value.trim().normalize('NFC').toLocaleLowerCase('pt-BR');
      const roots=catalog.categories.filter(item=>!item.unavailable&&item.parent_id===null&&categorySupports(item,kind)&&key(item.name)===key(path[0]));
      if(roots.length===1&&path[1]){resource='subcategory';typedParent=roots[0].id;}
    }
    ruleCreateForm.elements.name.value=typedParent?path[1]:typed;

    const parent=ruleCreateForm.elements.parent_id;
    parent.replaceChildren(new Option('Manter a do lançamento',''),...catalog.categories.filter(item=>!item.unavailable&&item.parent_id===null&&categorySupports(item,kind)).map(item=>new Option(item.name,item.id)));
    const selected=catalog.categories.find(item=>String(item.id)===ruleForm.elements.category_id.value);
    if(selected)parent.value=String(selected.parent_id||selected.id);
    if(typedParent)parent.value=String(typedParent);
    parent.closest('label').hidden=resource!=='subcategory';parent.required=resource==='subcategory';
    byId('import-rule-create-title').textContent=({contacts:'Novo contato',categories:'Nova categoria',subcategory:'Nova subcategoria','payment-methods':'Nova forma de pagamento ou recebimento'})[resource];
    byId('import-rule-create-error').textContent='';
    ruleCreateDraft={resource,kind,owner:workspace,draft:activeRuleDraft,button,key:crypto.randomUUID()};
    ruleCreate.showModal();ruleCreateForm.elements.name.focus();
  }));
  byId('import-rule-create-cancel').addEventListener('click',()=>ruleCreate.close());
  ruleCreate.addEventListener('close',()=>{ruleCreateDraft?.button?.focus();ruleCreateDraft=null;});
  ruleCreateForm.addEventListener('submit',async event=>{
    event.preventDefault();const creation=ruleCreateDraft;
    if(!creation)return;
    const save=ruleCreateForm.querySelector('[type=submit]');if(save.disabled)return;
    const {resource,kind,owner,draft}=creation;
    const current=()=>ruleCreate.open&&creation===ruleCreateDraft&&owner===workspace&&draft===activeRuleDraft;
    const name=ruleCreateForm.elements.name.value.trim();
    const signature=JSON.stringify([name,kind,ruleCreateForm.elements.parent_id.value]);
    if(creation.signature!==signature){creation.signature=signature;creation.key=crypto.randomUUID();}
    const data={name,request_key:creation.key};
    if(resource==='contacts')data.match_existing=true;
    else if(resource==='payment-methods')data.kinds=[kind];
    else {data.kind=kind;if(resource==='subcategory')data.parent_id=Number(ruleCreateForm.elements.parent_id.value);}
    const route=resource==='subcategory'?'categories':resource;
    save.disabled=true;
    try{
      const saved=await request(`/api/workspaces/${owner}/${route}`,data);
      if(!current())return;
      const items=await request(`/api/workspaces/${owner}/${route}`);
      if(!current())return;
      updateCatalogResource(route==='payment-methods'?'methods':route,items,++catalogRequest);
      const fields=ruleForm.elements;
      if(resource==='contacts'){
        fields.contact_id.replaceChildren(new Option('Manter o do lançamento',''),...catalog.contacts.filter(item=>!item.archived).map(item=>new Option(item.name,item.id)));
        fields.contact_id.value=String(saved.id);
      }else{
        ruleOptions();fields[resource==='payment-methods'?'payment_method_id':'category_id'].value=String(saved.id);
      }
      fields[fieldForRuleResource(resource)].contactPicker?.sync();
      ruleCreate.close();
    }catch(error){if(current())byId('import-rule-create-error').textContent=error.message;}
    finally{save.disabled=false;}
  });
  function fieldForRuleResource(resource){
    return resource==='contacts'?'contact_id':resource==='payment-methods'?'payment_method_id':'category_id';
  }
  for(const [field,resource,mode] of [['contact_id','contacts',false],['category_id','categories',true],['payment_method_id','payment-methods','payment']]){
    const button=ruleForm.querySelector('[data-rule-create="'+resource+'"]');
    button.id='import-rule-add-'+field;
    attachContactPicker(ruleForm,button.id,mode,true);
  }
  function importDescriptionCell(tr,row){
    const value=row.description_suggestion||row.description||String(row.raw?.descricao||'');
    if(row.payment)return importCell(tr,row,'descricao',value||'—','Descrição');
    const cell=tr.insertCell();
    cell.dataset.importField='descricao';
    cell.dataset.extraSearch=value;
    const input=document.createElement('input');
    input.type='text';input.maxLength=160;input.value=value;
    input.className='import-cell-field';
    input.setAttribute('aria-label','Editar Descrição da linha '+row.line);
    cell.append(input);
    input.addEventListener('focus',()=>{
      input.readOnly=Boolean(validationBusy||draftDirty||pendingAttempt);
    });
    input.addEventListener('blur',()=>{
      if(input.value===value||!beginInlineReview(row))return;
      setReviewValue('descricao',input.value);
      if(draftDirty)void validateCorrection('descricao');
    });
    input.addEventListener('keydown',event=>{
      if(event.key==='Escape'||event.key==='Enter'){
        event.preventDefault();
        if(event.key==='Escape')input.value=value;
        input.blur();
      }
    });
    return cell;
  }
  function isCardRow(row){
    return Boolean(row.card_id||row.payment||row.raw?._entry_destination==='card');
  }
  function summaryDay(value){
    const day=canonicalDate(value);
    if(!/^\d{4}-\d{2}-\d{2}$/.test(day))return '';
    const parsed=new Date(day+'T00:00:00Z');
    return Number.isNaN(parsed.getTime())||parsed.toISOString().slice(0,10)!==day?'':day;
  }
  function renderImportSummary(rows,type){
    const relevant=rows.filter(row=>type==='Conta ou cartão'||(type==='Cartão')===isCardRow(row));
    const group=relevant.length?relevant:rows;
    const card=type==='Cartão',account=type==='Conta';
    const settingsAccount=catalog.accounts.find(item=>item.id===filePayload?.default_account_id&&
      (type==='Conta ou cartão'||Boolean(item.card_id)===card));
    const names=[...new Set(group.map(row=>row.incoming_transfer?row.destination:row.account||row.raw?.conta).filter(Boolean))];
    const dates=group.map(row=>summaryDay(row.day||row.raw?.data)).filter(Boolean).sort();
    const dueDates=[...new Set(group.map(row=>summaryDay(row.invoice_due)).filter(Boolean))];
    const months=[...new Set([...dueDates.map(day=>day.slice(0,7)),byId('import-invoice-month').value].filter(Boolean))];
    const formatMonth=month=>{
      const text=new Intl.DateTimeFormat('pt-BR',{month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(month+'-01T12:00:00Z'));
      return text[0].toLocaleUpperCase('pt-BR')+text.slice(1).replace(' de ',' ');
    };
    const summaryName=names.length>1?`${names.length} destinos no arquivo`:names[0]||settingsAccount?.name||'Não definido';
    const summaryAccount=names.length>1?null:catalog.accounts.find(item=>item.name===summaryName);
    const details=[
      [type,summaryName,false,summaryAccount],
      ['Arquivo',byId('import-file').files[0]?.name||filePayload?.filename||'—'],
    ];
    if(card){
      details.push(['Fatura',months.length>1?'Várias competências':months.length===1?formatMonth(months[0]):'Calculada por lançamento'],
        ['Vencimento',dueDates.length>1?'Várias datas':displayDate(dueDates[0]||'—')]);
    }else if(dates.length)details.push(['Período',dates[0]===dates.at(-1)?displayDate(dates[0]):`${displayDate(dates[0])} a ${displayDate(dates.at(-1))}`]);
    const transactions=group.filter(row=>!row.payment&&!row.rule_ignored&&!row.errors.length);
    if(transactions.length){
      const total=transactions.reduce((sum,row)=>sum+(['income','invoice_refund'].includes(row.kind)||row.incoming_transfer?1:-1)*Math.abs(row.cents),0);
      details.push(['Total das linhas válidas',money.format(total/100),total<0]);
    }
    details.push(['Selecionadas','']);
    const title=card?'Cartão e fatura':account?'Conta e extrato':'Contas e cartões';
    byId('import-summary-title').textContent=title;
    byId('import-summary-toggle').textContent=title;
    byId('import-summary-data').replaceChildren(...details.flatMap(([label,value,negative,institution])=>{
      const term=document.createElement('dt'),detail=document.createElement('dd');
      term.textContent=label;
      if(institution)detail.append(accountBankIdentity(institution,value));else detail.textContent=value;
      if(label==='Selecionadas')detail.id='import-summary-selection';
      detail.classList.toggle('negative',Boolean(negative));
      return [term,detail];
    }));
  }
  function updateImportSummarySelection(selected){
    const selection=byId('import-summary-selection');
    if(selection){
      const text=`${selected} de ${displayedRows.size}`;
      if(selection.textContent!==text)selection.textContent=text;
    }
    updateImportSummaryLine();
  }
  function updateImportSummaryLine(){
    const row=displayedRows.get(editingLine),note=byId('import-summary-line');
    note.hidden=!row;
    const text=row?`Linha ${row.line} · ${row.account||row.raw?.conta||'Destino a definir'}${row.invoice_due?' · '+displayDate(row.invoice_due):''}`:'';
    if(note.textContent!==text)note.textContent=text;
  }
  function displayPreview(data) {
    const cardNames=new Set(catalog.accounts.filter(account=>account.card_id).map(account=>account.name));
    importTable.querySelector('table').classList.toggle('import-bank-only',
      !data.rows.some(row=>isCardRow(row)||row.raw?.cartao||cardNames.has(row.raw?.conta)) &&
      !invoiceCard && !filePayload?.import_profile?.startsWith('card-'));
    setImportColumnReview(Boolean(data.column_mapping_info));
    preview=data;requestAnimationFrame(fitImportPage);byId('import-workbench').hidden=false;byId('import-setup').open=false;updateInvoiceField(); const body=byId('import-preview').querySelector('tbody'); body.replaceChildren();
    displayedRows = new Map(data.rows.map(row=>[row.line,row]));
    const profile=filePayload?.import_profile;
    const cardTarget=invoiceCard||catalog.accounts.some(account=>account.id===filePayload?.default_account_id&&account.card_id);
    const destinationLabel=profile?.startsWith('account-')?'Conta':
      profile?.startsWith('card-')||cardTarget||data.rows.length&&data.rows.every(isCardRow)?'Cartão':
      data.rows.length&&!data.rows.some(isCardRow)?'Conta':'Conta ou cartão';
    const heading=byId('import-destination-heading');
    heading.textContent=destinationLabel;
    renderImportSummary(data.rows,destinationLabel);
    for(const control of heading.parentElement.querySelectorAll('.column-filter-button,.column-query')){
      const title=`Filtrar por ${destinationLabel} nas linhas carregadas`;
      control.setAttribute('aria-label',title);
      if(control.matches('button'))control.title=title;
    }
    const fragment = document.createDocumentFragment();
    const destinationAccounts = new Map(catalog.accounts.map(account=>[account.name,account]));
    for(const row of data.rows) {
      const tr=document.createElement('tr'), checkCell=document.createElement('td'), check=document.createElement('input');
      check.type='checkbox'; check.dataset.line=String(row.line); check.disabled=Boolean(row.rule_ignored||row.payment||row.errors.length||row.requires_reconciliation||forecastPending(row));
      check.checked=!check.disabled&&!row.duplicates.length; checkCell.append(check); tr.append(checkCell);
      tr.dataset.line=String(row.line);tr.addEventListener('click',event=>{if(event.target.closest('button,input,select,a,label'))return;row.payment?openPaymentReview(row):openCorrection(row);});
      check.addEventListener('change',()=>{
        selectionToReview.delete(row.line);
        if(!check.checked)resetComparisonLine(row,check);
        updateCommitButton();
      });
      const transfer=isTransferRow(row);
      const rawNegative=/^\s*-/.test(String(row.raw?.valor||''));
      const adjustmentAmount=cardCreditText(row);
      const negativeAmount=!adjustmentAmount&&(row.kind==='transfer'?!row.incoming_transfer:row.kind!=='invoice_refund'&&(row.kind==='expense'||['despesa','débito','debito','deb'].includes(String(row.raw?.tipo||'').trim().toLocaleLowerCase('pt-BR'))||row.cents<0||rawNegative));
      const amountText=adjustmentAmount||(row.payment?money.format(-row.payment.cents/100):row.errors.length?String(row.raw?.valor||'—'):(negativeAmount?'−':row.kind==='invoice_refund'?'+':'')+'R$ '+decimal.format(Math.abs(row.cents)/100));
      tr.insertCell().hidden=true;
      const day=importCell(tr,row,'data',displayDate(row.day||row.raw?.data||'—'),'Data');
      if(!row.payment&&!row.card_adjustment_scope&&row.errors.some(error=>/fatura|data|vencimento/i.test(error)))day.classList.add('import-date-error');
      const description=importDescriptionCell(tr,row);
      importRuleControl(description,row);
      if(row.ai_suggestion){
        const suggestion=row.ai_suggestion,block=document.createElement('div');
        const text=document.createElement('small');text.textContent='Sugestão da IA: '+suggestion.category+(suggestion.subcategory?' / '+suggestion.subcategory:'');
        const accept=document.createElement('button'),reject=document.createElement('button');
        accept.type=reject.type='button';accept.className=reject.className='secondary';
        accept.textContent='Usar sugestão';reject.textContent='Dispensar';
        accept.addEventListener('click',async()=>{
          if(validationBusy||draftDirty||pendingAttempt)return;
          const prior=corrections.get(row.line);
          corrections.set(row.line,{line:row.line,values:{...prior?.values,categoria:suggestion.category,subcategoria:suggestion.subcategory},absolute_value:prior?.absolute_value??false});
          validationBusy=true;updateCommitButton();
          try{await recheckPreview();}catch(error){if(prior)corrections.set(row.line,prior);else corrections.delete(row.line);showError(error.message);}
          finally{validationBusy=false;updateCommitButton();}
        });
        reject.addEventListener('click',()=>block.remove());
        block.append(text,accept,reject);description.append(block);
      }
      if(row.description_suggestion){
        const original=document.createElement('small');
        original.textContent='Original: '+(row.description_original||row.raw?.descricao||'');
        description.append(original);
      }
      const statementContact=row.raw?._bradesco_statement_contact?row.raw.pessoa:'';
      const contact=importCell(tr,row,'pessoa',transfer?'—':row.contact||row.contact_suggestion||statementContact||'—','Contato');
      if(row.contact_suggestion&&!transfer){
        const mobileContact=document.createElement('div');
        mobileContact.className='import-contact-suggestion-mobile';
        mobileContact.textContent='Contato: '+(row.contact||row.contact_suggestion);
        description.append(mobileContact);
      }
      const category=importCell(tr,row,'categoria',transfer?'—':row.classification||row.category_suggestion?.label||'—','Categoria');
      const account=[row.account||String(row.raw?.conta||'—'),row.destination?`→ ${row.destination}`:''].filter(Boolean).join(' ');
      const destinationCell=importCell(tr,row,'conta',account,destinationLabel);
      const institution=destinationAccounts.get(row.account);
      if(institution){
        const target=destinationCell.querySelector('button')||destinationCell;
        target.replaceChildren(accountBankIdentity(institution,account));
      }
      const state=row.payment?'A conferir':row.state_label?.split(' · ')[0]||'—';
      importCell(tr,row,'estado',state==='Confirmado'&&!row.planned?'Realizado':state,'Status');
      const invoice=row.invoice_due&&row.card_id&&!row.errors.length?displayDate(row.invoice_due):'—';
      if(isCardRow(row))importCell(tr,row,'mes_fatura',invoice,'Fatura');
      else {const cell=tr.insertCell();cell.dataset.importField='mes_fatura';cell.className='import-empty';cell.textContent='—';}
      const details=tr.insertCell();details.hidden=true;
      details.textContent=[row.payment?'Pagamento de fatura':'',row.raw?.tipo,row.state_label,...(row.notices||[])].filter(Boolean).join(' · ');
      const amount=importCell(tr,row,'valor',amountText,'Valor');amount.classList.add('amount');
      if(negativeAmount||row.payment)amount.classList.add('negative');
      if(row.kind==='invoice_refund'){
        const credit=document.createElement('small');
        credit.className='import-line-meta';
        const decision=[...adjustmentForm.elements.decision.options].find(option=>option.value===row.card_decision);
        credit.textContent=row.raw?._prepaid_credit_label
          ?row.raw._prepaid_credit_label+' · aumenta o saldo do pré-pago'
          :(decision?.text||'Crédito de estorno')+' · reduz o valor a pagar da fatura';
        description.append(credit);
      }
      if(row.raw?._prepaid_difference){
        const difference=document.createElement('small');
        difference.className='import-line-meta';
        difference.textContent='O saldo calculado fica '+money.format(Math.abs(row.raw._prepaid_difference)/100)+
          (row.raw._prepaid_difference>0?' acima':' abaixo')+' do saldo do arquivo nesta linha.';
        description.append(difference);
      }
      const review=tr.insertCell(), edit=document.createElement('button');
      edit.type='button';
      if(row.payment){
        edit.className='import-payment-review';
        edit.textContent='Conferir';edit.title='Conferir pagamento';edit.setAttribute('aria-label',edit.title);
        edit.addEventListener('click',()=>openPaymentReview(row));
      }else{
        edit.className='icon';edit.textContent='✎';edit.title=`Corrigir linha ${row.line}`;edit.setAttribute('aria-label',edit.title);
        edit.addEventListener('click',()=>openCorrection(row));
      }
      review.append(document.createTextNode(' '),edit);fragment.append(tr);
      appendImportRuleRow(fragment,tr,row);
      if(canCompare(row)){
        const compare=document.createElement('button');compare.type='button';const explicit=row.card_part_comparable||row.possible_forecast;
        compare.className=explicit?'import-payment-review':'icon';compare.textContent=explicit?'Comparar':'⌕';compare.title=`Comparar linha ${row.line}`;compare.setAttribute('aria-label',compare.title);
        compare.addEventListener('click',()=>openComparison(row));review.append(document.createTextNode(' '),compare);
      }
      const warnings=row.payment?[]:[...lineErrors(row),...(row.notices||[]).filter(
        note=>/sem vínculo|inválid|ignora|saldos declarados do extrato divergem|Não foi possível conferir os saldos declarados|total declarado da fatura diverge|não foi possível conferir o total declarado|pagamentos e créditos declarados divergem|confira o valor na coluna (débito|crédito|debito|credito)|deve indicar apenas um débito ou um crédito|tipo informado diverge do sinal|pendências bancárias ficaram fora/i.test(note))];
      if(row.possible_forecast)warnings.push('Possível previsão · '+(row.forecast_difference?'diferença de R$ 0,01':'valor exato')+'. Confira em Comparar.');
      if(warnings.length||row.duplicates.length){
        const warningRow=document.createElement('tr');
        warningRow.className='import-warning-row';
        const warningCell=warningRow.insertCell();
        for(const [message,duplicate] of [
          [warnings.length?'⚠ '+warnings.join(' · '):'',false],
          [row.duplicates.length?(row.duplicates.some(note=>note.startsWith('ID externo já utilizado'))?
            'Duplicata bloqueada: ':'Possível duplicata: ')+row.duplicates.join(' · '):'',true],
        ]){
          if(!message)continue;
          const note=document.createElement('small');
          note.className=duplicate?'import-line-warning import-duplicate-warning':'import-line-warning';
          note.textContent=message;
          warningCell.append(note);
        }
        warningRow.addEventListener('click',()=>openCorrection(row));
        description.dataset.extraSearch=[description.dataset.extraSearch,warningCell.textContent].filter(Boolean).join(' ');
        fragment.append(warningRow);
      }
    }
    body.append(fragment);
    byId('import-duplicates-field').hidden=!data.rows.some(row=>row.duplicates.length>0);
    byId('import-preview').hidden=false;byId('import-selection-tools').hidden=false; byId('import-preview-button').hidden=true; byId('import-commit-button').hidden=false;
    syncWarningColumns();
    const plans=data.rows.filter(row=>row.planned).length;
    previewHint=`${data.rows.length} linhas conferidas. ${plans?`${plans} previsão(ões) não alteram o saldo realizado. `:''}Linhas com erro não podem ser importadas diretamente.`;
    updateCommitButton();
  }
  function applyTypeFields() {
    const kind=byId('correction-kind').value,transfer=kind==='transferencia',planned=byId('correction-estado').value==='previsto';
    for(const key of ['categoria','subcategoria','pessoa'])byId(`correction-${key}`).closest('.import-correction-field-with-action').hidden=transfer;
    byId('correction-conta_destino').closest('label').hidden=!transfer;
    byId('correction-data_conferencia').closest('label').hidden=planned;
    if(transfer&&quickCreateTarget){byId('import-quick-create').hidden=true;quickCreateTarget=null;}
    else if(quickCreateTarget&&!byId('import-quick-create').hidden)updateQuickCreateHelp(quickCreateTarget);
    renderCorrectionCategoryLists(kind);
    for(const key of ['data','tipo','valor','conta']){const input=byId(key==='tipo'?'correction-kind':'correction-'+key);input.required=true;input.setAttribute('aria-required','true');}
    byId('correction-conta_destino').required=transfer;
    const destination=byId('correction-conta').value.trim().toLocaleLowerCase('pt-BR');
    const account=catalog.accounts.find(a=>a.name.trim().toLocaleLowerCase('pt-BR')===destination);
    const raw=preview?.rows.find(row=>row.line===editingLine)?.raw;
    const legacyHolder=!raw?._entry_destination&&(raw?._sheet_model||raw?._spreadsheet_export);
    byId('correction-cartao').required=Boolean(account?.card_id&&legacyHolder);


    renderClassificationSuggestions();
  }
  function historyForReviewedLine() {
    const selected=byId('correction-conta').value.trim().normalize('NFC').toLocaleLowerCase('pt-BR');
    const account=catalog.accounts.find(item=>item.name.trim().normalize('NFC').toLocaleLowerCase('pt-BR')===selected);
    if(!account){
      const row=displayedRows.get(editingLine);
      const defaultAccount=catalog.accounts.find(item=>item.id===filePayload?.default_account_id);
      if(selected||row?.card_id||row?.raw?._entry_destination==='card'||!defaultAccount||defaultAccount.card_id)return [];
      return loadDescriptionHistory('ledger',defaultAccount.id);
    }
    if(!account.card_id)return loadDescriptionHistory('ledger',account.id);
    return loadDescriptionHistory('card',account.card_id);
  }
  function loadDescriptionHistory(scope,id) {
    const requests=historyByScope;
    const key=scope+':'+id;
    if(!requests.has(key))requests.set(key,{rows:null,controller:null,retryAfter:0});
    const cache=requests.get(key);
    if(cache.rows===null&&!cache.controller&&performance.now()>=cache.retryAfter){
      const controller=new AbortController();
      cache.controller=controller;
      const owner=workspace;
      const params=new URLSearchParams({scope,[scope==='card'?'card_id':'account_id']:id});
      const filter='?'+params;
      void request(`/api/workspaces/${owner}/import-history${filter}`,undefined,controller.signal)
        .catch(()=>null)
        .then(rows=>{
          cache.controller=null;
          if(requests!==historyByScope||owner!==workspace)return;
          if(rows===null){cache.retryAfter=performance.now()+1000;return;}
          cache.rows=rows;
          if(!dialog.hidden&&editingLine!==null)renderClassificationSuggestions();
        });
    }
    return cache.rows??[];
  }
  function renderClassificationSuggestions() {
    const kind=({receita:'income',despesa:'expense'})[byId('correction-kind').value];
    const history=window.ImportClassificationHistory;
    const current=Object.fromEntries(['categoria','subcategoria','pessoa'].map(key=>[key,byId(`correction-${key}`).value]));
    const suggestions=kind&&history
      ? history.suggestions(historyForReviewedLine(),byId('correction-descricao').value,kind,catalog)
          .filter(suggestion=>Object.keys(history.fill(current,suggestion,correctionTouched)).length)
      : [];
    // Leaving a field may emit change before the click reaches its suggestion.
    const signature=JSON.stringify(suggestions);
    if(signature===renderedSuggestions)return;
    renderedSuggestions=signature;
    suggestionBox.replaceChildren();
    suggestionBox.hidden=!suggestions.length;
    for(const suggestion of suggestions){
      if(!suggestionBox.childElementCount){const note=document.createElement('small');note.className='panel-note';note.textContent='Sugestões do histórico · escolha para completar campos opcionais vazios';suggestionBox.append(note);}
      const button=document.createElement('button');button.type='button';button.className='secondary';
      button.textContent=Object.values(suggestion.fields).join(' · ');
      button.title=`Preencher os campos opcionais vazios a partir de ${suggestion.description}`;
      button.addEventListener('click',()=>{
        const values=history.fill(
          Object.fromEntries(['categoria','subcategoria','pessoa'].map(key=>[key,byId(`correction-${key}`).value])),
          suggestion,correctionTouched);
        for(const [key,value] of Object.entries(values))byId(`correction-${key}`).value=value;
        if('categoria' in values||'subcategoria' in values)byId('correction-categoria').dispatchEvent(new Event('change'));
        editVersion++;clearTimeout(validationTimer);draftDirty=true;updateCommitButton();
        byId('import-correction-message').textContent='Sugestão aplicada ao rascunho. Aplique e confira novamente a linha.';
        renderClassificationSuggestions();
      });
      suggestionBox.append(button);
    }
  }
  function highlightImportErrors(row){
    const mapped = {description:'descricao', amount:'valor', day:'data', purchased:'data', expected_day:'data_prevista',
      account_id:'conta', destination_id:'conta_destino', reconciled_day:'data_conferencia', invoice_month:'mes_fatura', installments:'parcelas',
      first_installment:'parcela_inicial', amount_mode:'modo_valor', member_id:'cartao'};
    const field = mapped[row.error_field];
    if (field) {
      const input = byId('correction-'+field);
      input?.classList.add('import-field-error');
      input?.setAttribute('aria-invalid','true');
      input?.setAttribute('aria-describedby','import-correction-errors');
      return field;
    }
    const message=(row.errors||[]).join(' '),billing=/fatura/i.test(message),dateError=billing||/data|dia|vencimento/i.test(message);
    for(const key of ['data','data_prevista','mes_fatura']){
      const input=byId('correction-'+key);if(!input)continue;const invalid=key==='mes_fatura'?billing:dateError;
      input.classList.toggle('import-field-error',invalid);input.setAttribute('aria-invalid',String(invalid));
      input.setAttribute('aria-describedby',invalid?'import-correction-errors import-date-help':'import-date-help');
    }
  }
  function highlightOptionalFields(row){
    for(const key of ['categoria','subcategoria','pessoa']){
      const input=byId('correction-'+key);if(!input)continue;input.closest('label').querySelectorAll('.import-field-warning').forEach(n=>n.remove());
      const label=({categoria:'Categoria',subcategoria:'Subcategoria',pessoa:'Contato'})[key];
      const warning=(row.notices||[]).find(note=>((note.startsWith(label+':')||note.startsWith(label+' '))||(key==='pessoa'&&note.startsWith('Pessoa:')))&&/sem vínculo|ignora|inválid/.test(note));
      input.classList.toggle('import-unmatched',Boolean(warning));
      input.setAttribute('aria-invalid','false');input.title=warning||'';
      if(warning){const note=document.createElement('small');note.className='import-field-warning';note.textContent='Opcional: sem correspondência. Pode importar sem vínculo, adicionar o registro ou corrigir o texto.';input.closest('label').append(note);
        const choice=document.createElement('span');choice.className='import-field-choice import-field-warning';
        const add=document.createElement('button');add.type='button';add.className='subtle';add.textContent='Adicionar “'+input.value+'”';add.setAttribute('aria-label','Adicionar '+input.value+' ao cadastro');add.addEventListener('click',()=>showQuickCreate(key));
        const correct=document.createElement('button');correct.type='button';correct.className='subtle';correct.textContent='Corrigir';
        correct.addEventListener('click',()=>{
          const target=input.closest('label').control||input;
          target.focus();
          target.select();
        });
        choice.append(add,correct);input.closest('label').append(choice);}
    }
  }
  function correctionStatus(raw) {
    const registry=String(raw.registro??'').trim().toLowerCase();
    if(registry==='planejado')return 'previsto';
    if(registry==='realizado')return 'confirmado';
    const state=String(raw.estado||'').trim().toLowerCase();
    return ['confirmado','conciliado','realizado','2','3'].includes(state)?'confirmado':'previsto';
  }
  function correctionStatusPatch(raw,selected) {
    if(selected===correctionStatus(raw))return {};
    return {estado:selected,registro:selected==='confirmado'?'realizado':'planejado',data_conferencia:''};
  }
  function showCorrectionDiagnostics(row){
    byId('import-correction-errors').textContent=lineErrors(row).join(' ');
    byId('import-correction-info').textContent=(row.notices||[]).join(' · ');
    let duplicateNote=byId('import-correction-duplicates');
    if(!duplicateNote){
      duplicateNote=document.createElement('p');duplicateNote.id='import-correction-duplicates';
      duplicateNote.className='import-duplicate-warning';duplicateNote.setAttribute('role','status');
      byId('import-correction-errors').after(duplicateNote);
    }
    duplicateNote.hidden=!row.duplicates.length;
    duplicateNote.textContent=row.duplicates.length?(row.duplicates.some(note=>note.startsWith('ID externo já utilizado'))?
      'Duplicata bloqueada: ':'Possível duplicata: ')+row.duplicates.join(' · ')+'. Confira a referência indicada.':'';
  }
  function openCorrection(row,present=true,focus=true) {
    if(draftDirty){byId('import-correction-message').textContent='Aplique e confira as alterações desta linha antes de trocar ou reabrir o lançamento.';return;}
    importMemberRead?.abort();
    importMemberRead=null;
    editingLine=row.line;correctionTouched=new Set();const raw=row.raw||{};byId('import-correction-title').textContent=`Revisar linha ${row.line}`;
    showCorrectionDiagnostics(row);
    byId('import-correction-message').textContent='';
    const fields=byId('import-correction-fields');fields.replaceChildren();
    const holderColumn=raw._entry_destination||raw._sheet_model||raw._spreadsheet_export||
      raw._bradesco_invoice||raw._native_card_holder||raw._signed_profile==='invoice';
    const namedDestination=raw.conta||row.account||(!holderColumn?raw.cartao:'');
    const fallbackCard=raw._entry_ambiguous?null:catalog.cards.find(card=>
      row.card_id?card.id===row.card_id:card.account_id===filePayload?.default_account_id);
    const groups=[['descricao'],['data','tipo','valor'],['conta','cartao'],['estado','data_prevista','mes_fatura'],
      ['parcelas','parcela_inicial'],['categoria','subcategoria'],['pessoa','data_conferencia','id_externo'],['conta_destino']];
    for(const keys of groups){
      const group=document.createElement('div');group.className='import-review-row';
      if(keys[0]==='pessoa')group.classList.add('import-review-contact-row');
      for(const key of keys){
      const originalLabel=correctionFields.find(field=>field[0]===key)[1];
      const label=raw._entry_destination&&key==='conta'
        ? (raw._entry_ambiguous||raw._entry_destination==='default'?'Conta ou cartão':raw._entry_destination==='card'?'Cartão':'Conta')
        : originalLabel;
      const withAction=['categoria','subcategoria','pessoa'].includes(key),holder=document.createElement(withAction?'div':'label');
      if(withAction)holder.className='import-correction-field-with-action';
      const value=key==='estado'?correctionStatus(raw):key==='conta'?(namedDestination||fallbackCard?.name):
        key==='cartao'?raw.portador??raw.cartao:raw[key];
      const input=correctionInput(key,value);
      if(withAction){
        const fieldLabel=document.createElement('label');
        const caption=document.createElement('span');
        caption.className='import-field-caption';
        caption.textContent=label;
        fieldLabel.append(caption,input);
        holder.append(fieldLabel);
      }
      else if(key==='valor'){
        const caption=document.createElement('span');
        caption.id='correction-amount-caption';
        holder.append(caption,input);
      }
      else{const caption=document.createElement('span');caption.textContent=(key==='cartao'&&raw._entry_destination?'Titular':key==='cartao'&&(raw._sheet_model||raw._spreadsheet_export)?'Cartão / portador':label)+((['data','tipo','valor','conta'].includes(key)||(raw._entry_destination&&key==='descricao'))?' *':'');holder.append(caption,input);if(key==='cartao'&&raw._sheet_model)input.removeAttribute('list');}
      group.append(holder);
      if(withAction){
        const add=document.createElement('button');add.type='button';add.className='icon import-quick-create-trigger';
        add.textContent='+';add.title=({categoria:'Criar categoria',subcategoria:'Criar subcategoria',pessoa:'Criar contato'})[key];add.setAttribute('aria-label',add.title);
        add.addEventListener('click',()=>showQuickCreate(key));holder.append(add);
      }
      }
      fields.append(group);
      if(keys[0]==='descricao')fields.append(suggestionBox);
    }
    const mode=document.createElement('input');mode.type='hidden';mode.id='correction-modo_valor';mode.value=raw.modo_valor??'';fields.append(mode);
    const forecast=document.createElement('input');forecast.type='hidden';forecast.id='correction-gerar_previstas';forecast.value=raw.gerar_previstas??'';fields.append(forecast);
    for(const key of ['repeticao_cartao','frequencia_cartao','intervalo_cartao','ocorrencias_cartao']){
      const input=document.createElement('input');input.type='hidden';input.id='correction-'+key;input.value=raw[key]??'';fields.append(input);
    }
    let memberRequest=0;
    const owner=workspace,destination=byId('correction-conta'),holder=byId('correction-cartao');
    function setHolderSuggestions(members){
      ++memberRequest;
      importMemberRead?.abort();
      importMemberRead=null;
      fillSuggestionList('import-members-list',members.filter(member=>member.active).map(member=>member.name));
      holder.setAttribute('list','import-members-list');
    }
    async function loadMembers(){
      const current=++memberRequest,cardId=reviewedCardId(destination.value);
      importMemberRead?.abort();
      importMemberRead=null;
      holder.removeAttribute('list');
      fillSuggestionList('import-members-list',[]);
      if(!cardId)return;
      const controller=new AbortController();
      importMemberRead=controller;
      try{
        const members=await request(`/api/workspaces/${owner}/card-members/${cardId}`,undefined,controller.signal);
        if(controller.signal.aborted||current!==memberRequest||workspace!==owner||editingLine!==row.line||!holder.isConnected||
            cardId!==reviewedCardId(destination.value))return;
        importMemberRead=null;
        setHolderSuggestions(members);
      }catch{}finally{if(importMemberRead===controller)importMemberRead=null;}
    }
    for(const control of [destination,holder])control.addEventListener('input',()=>delete holder.dataset.memberSelected);
    destination.addEventListener('change',()=>void loadMembers());
    holder.addEventListener('terakron:refresh-import-options',()=>void loadMembers());
    void loadMembers();
    byId('import-quick-create').hidden=true;quickCreateTarget=null;
    const amount=String(raw.valor??'');byId('import-correction-absolute-field').hidden=!amount.trim().startsWith('-');
    byId('import-correction-absolute').checked=false;
    for(const key of ['categoria','subcategoria','pessoa']){
      const control=byId(`correction-${key}`);
      for(const event of ['input','change'])control.addEventListener(event,()=>{correctionTouched.add(key);renderClassificationSuggestions();});
    }
    byId('correction-descricao').addEventListener('input',renderClassificationSuggestions);
    for(const event of ['input','change'])byId('correction-categoria').addEventListener(event,()=>renderCorrectionCategoryLists(byId('correction-kind').value));
    const dateHelp=document.createElement('small');dateHelp.id='import-date-help';dateHelp.className='panel-note';dateHelp.textContent='Digite as datas como DD/MM/AAAA. Para usar o valor original, deixe sem alteração.';fields.append(dateHelp);
    byId('correction-kind').addEventListener('change',applyTypeFields);byId('correction-conta').addEventListener('change',applyTypeFields);
    function syncAmountCaption(){
      byId('correction-amount-caption').textContent=
        byId('correction-estado').value==='confirmado'?'Valor efetivo *':'Valor previsto *';
    }
    byId('correction-estado').addEventListener('change',()=>{applyTypeFields();syncAmountCaption();});
    applyTypeFields();
    syncAmountCaption();
    controlSnapshot=new Map([...byId('import-correction-form').querySelectorAll('input,select')].map(input=>[input.id,input.type==='checkbox'?input.checked:input.value]));
    highlightOptionalFields(row);const invalidField=highlightImportErrors(row);
    if(!present)return;
    const cardReview=isCardRow(row)||reviewedCardId(destination.value)||filePayload?.import_profile?.startsWith('card-');
    if(cardReview&&byId('correction-kind').value==='despesa'&&row.kind!=='invoice_refund'){
      showPurchaseReview(row,setHolderSuggestions);
    }else if(!cardReview){
      showBankReview(row);
    }else{
      correctionDialog.hidden=false;
      if(!correctionDialog.open)correctionDialog.showModal();
      if(focus)byId('correction-'+(invalidField||'data'))?.focus({preventScroll:true});
    }
    updateCommitButton();
  }

  function reviewedCardId(value){
    const normalized=value.trim().normalize('NFC').toLocaleLowerCase('pt-BR');
    return catalog.cards.find(card=>card.name.trim().normalize('NFC').toLocaleLowerCase('pt-BR')===normalized)?.id;
  }
  function showBankReview(row){
    const panel=byId('entry-dialog'),form=byId('entry-form'),fields=form.elements;
    const messages=byId('entry-import-messages'),extra=byId('entry-import-extra');
    const details=byId('entry-import-details'),reset=byId('entry-import-reset'),loans=[];
    const original=id=>byId('correction-'+id);
    const primary=form.querySelector('.primary');
    const destination=fields.destination_id;
    let working=false;
    let categoryPicker=null;
    const kinds={despesa:'expense',receita:'income',transferencia:'transfer'};
    const importKinds={expense:'despesa',income:'receita',transfer:'transferencia'};
    function move(node,target,after=null){
      const marker=document.createComment('import review');
      node.before(marker);
      node.classList.add('import-adopted');
      if(after)after.after(node);else target.append(node);
      loans.push([marker,node]);
    }
    function unmount(){
      categoryPicker?.unmount();
      categoryPicker=null;
      for(const [marker,node] of loans.splice(0).reverse()){
        marker.replaceWith(node);node.classList.remove('import-adopted');
      }
    }
    function mount(){
      move(original('conta').closest('label'),null,byId('entry-account-field'));
      for(const [id,key] of [['entry-category-field','categoria'],['entry-contact-field','pessoa']]){
        move(original(key).closest('.import-correction-field-with-action'),byId(id));
      }
      for(const id of ['import-correction-errors','import-correction-duplicates','import-correction-message',suggestionBox.id]){
        const node=byId(id);
        if(node)move(node,messages);
      }
      move(original('subcategoria').closest('.import-correction-field-with-action'),extra);
      categoryPicker=mountReviewCategoryPicker('bank',()=>fields.kind.value);
      for(const key of ['data_prevista','data_conferencia','id_externo']){
        move(original(key).closest('label'),extra);
      }
      move(byId('import-correction-info').closest('details'),extra);
      move(byId('import-correction-absolute-field'),extra);
      messages.hidden=false;
    }
    function refreshTransfer(){
      original('kind').value=importKinds[fields.kind.value];
      applyTypeFields();
      categoryPicker?.refreshOptions();
    }
    function refreshDescription(){
      original('descricao').value=fields.description.value;
      renderClassificationSuggestions();
    }
    window.dispatchEvent(new CustomEvent('terakron:review-entry-import',{detail:{
      fill(){
        form.classList.add('entry-import-mode');
        fields.kind.value=kinds[original('kind').value]||'expense';
        fields.kind.dispatchEvent(new Event('change'));
        fields.status.value=original('estado').value==='previsto'?'planned':'movements';
        fields.description.value=original('descricao').value;
        fields.day.value=canonicalDate(original('data').value);
        fields.amount.value=original('valor').value;
        fields.account_id.disabled=true;
        const savedTarget=original('conta_destino').value.trim().toLocaleLowerCase('pt-BR');
        destination.value=[...destination.options].find(option=>option.value&&
          option.text.trim().toLocaleLowerCase('pt-BR')===savedTarget)?.value||'';
        for(const field of [fields.category_id,fields.contact_id,fields.payment_method_id,fields.repeat])field.disabled=true;
        mount();
        fields.kind.addEventListener('change',refreshTransfer);
        fields.description.addEventListener('input',refreshDescription);
        if(row.error_field==='day')fields.day.focus();
      },
      async apply(data){
        if(working||(data.kind!=='transfer'&&!categoryPicker?.accept()))return;
        working=true;
        primary.disabled=reset.disabled=true;
        try{
          unmount();
          for(const [field,value] of Object.entries({kind:importKinds[data.kind],descricao:data.description,
            data:displayDate(data.day),valor:data.amount,estado:data.status==='planned'?'previsto':'confirmado'})){
            original(field).value=value;
          }
          if(data.kind==='transfer'){
            original('conta_destino').value=destination.selectedOptions[0]?.text||'';
          }
          if(await validateCorrection())panel.close();
          else if(panel.open)mount();
        }finally{
          working=false;
          primary.disabled=reset.disabled=false;
        }
      },
      async reset(){
        if(working)return;
        working=true;
        primary.disabled=reset.disabled=true;
        try{
          if(await restoreOriginalLine()&&panel.open)panel.close();
        }finally{
          working=false;
          primary.disabled=reset.disabled=false;
        }
      },
      closed(){
        unmount();
        form.classList.remove('entry-import-mode');
        messages.hidden=true;
        fields.description.removeEventListener('input',refreshDescription);
        fields.kind.removeEventListener('change',refreshTransfer);
        fields.account_id.disabled=false;
        fields.payment_method_id.disabled=false;
        if(working||dialog.hidden)return;
        draftDirty=false;
        clearTimeout(validationTimer);
        closeCorrectionPanel();
        updateCommitButton();
      },
    }}));
  }
  function mountReviewCategoryPicker(scope,kind){
    const root=byId('correction-categoria'),child=byId('correction-subcategoria');
    const label=root.closest('label'),input=root.cloneNode(false),list=document.createElement('datalist');
    input.id=`import-${scope}-category-path`;input.maxLength=163;
    list.id=`import-${scope}-category-options`;input.setAttribute('list',list.id);
    root.hidden=true;label.htmlFor=input.id;label.append(input,list);
    let options=[],updating=false;
    const display=()=>[root.value,child.value].filter(Boolean).join(' / ');
    const nameKey=name=>name.trim().normalize('NFC').replace(/\s+/gu,' ').toLocaleLowerCase('pt-BR');
    function refreshOptions(){
      options=reviewCategoryOptions(kind());
      const labels=[...new Set(options.map(option=>option.label))].sort((a,b)=>a.localeCompare(b,'pt-BR'));
      list.replaceChildren(...labels.map(value=>new Option(value,value)));
    }
    function sync(){
      if(updating)return;
      refreshOptions();
      input.value=display();
      input.setCustomValidity('');
    }
    function choose(){
      if(input.value===display())return true;
      const matches=options.filter(option=>nameKey(option.label)===nameKey(input.value));
      if(matches.length>1){
        input.setCustomValidity('Escolha a categoria principal e use Subcategoria em Dados complementares.');
        return false;
      }
      const selected=matches[0];
      updating=true;
      setReviewValue('categoria',selected?.root??input.value.trim());
      setReviewValue('subcategoria',selected?.child??'');
      updating=false;
      sync();
      return true;
    }
    input.addEventListener('input',()=>input.setCustomValidity(''));
    input.addEventListener('change',choose);
    root.addEventListener('change',sync);
    root.addEventListener('terakron:refresh-import-options',refreshOptions);
    child.addEventListener('change',sync);
    sync();
    return {
      refreshOptions,
      accept(){return choose()||input.reportValidity();},
      unmount(){
        root.removeEventListener('change',sync);
        root.removeEventListener('terakron:refresh-import-options',refreshOptions);
        child.removeEventListener('change',sync);
        root.hidden=false;label.removeAttribute('for');input.remove();list.remove();
      },
    };
  }
  function showPurchaseReview(row,setHolderSuggestions){
    const shared=byId('purchase-dialog');
    const panel=byId('import-correction-dialog');
    const form=byId('purchase-form');
    const fields=form.elements;
    const extra=byId('purchase-import-fields');
    const detailsBody=byId('purchase-import-extra');
    const proposal=row.installment_hint;
    const owner=workspace,destination=byId('correction-conta'),holder=byId('correction-cartao');
    const manage=byId('purchase-add-member');
    const updateMemberAction=()=>{manage.disabled=!reviewedCardId(destination.value);};
    destination.addEventListener('input',updateMemberAction);
    destination.addEventListener('change',updateMemberAction);
    let futureSelected=row.raw?.gerar_previstas==='sim',categoryPicker=null;
    let previousInstallmentFields={repetition:'single',installments:'1',first_installment:'1',amount_mode:'total'};
    const loans=[];
    const transfer=(node,target)=>{
      const marker=document.createComment('import correction');
      node.before(marker);
      target.append(node);
      loans.push([marker,node]);
    };
    function restoreControls(){
      categoryPicker?.unmount();
      categoryPicker=null;
      for(const [marker,node] of loans.splice(0).reverse())marker.replaceWith(node);
      extra.replaceChildren();
      detailsBody.replaceChildren();
      fields.member_id.disabled=false;
      fields.category_id.disabled=false;
      fields.contact_id.disabled=false;
    }
    function borrow(key,slot,label){
      const control=byId('correction-'+key);
      const element=control.closest('.import-correction-field-with-action')||control.closest('label');
      if(label)element.firstChild.textContent=label;
      element.classList.add('purchase-import-control');
      transfer(element,slot);
    }
    function mount(){
      panel.hidden=true;
      const messages=byId('import-correction-errors');
      if(messages.textContent)transfer(messages,extra);
      for(const id of ['import-correction-duplicates','import-correction-message']){
        const item=byId(id);
        if(item)transfer(item,extra);
      }
      transfer(byId('import-correction-info').closest('details'),detailsBody);
      transfer(suggestionBox,extra);
      transfer(byId('import-correction-absolute-field'),detailsBody);
      borrow('conta',byId('purchase-destination'),'Conta / cartão');
      transfer(holder,byId('purchase-holder-slot'));
      updateMemberAction();
      const classifications=byId('purchase-classifications');
      borrow('categoria',classifications);
      borrow('pessoa',classifications);
      borrow('subcategoria',detailsBody);
      categoryPicker=mountReviewCategoryPicker('card',()=>'expense');
      const details=document.createElement('div');
      details.className='purchase-row purchase-import-extra';
      detailsBody.append(details);
      for(const key of ['data_prevista','data_conferencia','id_externo'])borrow(key,details);
      fields.member_id.disabled=true;
      fields.category_id.disabled=true;
      fields.contact_id.disabled=true;
    }
    function syncFields(){
      fields.description.value=byId('correction-descricao').value;
      fields.amount.value=byId('correction-valor').value;
      fields.purchased.value=canonicalDate(byId('correction-data').value);
      fields.invoice_month.value=byId('correction-mes_fatura').value;
      fields.realize.value=byId('correction-estado').value==='confirmado'?'confirmed':'planned';
      fields.installments.value=byId('correction-parcelas').value||'1';
      fields.first_installment.value=byId('correction-parcela_inicial').value||'1';
      const recurring=row.raw?.repeticao_cartao;
      fields.repetition.value=recurring?'fixed':Number(fields.installments.value)>1?'installment':'single';
      fields.end_mode.value=recurring==='fixed'?'endless':'defined';
      fields.frequency.value=row.raw?.frequencia_cartao||'month';
      fields.interval.value=row.raw?.intervalo_cartao||'1';
      fields.count.value=row.raw?.ocorrencias_cartao||'12';
      fields.amount_mode.value=row.raw?.modo_valor==='installment'?'installment':'total';
    }
    function offerFutureInstallments(){
      if(!proposal)return;
      const label=document.createElement('label'),checkbox=document.createElement('input');
      label.className='check-row';
      checkbox.type='checkbox';
      checkbox.checked=futureSelected;
      label.append(checkbox,' Criar parcelas futuras identificadas no arquivo ('+proposal.number+'/'+proposal.total+')');
      extra.append(label);
      checkbox.addEventListener('change',()=>{
        futureSelected=checkbox.checked;
        if(futureSelected)previousInstallmentFields=Object.fromEntries(
          Object.keys(previousInstallmentFields).map(name=>[name,fields[name].value]));
        const values=futureSelected?{
          repetition:'installment',installments:String(proposal.total),first_installment:String(proposal.number),amount_mode:'installment',
        }:previousInstallmentFields;
        for(const [name,value] of Object.entries(values))fields[name].value=value;
        fields.repetition.dispatchEvent(new Event('change'));
        fields.amount_mode.dispatchEvent(new Event('change'));
      });
    }
    let working=false,applied=false;
    function remount(){
      mount();offerFutureInstallments();
    }
    window.dispatchEvent(new CustomEvent('terakron:review-card-import',{detail:{
      fill(){
        syncFields();remount();
      },
      memberChoice(){
        const cardId=reviewedCardId(destination.value);
        if(!cardId)return null;
        return {cardId,apply(member,members){
          if(workspace!==owner||editingLine!==row.line||!holder.isConnected||reviewedCardId(destination.value)!==cardId)return;
          setHolderSuggestions(members);
          holder.value=member.name;
          holder.dataset.memberSelected='true';
        }};
      },
      async apply(){
        if(working||!categoryPicker?.accept())return;
        working=true;
        const primary=form.querySelector('.primary'),reset=byId('purchase-import-reset');
        primary.disabled=reset.disabled=true;
        try {
          restoreControls();
          const parcelled=fields.repetition.value==='installment';
          const recurring=fields.repetition.value==='fixed';
          const values={
            descricao:fields.description.value,valor:fields.amount.value,
            data:displayDate(fields.purchased.value),mes_fatura:fields.invoice_month.value,
            estado:fields.realize.value==='confirmed'?'confirmado':'previsto',
            parcelas:parcelled?fields.installments.value:'1',
            parcela_inicial:parcelled?fields.first_installment.value:'1',
            modo_valor:parcelled?fields.amount_mode.value:'total',
            gerar_previstas:parcelled&&futureSelected?'sim':'',
            repeticao_cartao:recurring?(fields.end_mode.value==='endless'?'fixed':'finite'):'',
            frequencia_cartao:recurring?fields.frequency.value:'',
            intervalo_cartao:recurring?fields.interval.value:'',
            ocorrencias_cartao:recurring&&fields.end_mode.value==='defined'?fields.count.value:'',
          };
          for(const [key,value] of Object.entries(values))byId('correction-'+key).value=value;
          applied=await validateCorrection();
          if(applied){
            if(shared.open)shared.close();
            else closeCorrectionPanel();
          }else if(shared.open){
            restoreControls();
            remount();
          }
        }finally{
          working=false;
          primary.disabled=reset.disabled=false;
        }
      },
      async reset(){
        if(working)return;
        working=true;
        const primary=form.querySelector('.primary'),reset=byId('purchase-import-reset');
        primary.disabled=reset.disabled=true;
        try{
          applied=await restoreOriginalLine();
          if(applied&&shared.open)shared.close();
        }finally{
          working=false;
          primary.disabled=reset.disabled=false;
        }
      },
      closed(){
        destination.removeEventListener('input',updateMemberAction);
        destination.removeEventListener('change',updateMemberAction);
        restoreControls();
        if(working||dialog.hidden)return;
        if(!applied){draftDirty=false;clearTimeout(validationTimer);closeCorrectionPanel();updateCommitButton();}
        else closeCorrectionPanel();
      },
    }}));
  }
  const columnDialog=byId('import-column-dialog'),columnForm=byId('import-column-form');
  function chooseImportColumns(info){
    const body=byId('import-column-rows');body.replaceChildren();
    for(const column of info.columns){
      const row=body.insertRow();row.insertCell().textContent=column.name;
      const examples=row.insertCell();
      for(const sample of column.samples){const line=document.createElement('div');line.textContent=sample;examples.append(line);}
      const select=document.createElement('select');select.required=true;
      select.setAttribute('aria-label','Significado de '+column.name);
      select.append(new Option('Escolha',''),...info.roles.map(([value,label])=>new Option(label,value)));
      select.value=info.selected?.[column.index]||column.suggested||''; // r22: coluna sem escolha salva recebe a sugestão
      row.insertCell().append(select);
    }
    byId('import-column-error').textContent=info.error?'⚠ '+info.error:'';byId('import-column-error').classList.toggle('import-error-visible',!!info.error);
    if(info.error)for(const row of body.rows)if(info.error.includes('“'+row.cells[0].textContent+'”'))row.classList.add('import-column-conflict');
    delete byId('import-column-error').dataset.mobileConflict;
    byId('import-column-remember').checked=info.remember_columns??true;
    return new Promise(resolve=>{
      columnDialog.addEventListener('close',()=>resolve(columnDialog.returnValue==='apply'
        ? {column_mapping:[...body.querySelectorAll('select')].map(select=>select.value),remember_columns:byId('import-column-remember').checked}
        : null),{once:true});
      columnDialog.returnValue='';
      checkMobileColumnConflicts(false);
      columnDialog.showModal();
    });
  }
  // 1.0089 r22 (P_IMPORT_CONFLITO_COLUNA_01): conflito ou coluna sem escolha é mostrado antes de enviar,
  // com as linhas marcadas em laranja e a descrição exata do que corrigir.
  function columnProblems(){
    const body=byId('import-column-rows'),rows=[...body.rows],roles=new Map();
    for(const row of rows)row.classList.remove('import-column-conflict');
    const empty=rows.filter(row=>!row.querySelector('select').value);
    if(empty.length){for(const row of empty)row.classList.add('import-column-conflict');
      return {rows:empty,text:(empty.length===1?'A coluna “'+empty[0].cells[0].textContent+'” está sem escolha.':'As colunas '+empty.map(r=>'“'+r.cells[0].textContent+'”').join(', ')+' estão sem escolha.')+' Escolha o significado ou Ignorar.'};}
    for(const row of rows){const select=row.querySelector('select');if(['ignore','complemento'].includes(select.value))continue;
      if(!roles.has(select.value))roles.set(select.value,[]);roles.get(select.value).push(row);}
    const repeated=[...roles.entries()].find(([,list])=>list.length>1);
    if(!repeated)return null;
    const [role,list]=repeated,label=list[0].querySelector('select').selectedOptions[0].textContent;
    for(const row of list)row.classList.add('import-column-conflict');
    const names=list.map(r=>'“'+r.cells[0].textContent+'”');
    return {rows:list,text:'As colunas '+names.slice(0,-1).join(', ')+' e '+names.at(-1)+' estão marcadas como “'+label+'”, e cada campo aceita uma só coluna. Deixe “'+label+'” em uma delas e mude as outras para Ignorar (ou outro significado).'};
  }
  byId('import-column-rows').addEventListener('change',()=>{if(byId('import-column-rows').querySelector('.import-column-conflict')){const problem=columnProblems();byId('import-column-error').textContent=problem?'⚠ '+problem.text:'';}});
  columnForm.addEventListener('submit',event=>{event.preventDefault();
    const problem=columnProblems(),error=byId('import-column-error');
    if(problem){error.textContent='⚠ '+problem.text;error.classList.add('import-error-visible');
      problem.rows[0].scrollIntoView({block:'center',behavior:'smooth'});problem.rows[0].querySelector('select').focus({preventScroll:true});return;}
    error.classList.remove('import-error-visible');columnDialog.close('apply');});
  columnForm.noValidate=true;
  // 1.0089 r22 (P_REVISAR_COLUNAS_VISIVEL_01): Revisar colunas ao lado de Cartão de crédito, no padrão dos botões,
  // e repetido na prévia, acima da tabela, onde os avisos aparecem. Os dois acionam a mesma revisão.
  {const main=byId('import-review-columns'),row=byId('import-profile')?.querySelector('.row');
   if(row){main.classList.add('import-review-columns-inline');row.append(main);}
   const tools=byId('import-selection-tools');
   if(tools&&!byId('import-review-columns-preview')){const copy=document.createElement('button');copy.type='button';copy.id='import-review-columns-preview';
     copy.className='import-review-columns-preview';copy.textContent='Revisar colunas';copy.title='Rever o significado de cada coluna do arquivo';copy.hidden=true;
     copy.addEventListener('click',()=>main.click());tools.append(copy);
     new MutationObserver(()=>{copy.hidden=main.hidden;}).observe(main,{attributes:true,attributeFilter:['hidden']});}}

  function checkMobileColumnConflicts(focus) {
    if (!matchMedia('(max-width: 600px)').matches) return false;
    const columns = new Map();
    const rows = [...byId('import-column-rows').rows];
    for (const row of rows) {
      const field = row.querySelector('select');
      if (!field.value || field.value === 'ignore' || field.value === 'complemento') continue;
      if (!columns.has(field.value)) columns.set(field.value, []);
      columns.get(field.value).push(field);
    }
    const conflicts = [...columns.values()].filter(fields => fields.length > 1);
    const invalid = new Set(conflicts.flat());
    for (const row of rows) {
      const field = row.querySelector('select');
      row.toggleAttribute('data-mapping-conflict', invalid.has(field));
      if (invalid.has(field)) field.setAttribute('aria-invalid', 'true');
      else field.removeAttribute('aria-invalid');
    }
    const error = byId('import-column-error');
    if (invalid.size) {
      if (error.dataset.mobileConflict === undefined) error.dataset.mobileConflict = error.textContent;
      error.textContent = conflicts.map(fields => {
        const names = fields.map(field => field.closest('tr').cells[0].textContent).join(', ');
        return names + ' → ' + fields[0].selectedOptions[0].textContent + '. Mantenha esse campo em uma coluna e escolha outro campo ou Ignorar nas demais.';
      }).join(' ');
      if (focus) conflicts[0][0].focus();
    } else if (error.dataset.mobileConflict !== undefined) {
      error.textContent = error.dataset.mobileConflict;
      delete error.dataset.mobileConflict;
    }
    return Boolean(invalid.size);
  }
  columnForm.addEventListener('change', event => {
    if (event.target.matches('#import-column-rows select')) checkMobileColumnConflicts(false);
  });
  for(const id of ['import-column-close','import-column-cancel'])byId(id).addEventListener('click',()=>columnDialog.close());
  window.addEventListener('terakron:workspace',()=>{if(columnDialog.open)columnDialog.close();});
  function setImportColumnReview(available) {
    byId('import-review-columns').hidden = !available;
    byId('import-preview-column-tools').hidden = !available;
  }
  async function reviewImportColumns(event) {
    if(validationBusy||draftDirty||pendingAttempt||!preview?.column_mapping_info)return;
    if (columnDialog.open) return;
    const trigger = event.currentTarget;
    const fromCredit = trigger.id === 'import-review-columns-credit';
    if (fromCredit && !adjustmentDraft) return;
    const owner=workspace,file=filePayload,choice=await chooseImportColumns(preview.column_mapping_info);
    if(!choice||workspace!==owner||filePayload!==file)return;
    const before={column_mapping:file.column_mapping,remember_columns:file.remember_columns};
    Object.assign(file,choice);validationBusy=true;updateCommitButton();
    try{await recheckPreview();}
    catch(error){Object.assign(file,before);showError(error.message);}
    finally{validationBusy=false;updateCommitButton();}
  }
  for (const id of ['import-review-columns', 'import-review-columns-preview', 'import-review-columns-credit']) {
    byId(id).addEventListener('click', reviewImportColumns);
  }
  function chooseImportSheet(info){
    const dialog=byId('import-sheet-dialog'),options=byId('import-sheet-options');
    byId('import-sheet-title').textContent=info.date_order_required?'Qual é a ordem das datas do arquivo?':
      info.period_blocks?'Quais blocos da fatura deseja importar?':
      info.table_selection_required?'Quais tabelas deseja importar?':'Quais abas deseja importar?';
    let available=info.tables?.map(table=>[table.ref,`${table.label} · ${table.count} lançamento(s)`])??info.sheets?.map(name=>[name,name]);
    if(info.date_order_required){
      const [first,second,year]=info.example.split('/');
      available=[['dmy',`Dia/mês/ano · ${info.example} → dia ${first}, mês ${second}, ano ${year}`],
                 ['mdy',`Mês/dia/ano · ${info.example} → dia ${second}, mês ${first}, ano ${year}`]];
    }
    options.replaceChildren();
    for(const [value,name] of available){
      const label=document.createElement('label'),input=document.createElement('input');
      input.type=info.date_order_required?'radio':'checkbox';input.name='import-sheet';input.value=value;
      label.append(input,document.createTextNode(' '+name));options.append(label);
    }
    return new Promise(resolve=>{
      dialog.addEventListener('close',()=>{
        if(dialog.returnValue!=='apply'){resolve(null);return;}
        const checked=Array.from(options.querySelectorAll('input:checked'),input=>input.value);
        resolve(info.date_order_required?{date_order:checked[0]}:info.table_selection_required?{table_refs:checked}:
          checked.length===1?{sheet_name:checked[0]}:{sheet_names:checked});
      },{once:true});
      dialog.returnValue='';dialog.showModal();
    });
  }
  function confirmPrepaidMovements(info){
    const dialog=byId('import-sheet-dialog'),options=byId('import-sheet-options');
    byId('import-sheet-title').textContent='Confira os movimentos do pré-pago';
    options.replaceChildren();
    function individualQuestion(row){
      const group=document.createElement('fieldset'),legend=document.createElement('legend'),note=document.createElement('p');
      legend.textContent='Linha '+row.line+' · '+row.description+' · '+money.format(row.cents/100);
      note.textContent=row.before!=null&&row.after!=null
        ?'Saldo anterior '+money.format(row.before/100)+' · saldo informado '+money.format(row.after/100)+'.'
        :'A descrição e a coluna de valor indicam sentidos diferentes.';
      group.append(legend,note);
      for(const [value,title,change] of [['credit','Registrar como crédito',row.cents],['debit','Registrar como saída',-row.cents],['skip','Deixar para conferir depois',0]]){
        const label=document.createElement('label'),input=document.createElement('input');
        input.type='radio';input.name=String(row.line);input.value=value;input.required=true;
        const suffix=value==='skip'||row.before==null?'':' · saldo calculado '+money.format((row.before+change)/100);
        label.append(input,document.createTextNode(' '+title+suffix));group.append(label);
      }
      return group;
    }
    const purchases=info.conflicts.filter(row=>row.purchase_balance_increase);
    const grouped=purchases.length>1;
    if(grouped){
      const group=document.createElement('fieldset'),legend=document.createElement('legend'),example=document.createElement('p');
      legend.textContent=purchases.length+' compras estão na coluna Compras, mas o saldo aumenta. Como deseja registrá-las?';
      const first=purchases[0];
      example.textContent='Exemplo: '+first.description+' ('+money.format(first.cents/100)+'). O saldo passa de '+
        money.format(first.before/100)+' para '+money.format(first.after/100)+'.';
      group.append(legend,example);
      const individual=document.createElement('fieldset');
      individual.hidden=true;individual.disabled=true;
      for(const [value,title] of [['debit','Registrar as compras como saídas'],['credit','Registrar as compras como créditos'],
                                 ['skip','Deixar as compras para depois'],['individual','Revisar uma por uma']]){
        const label=document.createElement('label'),input=document.createElement('input');
        input.type='radio';input.name='purchases';input.value=value;input.required=true;
        input.addEventListener('change',()=>{
          const expanded=input.value==='individual';
          if(expanded&&!individual.childElementCount){
            for(const row of purchases)individual.append(individualQuestion(row));
          }
          individual.hidden=!expanded;individual.disabled=!expanded;
        });
        label.append(input,document.createTextNode(' '+title));group.append(label);
      }
      options.append(group,individual);
    }
    for(const row of info.conflicts){
      if(!grouped||!row.purchase_balance_increase)options.append(individualQuestion(row));
    }
    return new Promise(resolve=>{
      dialog.addEventListener('close',()=>{
        const lines=Object.fromEntries(new FormData(byId('import-sheet-form')));
        if(grouped){
          if(lines.purchases!=='individual'){
            for(const row of purchases)lines[row.line]=lines.purchases;
          }
          delete lines.purchases;
        }
        resolve(dialog.returnValue==='apply'?{prepaid_choices:{signature:info.signature,lines}}:null);
      },{once:true});
      dialog.returnValue='';dialog.showModal();
    });
  }
  byId('import-sheet-form').addEventListener('submit',event=>{event.preventDefault();if(byId('import-sheet-options').querySelector('input:checked'))byId('import-sheet-dialog').close('apply');});
  byId('import-sheet-cancel').addEventListener('click',()=>byId('import-sheet-dialog').close());
  window.addEventListener('terakron:workspace',()=>{if(byId('import-sheet-dialog').open)byId('import-sheet-dialog').close();});
  function chooseHistoryReading(info){
    const dialog=document.createElement('dialog'),form=document.createElement('form');
    const title=document.createElement('h2'),note=document.createElement('p');
    title.textContent='Leitura do histórico'+(info.sheet_context?' · '+info.sheet_context:'');dialog.setAttribute('aria-label',title.textContent);
    note.textContent=(info.changed?'O formato mudou. Confira a leitura.':'Confira como ler este formato.')+(info.examples.length>1?' Linhas sem valor não viram lançamento: escolha se o texto completa a descrição ou se deve ser ignorado.':'');
    form.append(title,note);
    for(const example of info.examples){
      const row=document.createElement('div'),label=document.createElement('label'),sample=document.createElement('small'),select=document.createElement('select');
      row.className='fragment-choice-field';select.id='history-position-'+example.position;
      label.htmlFor=select.id;label.textContent=info.structured&&example.position>1?'Detalhe do lançamento':example.position+'ª linha do histórico';
      sample.textContent=example.text;label.append(document.createElement('br'),sample);
      // 1.0089 r34 (P_IMPORT_LINHA_AMBIGUA_SEM_VALOR_01): mostra o lançamento de origem do trecho sem valor; Ignorar não cria lançamento.
      if(example.context&&example.position>1){const origin=document.createElement('small');origin.className='fragment-choice-context';
        origin.textContent='Linha sem valor, logo abaixo de: '+example.context;label.append(document.createElement('br'),origin);}
      select.name=String(example.position);select.required=true;
      select.add(new Option('Escolha…',''));select.add(new Option('Usar na descrição','descricao'));
      if(info.examples.length>1)select.add(new Option('Ignorar','ignore'));
      else select.value='descricao';
      if(example.suggested){
        const labels={cartao_final:'Final do cartão',categoria:'Categoria',parcela:'Parcela atual / Total de parcelas'};
        select.add(new Option(labels[example.suggested],example.suggested));
        select.value=example.suggested;
      }else if(example.position===1)select.value='descricao';
      row.append(label,select);form.append(row);
    }
    const cancel=document.createElement('button'),apply=document.createElement('button'),actions=document.createElement('div');
    actions.className='actions';cancel.type='button';cancel.textContent='Cancelar';cancel.onclick=()=>dialog.close();
    apply.className='primary';apply.textContent='Confirmar leitura';actions.append(cancel,apply);form.append(actions);
    const first=form.querySelector('select');
    form.onchange=()=>first.setCustomValidity('');
    form.onsubmit=event=>{
      event.preventDefault();
      if(!Array.from(form.querySelectorAll('select')).slice(0,info.minimum).some(s=>s.value==='descricao')){
        first.setCustomValidity('Mantenha ao menos uma linha de descrição para cada lançamento.');first.reportValidity();return;
      }
      dialog.close('apply');
    };
    dialog.append(form);document.body.append(dialog);
    return new Promise(resolve=>{
      const leave=()=>dialog.close();window.addEventListener('terakron:workspace',leave);
      dialog.onclose=()=>{window.removeEventListener('terakron:workspace',leave);
        resolve(dialog.returnValue==='apply'?{fragment_choices:{signature:info.signature,positions:Object.fromEntries(new FormData(form))}}:null);
        dialog.remove();};dialog.showModal();
    });
  }
  async function generatePreview(payload,signal){
    const owner=workspace, session=previewSession, serial=++previewRequest;
    let data=await request(`/api/workspaces/${owner}/imports/preview`,{
      ...payload,auto_fill_history:byId("import-auto-fill").checked,previous_preview:payload.previous_preview??replaceablePreviewId??undefined,
    },signal);
    while(data.column_mapping_required||data.sheet_selection_required||data.history_format_required||data.table_selection_required||data.date_order_required||data.prepaid_review_required){
      const sourceChoice=data.sheet_selection_required||data.table_selection_required||data.date_order_required||data.prepaid_review_required;
      const choice=await (data.prepaid_review_required?confirmPrepaidMovements(data):data.history_format_required?chooseHistoryReading(data):sourceChoice?chooseImportSheet(data):chooseImportColumns(data));
      if(!choice||owner!==workspace||session!==previewSession)throw new Error('Identificação cancelada. Revise as colunas para continuar.');
      if(choice.table_refs){
        if(payload.sheet_names){
          payload.sheet_names=payload.sheet_names.flatMap(name=>name===data.table_sheet?choice.table_refs:[name]);
          if(payload.sheet_options)delete payload.sheet_options[data.table_sheet];
        }else if(choice.table_refs.length===1)payload.sheet_name=choice.table_refs[0];
        else{delete payload.sheet_name;payload.sheet_names=choice.table_refs;}
      }else if(data.sheet_context){payload.sheet_options??={};payload.sheet_options[data.sheet_context]={...payload.sheet_options[data.sheet_context],...choice};}
      else Object.assign(payload,choice);
      try{
        data=await request(`/api/workspaces/${owner}/imports/preview`,{
          ...payload,auto_fill_history:byId('import-auto-fill').checked,
          previous_preview:payload.previous_preview??replaceablePreviewId??undefined,
        },signal);
      }catch(error){
        if(error.status!==400||error.field==='invoice_month'||data.history_format_required||sourceChoice)throw error;
        data={...data,selected:choice.column_mapping,remember_columns:choice.remember_columns,error:error.message};
      }
    }
    if(session===previewSession&&serial===previewRequest)replaceablePreviewId=data.preview_id;
    return data;
  }
  function selectionKey(row) {
    const raw=row.raw||{};
    return JSON.stringify([row.kind,row.day,row.description,row.cents,row.account,row.destination,
      row.card_id,row.invoice_due,row.installments,row.planned_installment_count,row.planned,row.requires_reconciliation,
      raw.portador??raw.cartao,raw.parcela_inicial,raw.data_prevista,raw.data_conferencia,raw.id_externo,
      [...row.duplicates].sort()]);
  }
  function displayRecheckedPreview(updated, resetLine=null) {
    const selection = new Set([...byId('import-preview').querySelectorAll('tbody input[type=checkbox][data-line]:checked')]
      .map(check=>Number(check.dataset.line)));
    const before = displayedRows;
    const after=new Map(updated.rows.map(row=>[row.line,row]));
    // A reutilização de parcela é assinada para a prévia anterior.
    const cardLinksToReview=new Set(comparisonChoices.card_part_links.keys());
    const identity=row=>JSON.stringify([selectionKey(row),Object.entries(row.raw||{}).sort(([a],[b])=>a.localeCompare(b)),
      row.contact,row.classification,row.method,row.forecast_difference]);
    const sameBankLine=line=>{
      const original=before.get(line),next=after.get(line);
      return line!==resetLine&&selection.has(line)&&original&&next&&!next.errors.length&&!next.card_id&&
        !next.planned&&identity(original)===identity(next);
    };
    const retainedNew=[...forecastNewChoices].filter(line=>sameBankLine(line)&&after.get(line).possible_forecast);
    const retained=[];
    for(const [kind,label] of Object.entries(bankChoiceLabels)){
      for(const [line,choice] of comparisonChoices[kind]){
        if(sameBankLine(line))retained.push({kind,line,choice,label});
      }
    }
    clearComparisonChoices();
    for(const line of retainedNew)forecastNewChoices.add(line);
    for(const {kind,line,choice} of retained)comparisonChoices[kind].set(line,choice);
    displayPreview(updated);
    let duplicateConsentChanged=cardLinksToReview.size>0;
    for(const check of byId('import-preview').querySelectorAll('tbody input[type=checkbox][data-line]')){
      const line = Number(check.dataset.line), old = before.get(line), row = displayedRows.get(line);
      check.checked = selection.has(line)&&!check.disabled&&line!==resetLine&&before.has(line)&&!cardLinksToReview.has(line);
      if(row.rule_ignored)selectionToReview.delete(line);
      else if(selection.has(line)&&!check.checked)selectionToReview.add(line);
      if(check.checked&&row.duplicates.length&&selectionKey(old)!==selectionKey(row))duplicateConsentChanged=true;
    }
    if(duplicateConsentChanged)byId('import-allow-duplicates').checked=false;
    for(const line of selection)if(!displayedRows.has(line))selectionToReview.add(line);
    for(const {line,label} of retained)markComparisonLine(line,label,false);
    for(const line of retainedNew)markComparisonLine(line,forecastNewLabel,false);
    if(comparisonDialog.open&&comparisonRow){
      const replacement=after.get(comparisonRow.line);
      if(canCompare(replacement))void loadComparison(replacement);
      else closeComparison();
    }
  }
  async function recheckPreview(revision=editVersion, resetLine=null,createRule=null) {
    const prior=preview, owner=workspace, file=filePayload;
    const payload={...file,previous_preview:prior?.preview_id,corrections:[...corrections.values()]};
    if(createRule)payload.create_rule=createRule;
    const updated=await generatePreview(payload);
    if(workspace!==owner||filePayload!==file||preview!==prior)return null;
    if(revision!==editVersion||dialog.hidden){
      preview=updated;
      return null;
    }
    displayRecheckedPreview(updated,resetLine);
    updateCommitButton();
    return updated;
  }
  function updateInvoiceField(){
    const select=byId('import-account');
    const selected=catalog.accounts.find(account=>String(account.id)===select.value);
    renderInstitutionSelect(select,selected);
    const card=selected?.card_id??null;
    if(invoiceCard!==null&&invoiceCard!==card)byId('import-invoice-month').value='';
    invoiceCard=card;
    const cardRows=preview?.rows.filter(row=>row.card_id||row.raw?._entry_destination==='card');
    const cardProfile=profileSelector.querySelector('input:checked').value.startsWith('card-');
    const isCardImport=Boolean(card||cardRows?.length||cardProfile);
    const month=byId('import-invoice-month').value;
    byId('import-invoice-field').hidden=!isCardImport&&!month;
    const missingMonth=preview
      ? cardRows.some(row=>!row.raw?.mes_fatura&&row.kind!=='invoice_refund')
      : Boolean((card||cardProfile)&&!month);
    byId('import-invoice-warning').hidden=!missingMonth;
  }
  profileSelector.addEventListener('click',event=>{
    if(event.target.name!=='import_profile')return;
    explicitProfile=true;
    editVersion++;
    updateProfileDestination();
    invalidateImportSource();
  });
  byId('import-account').addEventListener('change',()=>{clearPreview();updateInvoiceField();});
  byId('import-invert-sign').addEventListener('change',clearPreview);
  byId('import-auto-fill').addEventListener('change',async()=>{
    const control=byId('import-auto-fill'),value=control.checked,owner=workspace;
    if(validationBusy||draftDirty||pendingAttempt){control.checked=!value;return;}
    control.disabled=true;validationBusy=true;updateCommitButton();
    try{
      localStorage.setItem('terakron.import.auto-fill:'+owner,String(value));
      if(preview&&filePayload)await recheckPreview();
    }catch(error){
      if(workspace===owner){control.checked=!value;try{localStorage.setItem('terakron.import.auto-fill:'+owner,String(!value));}catch{}showError(error.message);}
    }finally{control.disabled=false;validationBusy=false;updateCommitButton();}
  });

  byId('import-invoice-month').addEventListener('change',()=>{clearPreview();updateInvoiceField();});
  byId('import-card-purchases').addEventListener('click',()=>{if(workspace)void open(byId('card-select').value);});
  byId('import-statement').addEventListener('click',()=>{if(workspace)void open();});
  byId('import-template-download').addEventListener('click',()=>{
    const columns=["Data","Descrição","Tipo","Valor","Conta","Cartão","Titular","Status","Categoria","Subcategoria","Contato","Forma","Conta transferência","Venc. Fatura","ID Único"];
    const blob=new Blob(['\uFEFF'+columns.join(';')+'\r\n'],{type:'text/csv;charset=utf-8'}),url=URL.createObjectURL(blob),link=document.createElement('a');
    link.href=url;link.download='modelo-importacao-terakron.csv';link.hidden=true;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
  function fitImportPage(){if(dialog.hidden)return;const top=Math.max(0,dialog.getBoundingClientRect().top),height=Math.max(120,(window.visualViewport?.height||innerHeight)-top-8);dialog.style.height=height+'px';dialog.style.maxHeight=height+'px';}
  window.addEventListener('resize',fitImportPage);window.visualViewport?.addEventListener('resize',fitImportPage);
  const narrowImport=matchMedia('(max-width:900px)');
  const syncImportSummary=()=>{byId('import-summary-details').open=!narrowImport.matches;};
  narrowImport.addEventListener('change',syncImportSummary);
  syncImportSummary();
  function suspendImportPage(){
    if(validationBusy){byId('import-correction-message').textContent='Aguarde a conferência para voltar aos lançamentos.';return;}
    setupSuspended=!preview&&!pendingAttempt&&Boolean(byId('import-file').files?.length||byId('import-source').value||
      byId('import-account').value||byId('import-invoice-month').value||byId('import-invert-sign').checked||
      form.elements.import_profile.value!=='account-auto');
    dialog.hidden=true;catalogRefreshNeeded=Boolean(preview);document.body.classList.remove('import-active');
    if(location.hash==='#importacao')history.replaceState(null,'',location.pathname+location.search);
  }
  byId('import-back').addEventListener('click',suspendImportPage);
  function closeImportPage(){openGeneration++;setupSuspended=false;setupCard=null;dialog.hidden=true;document.body.classList.remove('import-active');draftDirty=false;clearPreview();resetSetup();closeCorrectionPanel();if(location.hash==='#importacao')history.replaceState(null,'',location.pathname+location.search);}
  function leaveImportPage(){
    if(draftDirty)suspendImportPage();
    else closeImportPage();
  }
  window.addEventListener('popstate',()=>{if(location.hash!=='#importacao'&&!dialog.hidden)leaveImportPage();});
  dialog.querySelector(':scope > .actions .cancel').addEventListener('click',()=>{
    if(pendingAttempt||sendingWorkspaces.has(workspace)){renderRecovery();return;}
    if(!preview){leaveImportPage();return;}
    clearPreview();
    showError();
    showMessage('');
    byId('import-commit-reason').textContent='';
    byId('import-file').focus();
  });
  for(const button of dialog.querySelectorAll('.close-dialog'))if(!button.closest('#import-correction-dialog'))button.addEventListener('click',leaveImportPage);
  function cancelCorrection(){
    if(!correctionDialog.open||validationBusy)return;
    draftDirty=false;clearTimeout(validationTimer);closeCorrectionPanel();updateCommitButton();
  }
  for(const button of correctionDialog.querySelectorAll('.import-editor-close'))button.addEventListener('click',cancelCorrection);
  correctionDialog.addEventListener('cancel',event=>{event.preventDefault();cancelCorrection();});
  byId('import-allow-duplicates').addEventListener('change',updateCommitButton);
  byId('import-confirm-card-limit').addEventListener('change',updateCommitButton);
  byId('import-filter').addEventListener('change',updateCommitButton);
  byId('import-search').addEventListener('input',updateCommitButton);
  importTable.querySelector('table').addEventListener('terakron:column-filter',updateCommitButton);
  byId('import-quick-create-save').addEventListener('click',()=>void saveQuickCreate());
  byId('import-quick-create-cancel').addEventListener('click',()=>byId('import-quick-create').close());
  byId('import-quick-create').addEventListener('close',()=>{const popup=byId('import-quick-create');if(popup.open)return;popup.hidden=true;quickCreateTarget=null;if(popup.returnFocus?.isConnected)popup.returnFocus.focus();else byId(({categoria:'correction-categoria',subcategoria:'correction-subcategoria',pessoa:'correction-pessoa'})[popup.returnTarget])?.focus();});
  byId('import-quick-create-name').addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();if(!byId('import-quick-create-save').disabled)void saveQuickCreate();}});
  byId('import-select-valid').addEventListener('click',()=>{
    if(!preview)return;const visibleLines=new Set([...importTable.querySelectorAll(visibleImportRows)].map(tr=>Number(tr.dataset.line)));
    const safe=new Set(preview.rows.filter(row=>visibleLines.has(row.line)&&isBulkSelectable(row)).map(row=>row.line));
    for(const check of byId('import-preview').querySelectorAll('tbody input[type=checkbox][data-line]')){
      const line=Number(check.dataset.line);
      if(safe.has(line)&&!check.disabled){check.checked=true;selectionToReview.delete(line);}
    }
    updateCommitButton();
  });
  byId('import-select-visible').addEventListener('change',event=>{
    if(!preview)return;
    const chosen=event.target.checked;
    const rows=new Map(preview.rows.map(row=>[row.line,row]));
    for(const check of importTable.querySelectorAll(visibleImportRows+' input[type=checkbox][data-line]')){
      const row=rows.get(Number(check.dataset.line));
      if(check.disabled||!isBulkSelectable(row))continue;
      selectionToReview.delete(row.line);
      if(chosen)check.checked=true;
      else resetComparisonLine(row,check);
    }
    updateCommitButton();
  });
  byId('import-clear-selection').addEventListener('click',()=>{
    if(!preview)return;
    selectionToReview.clear();
    const rows=new Map(preview.rows.map(row=>[row.line,row]));
    for(const check of byId('import-preview').querySelectorAll('tbody input[type=checkbox][data-line]')){
      resetComparisonLine(rows.get(Number(check.dataset.line)),check);
    }
    updateCommitButton();
  });
  function invalidateImportSource(){
    if(!pendingAttempt&&(preview||filePayload||previewingWorkspaces.has(workspace))){
      clearPreview();
      showError();
      showMessage('Gere uma nova prévia para o arquivo e a origem selecionados.');
    }
  }
  byId('import-file').addEventListener('change',event=>{
    const file=event.target.files?.[0];
    if(!byId('import-source').value||byId('import-source').value===autoSource){
      autoSource=file?.name.slice(0,80)||'';
      byId('import-source').value=autoSource;
    }
    invalidateImportSource();
  });
  byId('import-source').addEventListener('input',invalidateImportSource);
  byId('import-preview-button').addEventListener('click',async()=>{
    if(pendingAttempt)return renderRecovery();
    showError(); const file=byId('import-file').files?.[0]; if(!file)return showError('Escolha um arquivo CSV, Excel, OFX ou PDF compatível.');
    if(!file.size)return showError('O arquivo está vazio. Escolha um arquivo com lançamentos.');
    if(file.size>2*1024*1024)return showError('O arquivo deve ter até 2 MB.');
    const source=byId('import-source').value.trim();if(!source)return showError('Informe a identificação da origem.');
    const button=byId('import-preview-button');
    if(button.disabled||validationBusy||previewingWorkspaces.has(workspace))return;
    const owner=workspace,version=editVersion,controller=new AbortController();
    const current=()=>workspace===owner&&editVersion===version&&!controller.signal.aborted&&!dialog.hidden&&
      byId('import-file').files?.[0]===file&&byId('import-source').value.trim()===source;
    previewingWorkspaces.set(owner,controller);
    button.disabled=true;
    try {
      const bytes=new Uint8Array(await file.arrayBuffer());let binary='';for(let start=0;start<bytes.length;start+=8192)binary+=String.fromCharCode(...bytes.subarray(start,start+8192));const content=btoa(binary);
      if(!current())return;
      const payload={filename:file.name,content,source,default_account_id:byId('import-account').value?Number(byId('import-account').value):null,default_invoice_month:byId('import-invoice-month').value,invert_sign:byId('import-invert-sign').checked,include_forecast_hints:true};
      payload.import_profile=form.elements.import_profile.value;
      const data=await generatePreview(payload,controller.signal);
      if(!current())return;
      corrections.clear();
      clearComparisonChoices();
      filePayload=payload;
      if(comparisonDialog.open)closeComparison();
      displayPreview(data);
    } catch(error){if(current())showError(error.message);}
    finally{
      if(previewingWorkspaces.get(owner)===controller){
        previewingWorkspaces.delete(owner);
        if(workspace===owner)button.disabled=!!pendingAttempt;
      }
    }
  });
  function maskDate(input,event){
    if(event?.isComposing)return;
    const original=input.value;if(/^\d{4}-\d{2}-\d{2}$/.test(original))return;
    const digits=original.replace(/\D/g,'');if(digits.length>8||/[^\d/]/.test(original))return;
    const before=original.slice(0,input.selectionStart??original.length).replace(/\D/g,'').length;
    let value=digits.slice(0,2);if(digits.length>2)value+='/'+digits.slice(2,4);if(digits.length>4)value+='/'+digits.slice(4);
    if(value!==original){input.value=value;const caret=Math.min(value.length,before+(before>2?1:0)+(before>4?1:0));input.setSelectionRange(caret,caret);}
  }
  byId('import-correction-form').addEventListener('focusout',event=>{
    const input=event.target;
    if(!['correction-data','correction-data_prevista','correction-data_conferencia'].includes(input.id))return;
    if(/^\d{2}\/\d{2}\/\d{2}$/.test(input.value)){
      input.value=input.value.slice(0,6)+'20'+input.value.slice(6);
      input.dispatchEvent(new Event('change',{bubbles:true}));
    }
  });
  function sharedReviewOpen(){
    return byId('entry-form').classList.contains('entry-import-mode')||
      byId('purchase-dialog').open&&byId('purchase-form').dataset.mode==='import';
  }
  function scheduleValidation(){
    clearTimeout(validationTimer);
    if(sharedReviewOpen()||correctionDialog.open)return;
    validationTimer=setTimeout(()=>void validateCorrection(),550);
  }
  function datesComplete(){return !byId('import-correction-form').querySelector('[data-month-incomplete="true"]')&&['data','data_prevista','data_conferencia'].every(key=>{const value=byId('correction-'+key)?.value.trim()||'';return !value||/^\d{2}\/\d{2}\/(?:\d{4}|\d{2})$/.test(value)||/^\d{4}-\d{2}-\d{2}$/.test(value);});}
  for(const event of ['input','change'])byId('import-correction-form').addEventListener(event,e=>{
    if(e.isComposing)return;
    if(!e.target.closest('#import-correction-fields')&&e.target.id!=='import-correction-absolute')return;
    if(['correction-data','correction-data_prevista','correction-data_conferencia'].includes(e.target.id))maskDate(e.target,e);
    if(e.target.id==='correction-valor'){
      const negative=e.target.value.trim().startsWith('-');
      byId('import-correction-absolute-field').hidden=!negative;
      if(!negative)byId('import-correction-absolute').checked=false;
    }
    const value=e.target.type==='checkbox'?e.target.checked:e.target.value;if(controlSnapshot.get(e.target.id)===value)return;controlSnapshot.set(e.target.id,value);
    editVersion++;clearTimeout(validationTimer);draftDirty=true;updateCommitButton();byId('import-correction-message').textContent='Alterações ainda não conferidas.';
    if(datesComplete()&&['correction-data','correction-data_prevista','correction-data_conferencia','correction-mes_fatura','correction-estado','correction-kind','correction-conta'].includes(e.target.id))scheduleValidation();
  });
  const catalogResources=['accounts','categories','contacts','cards','methods'];
  let catalogRequest=0;
  const appliedCatalog=new Map();
  function updateCatalogResource(resource,items,serial){
    if(serial<(appliedCatalog.get(resource)??0))return;
    catalog[resource]=resource==='contacts'||resource==='methods'?items:items.filter(item=>
      resource==='categories'?!item.unavailable:item.active);
    appliedCatalog.set(resource,serial);
  }
  async function refreshImportCatalog(owner,generation=openGeneration){
    const serial=++catalogRequest;
    const current=()=>workspace===owner&&openGeneration===generation;
    let lists;
    try{
      lists=await Promise.all(catalogResources.map(name=>request(`/api/workspaces/${owner}/${name==='methods'?'payment-methods':name}`)));
    }catch(error){
      if(!current())return false;
      if(catalogResources.every(resource=>serial<(appliedCatalog.get(resource)??0)))return true;
      throw error;
    }
    if(!current())return false;
    catalogResources.forEach((resource,index)=>updateCatalogResource(resource,lists[index],serial));
    fillSuggestionList('import-accounts-list',catalog.accounts.map(account=>account.name));
    fillSuggestionList('import-cards-list',catalog.cards.map(card=>card.name));
    fillSuggestionList('import-contacts-list',catalog.contacts.filter(contact=>!contact.archived).map(contact=>contact.name));
    return true;
  }
  let remoteCatalogPending=false,remoteCatalogLoading=false;
  async function refreshCatalogFromAnotherTab(){
    if(remoteCatalogLoading||!remoteCatalogPending||!workspace||dialog.hidden||pendingAttempt)return;
    const owner=workspace,generation=openGeneration;
    remoteCatalogLoading=true;
    try{
      while(remoteCatalogPending&&workspace===owner&&generation===openGeneration&&!dialog.hidden&&!pendingAttempt){
        remoteCatalogPending=false;
        if(!await refreshImportCatalog(owner)||generation!==openGeneration||dialog.hidden)break;
        updateProfileDestination(true);
        if(editingLine===null)continue;
        const kind=byId('correction-kind');
        if(!kind)continue;
        renderCorrectionCategoryLists(kind.value);
        for(const key of ['categoria','cartao']){
          byId('correction-'+key)?.dispatchEvent(new Event('terakron:refresh-import-options'));
        }
        importTable.querySelector('select.import-cell-field')?.dispatchEvent(new Event('terakron:refresh-import-options'));
        if(byId('entry-dialog').open&&sharedReviewOpen()){
          const destination=byId('entry-form').elements.destination_id;
          const previous=destination.selectedOptions[0];
          destination.replaceChildren(new Option('Selecione a conta de destino',''),...catalog.accounts
            .filter(account=>!account.card_id).map(account=>new Option(account.name,String(account.id))));
          if(previous?.value&&![...destination.options].some(option=>option.value===previous.value))destination.add(previous);
          destination.value=previous?.value||'';
        }
      }
    }catch{
      if(workspace===owner&&generation===openGeneration)remoteCatalogPending=true;
    }finally{
      remoteCatalogLoading=false;
      if(workspace!==owner||generation!==openGeneration)void refreshCatalogFromAnotherTab();
    }
  }
  window.addEventListener('storage',event=>{
    if(!workspace)return;
    if(event.key===recoveryKey()){
      loadPending();
      return;
    }
    if(event.key!==catalogTabKey+workspace||!event.newValue)return;
    remoteCatalogPending=true;
    void refreshCatalogFromAnotherTab();
  });
  document.addEventListener('visibilitychange',()=>{
    if(!document.hidden)void refreshCatalogFromAnotherTab();
  });
  async function validateCorrection(inlineKey=null){
    clearTimeout(validationTimer);if(validationBusy){validationQueued=true;return;}
    if(pendingAttempt||!preview||!filePayload)return;
    const owner=workspace,prior=preview,file=filePayload,line=editingLine,version=editVersion;
    const row=prior.rows.find(item=>item.line===line);
    if(!row)return;validationBusy=true;validationQueued=false;draftDirty=true;updateCommitButton();
    const validation=++validationGeneration;
    const previous=corrections.get(line);
    const patch={line,values:{...(previous?.values||{})},absolute_value:byId('import-correction-absolute').checked};
    if(inlineKey==='descricao'||byId('correction-descricao').value!==String(row.raw?.descricao??'')){
      patch.values.descricao=byId('correction-descricao').value;
      delete patch.values.aceite_descricao;
    }
    const classification=['categoria','subcategoria'];
    if(classification.some(key=>byId('correction-'+key).value!==String(row.raw?.[key]??''))){
      for(const key of classification)patch.values[key]=byId('correction-'+key).value;
      delete patch.values.aceite_categoria;
    }
    if(previous?.absolute_value&&!patch.absolute_value){
      // Carry forward the magnitude already reviewed on the preceding preview.
      patch.values.valor=byId('correction-valor').value;
    }
    for(const [key] of correctionFields){
      if(classification.includes(key))continue;
      const field=key==='tipo'?byId('correction-kind'):byId(`correction-${key}`),value=field.value;
      if(key==='estado'){Object.assign(patch.values,correctionStatusPatch(row.raw||{},value));continue;}
      if(key==='cartao'&&(field.dataset.memberSelected||row.raw?.portador!==undefined)){
        patch.values.portador=value;
        continue;
      }
      if(key==='valor'){
        const normalized=canonicalReviewMoney(value);
        if(normalized!==canonicalReviewMoney(row.raw?.valor)||previous?.absolute_value)patch.values.valor=normalized;
        continue;
      }
      const dateField=['data','data_prevista','data_conferencia'].includes(key);
      if(dateField?canonicalDate(value)!==canonicalDate(row.raw?.[key]):value!==String(row.raw?.[key]??''))patch.values[key]=value;
    }
    if(byId('correction-estado').value==='previsto'){
      const primary=canonicalDate(byId('correction-data').value);
      const secondary=canonicalDate(byId('correction-data_prevista').value);
      const changedPrimary=primary!==canonicalDate(row.raw?.data);
      const changedSecondary=secondary!==canonicalDate(row.raw?.data_prevista);
      if(secondary&&primary!==secondary&&!(changedPrimary&&changedSecondary)){
        if(changedPrimary){
          patch.values.data_prevista=primary;
        }else if(changedSecondary||(correctionStatus(row.raw||{})==='confirmado'&&secondary)){
          patch.values.data=secondary;
        }
      }
    }
    const submittedCorrections=new Map(corrections).set(line,patch);
    const focus=document.activeElement?.id,start=document.activeElement?.selectionStart,end=document.activeElement?.selectionEnd,scroll=byId('import-correction-dialog').scrollTop;
    byId('import-correction-apply').disabled=true;
    try{
      if(catalogRefreshNeeded){
        catalogRefreshNeeded=false;
        try { await refreshImportCatalog(owner); }
        catch(error){
          if(workspace===owner&&filePayload===file)catalogRefreshNeeded=true;
          throw error;
        }
      }
      if(workspace!==owner||preview!==prior||filePayload!==file||dialog.hidden)return;
      const updated=await generatePreview({...file,previous_preview:prior.preview_id,corrections:[...submittedCorrections.values()]});
      if(workspace!==owner||preview!==prior||filePayload!==file||dialog.hidden)return;
      corrections.set(line,patch);
      if(editVersion!==version||editingLine!==line){
        // Keep the current input, but compare it to the rows accepted by this preview ID.
        preview=updated;
        validationQueued=true;
        return;
      }
      draftDirty=false;displayRecheckedPreview(updated);
      const rowsByLine=new Map(updated.rows.map(item=>[item.line,item]));
      const checked=rowsByLine.get(line);
      if(sharedReviewOpen()){
        showCorrectionDiagnostics(checked);
        highlightImportErrors(checked);
      }else openCorrection(checked,false);
      byId('import-correction-message').textContent=checked.errors.length?'A conferência foi atualizada. Revise os campos indicados.':checked.duplicates.length?'Linha conferida: revise a possível duplicata antes de importar.':'Alterações conferidas.';
      if(inlineKey){
        byId('import-preview').querySelector(`tr[data-line="${line}"] td[data-import-field="${inlineKey}"] .import-cell-edit`)?.focus({preventScroll:true});
      }else if(focus&&byId(focus)){byId(focus).focus({preventScroll:true});if(typeof start==='number'&&byId(focus).type==='text')byId(focus).setSelectionRange(start,end);}
      byId('import-correction-dialog').scrollTop=scroll;fitImportPage();
      return !checked.errors.length;
    }catch(error){
      if(workspace===owner&&preview===prior&&filePayload===file&&!dialog.hidden){
        if(editVersion!==version||editingLine!==line){
          validationQueued=true;
        }else{
          draftDirty=true;
          byId('import-correction-message').textContent=error.message;
        }
      }
    }
    finally{
      if(validation===validationGeneration){
        validationBusy=false;byId('import-correction-apply').disabled=false;updateCommitButton();
        if(validationQueued&&workspace===owner&&!dialog.hidden&&datesComplete())scheduleValidation();
      }
    }
  }
  byId('import-correction-form').addEventListener('submit',async event=>{
    event.preventDefault();
    if(await validateCorrection()){
      closeCorrectionPanel();
      updateCommitButton();
    }
  });
  let catalogReloading=false;
  async function refreshOpenPreview(){
    if(catalogReloading)return;
    const owner=workspace, file=filePayload;
    catalogReloading=true;
    try{
      while(catalogRefreshNeeded&&!dialog.hidden&&!paymentDialog.open&&workspace===owner&&filePayload===file&&editingLine===null){
        const version=editVersion;
        catalogRefreshNeeded=false;
        await refreshImportCatalog(owner);
        if(workspace!==owner||filePayload!==file||dialog.hidden)return;
        if(version!==editVersion)continue;
        const result=await recheckPreview(version);
        if(!result)continue;
        draftDirty=false;
        updateCommitButton();
      }
    }catch(error){
      if(workspace===owner&&filePayload===file){catalogRefreshNeeded=true;showError(error.message);}
    }finally{
      catalogReloading=false;
      const pending=pendingPaymentReview;
      pendingPaymentReview=null;
      if(pending&&workspace===pending.owner&&filePayload===pending.file&&!dialog.hidden){
        const row=displayedRows.get(pending.line);
        if(row?.payment)openPaymentReview(row);
      }
    }
  }
  function handleCatalogChange(event){
    if(event?.detail?.preserveImportPreview)return;
    if(!preview||!filePayload||pendingAttempt)return;
    catalogRefreshNeeded=true;
    if(dialog.hidden||paymentDialog.open)return;
    editVersion++;
    draftDirty=true;
    updateCommitButton();
    if(editingLine!==null){if(datesComplete())scheduleValidation();}
    else void refreshOpenPreview();
  }
  for(const name of ['terakron:refresh','terakron:catalog-changed'])window.addEventListener(name,handleCatalogChange);
  async function restoreOriginalLine(){
    if(!preview||editingLine===null||validationBusy||pendingAttempt)return false;
    const owner=workspace, prior=preview, line=editingLine, old=corrections.get(line);
    const validation=++validationGeneration;
    clearTimeout(validationTimer);
    validationBusy=true;
    validationQueued=false;
    const reset=byId('import-correction-reset'), apply=byId('import-correction-apply');
    reset.disabled=true;
    apply.disabled=true;
    draftDirty=true;
    corrections.delete(line);
    updateCommitButton();
    try{
      if(await recheckPreview(editVersion,line)){
        draftDirty=false;
        closeCorrectionPanel();
        return true;
      }
    }catch(error){
      if(workspace===owner&&preview===prior){
        if(old)corrections.set(line,old);
        byId('import-correction-message').textContent=error.message;
      }
    }finally{
      if(validation===validationGeneration){
        validationBusy=false;
        reset.disabled=false;
        apply.disabled=false;
        updateCommitButton();
        if(validationQueued&&workspace===owner&&!dialog.hidden&&datesComplete())scheduleValidation();
      }
    }
    return false;
  }
  byId('import-correction-reset').addEventListener('click',()=>void restoreOriginalLine());
  function selectedCommit(){
    if(!preview||dialog.hidden)return null;
    updateCommitButton();
    if(byId('import-commit-button').disabled)return null;
    const lines=[...byId('import-preview').querySelectorAll('tbody input[type=checkbox][data-line]:checked')].map(n=>Number(n.dataset.line));
    const selected=new Set(lines);
    const chosen=key=>[...comparisonChoices[key].values()].filter(choice=>selected.has(choice.line));
    const conferences=chosen('conference_choices');
    return {preview_id:preview.preview_id,lines,allow_duplicates:byId('import-allow-duplicates').checked,
      confirm_card_limit:byId('import-confirm-card-limit').checked,existing_links:chosen('existing_links'),
      planning_realizations:chosen('planning_realizations'),conference_choices:conferences,confirm_reconciliation:conferences.length>0,
      card_part_links:chosen('card_part_links'),forecast_new_lines:[...forecastNewChoices].filter(line=>selected.has(line))};
  }
  byId('import-commit-button').addEventListener('click',()=>{
    if(pendingAttempt||sendingWorkspaces.has(workspace))return renderRecovery();
    const body=selectedCommit();
    if(!body)return;
    const owner=workspace,session=previewSession;
    const onBusy=()=>{
      if(workspace!==owner||previewSession!==session)return;
      loadPending();
      if(pendingAttempt)renderRecovery('Já há uma importação em andamento ou aguardando conferência.');
      else showError('Aguarde a importação da outra aba antes de tentar novamente.');
    };
    void withPendingLock(owner,()=>sendSelectedImport(owner,session,body),onBusy).catch(onBusy);
  });
  async function sendSelectedImport(owner,session,body){
    const current=()=>workspace===owner&&previewSession===session;
    if(!current())return;
    showError();
    const {preview_id:id,lines}=body;
    const base=`/api/workspaces/${owner}/imports`,selection=JSON.stringify(body);
    if(!savePending(owner,id,lines.length,()=>JSON.stringify(selectedCommit())===selection)){
      if(current()){
        loadPending();
        if(!pendingAttempt){
          const changed=JSON.stringify(selectedCommit())!==selection;
          showError(changed?'A seleção mudou. Confira as linhas antes de confirmar novamente.':'Não foi possível guardar a confirmação neste navegador. Nenhum lançamento foi enviado.');
        }
      }
      return;
    }
    sendingWorkspaces.add(owner);
    renderRecovery();
    let commitAcknowledged=false;
    try {
      const result=await request(`${base}/commit`,body);
      commitAcknowledged=true;
      if(!current())return;
      const verified=await request(`${base}/result?preview_id=${encodeURIComponent(id)}`);
      if(result.batch_id!==id||verified.batch_id!==id||result.count!==lines.length||verified.count!==lines.length)throw new Error('O lote foi enviado, mas a conferência do resultado divergiu. Confira o extrato antes de tentar novamente.');
      if(current()&&pendingAttempt?.preview_id===id)importSucceeded(verified);
    } catch(error) {
      if(current()&&pendingAttempt?.preview_id===id){showError(error.message);if(!commitAcknowledged&&[400,413,422,429].includes(error.status)){removePending();showError(error.message);}else await checkPending();}
    } finally {
      sendingWorkspaces.delete(owner);
      if(current()){renderRecovery();updateCommitButton();}
    }

  }
  function paymentCurrent(review){
    return paymentDialog.open&&paymentReview===review&&workspace===review.owner&&preview===review.preview;
  }

  function renderPaymentReview(review, quote){
    review.quote=quote;
    const bank=byId('import-payment-bank');
    const confirm=byId('import-payment-confirm');
    const detail=byId('import-payment-detail');
    const editable=quote.mode==='choose'||quote.mode==='new';
    byId('import-payment-bank-field').hidden=!editable;
    bank.replaceChildren(new Option('Selecione',''),...(quote.accounts||[]).map(account=>new Option(account.name,account.id)));
    bank.value=quote.source_id??'';
    byId('import-payment-negative-field').hidden=!quote.negative;
    byId('import-payment-negative').checked=false;
    confirm.hidden=!['link','new'].includes(quote.mode);
    confirm.disabled=Boolean(quote.negative);
    confirm.textContent=quote.mode==='link'?'Vincular débito existente':'Confirmar novo pagamento';
    const remaining=quote.remaining===0?'Fatura paga.':quote.remaining>0?'Saldo restante '+money.format(quote.remaining/100)+'.':'';
    if(quote.mode==='registered')detail.textContent='Pagamento já registrado. '+remaining;
    else if(quote.mode==='pending')detail.textContent=quote.message;
    else if(quote.mode==='choose')detail.textContent='Selecione a conta em que o débito ocorreu.';
    else if(quote.mode==='link'){
      const name=quote.accounts.find(account=>account.id===quote.source_id)?.name||'';
      detail.textContent='Débito encontrado em '+name+' · '+quote.description+'. Após o vínculo, '+remaining.toLowerCase();
    }else detail.textContent='Será registrado um débito na conta escolhida. '+remaining;
  }

  async function loadPaymentReview(review, source){
    review.controller?.abort();
    const controller=review.controller=new AbortController();
    const current=()=>paymentCurrent(review)&&review.controller===controller;
    const confirm=byId('import-payment-confirm');
    const bank=byId('import-payment-bank');
    const detail=byId('import-payment-detail');
    review.quote=null;
    bank.disabled=confirm.disabled=true;
    detail.textContent='Conferindo a fatura e o extrato…';
    try{
      const quote=await request(review.path+'/payment-preview',{...review.payload,...(source?{source_id:source}:{})},controller.signal);
      if(current()){
        renderPaymentReview(review,quote);
        return quote;
      }
    }catch(error){
      if(current())detail.textContent=error.message;
    }finally{
      if(current()){
        review.controller=null;
        bank.disabled=false;
      }
    }
  }

  function openPaymentReview(row){
    if(!preview||pendingAttempt||paymentDialog.open)return;
    if(catalogReloading){
      pendingPaymentReview={owner:workspace,file:filePayload,line:row.line};
      return;
    }
    const owner=workspace, snapshot=preview;
    const review={owner,session:previewSession,preview:snapshot,path:`/api/workspaces/${owner}/imports`,
      payload:{preview_id:snapshot.preview_id,line:row.line}};
    paymentReview?.controller?.abort();
    paymentReview=review;
    const payment=row.payment;
    byId('import-payment-summary').textContent=displayDate(payment.day)+' · '+money.format(payment.cents/100)+
      ' · Fatura '+payment.month.split('-').reverse().join('/');
    byId('import-payment-bank-field').hidden=true;
    byId('import-payment-negative-field').hidden=true;
    byId('import-payment-negative').disabled=false;
    byId('import-payment-confirm').hidden=true;
    paymentDialog.showModal();
    void loadPaymentReview(review);
  }
  byId('import-payment-close').addEventListener('click',()=>paymentDialog.close());
  paymentDialog.addEventListener('close',()=>{
    if(paymentDialog.open)return;
    paymentReview?.controller?.abort();
    paymentReview=null;
    if(catalogRefreshNeeded)handleCatalogChange();
  });
  byId('import-payment-bank').addEventListener('change',event=>{
    if(paymentReview)void loadPaymentReview(paymentReview,Number(event.target.value));
  });
  byId('import-payment-negative').addEventListener('change',event=>{
    byId('import-payment-confirm').disabled=!paymentReview?.quote||paymentReview.saving||!event.target.checked;
  });
  byId('import-payment-confirm').addEventListener('click',async()=>{
    const review=paymentReview;
    const quote=review?.quote;
    const confirm=byId('import-payment-confirm');
    const negative=byId('import-payment-negative');
    if(!quote?.signature||review.saving||confirm.disabled)return;
    review.saving=true;
    confirm.disabled=true;
    byId('import-payment-bank').disabled=true;
    negative.disabled=true;
    let saved=false;
    try{
      await request(review.path+'/payment',{...review.payload,source_id:quote.source_id,signature:quote.signature,
        confirm_bank_negative:negative.checked});
      saved=true;
      if(paymentCurrent(review))await loadPaymentReview(review);
    }catch(error){
      if(paymentCurrent(review)){
        // Consult the stored outcome before allowing another confirmation.
        const checked=await loadPaymentReview(review,quote.source_id);
        saved=checked?.mode==='registered';
        if(paymentCurrent(review)&&!saved)byId('import-payment-detail').textContent=error.message;
      }
    }finally{
      review.saving=false;
      if(paymentCurrent(review))negative.disabled=false;
      if(saved&&workspace===review.owner&&previewSession===review.session){
        markLedgerBalancesChanged(review.owner);
        window.dispatchEvent(new CustomEvent('terakron:refresh',{detail:{preserveImportPreview:true}}));
        if(preview===review.preview&&preview.rows.some(row=>!row.payment&&!row.errors.length))handleCatalogChange();
      }
    }
  });

  function canCompare(row){
    return row&&!row.errors.length&&!row.planned&&(!row.card_id||row.card_part_comparable);
  }
  function openComparison(row){
    if(!preview||comparisonBusy)return;
    byId('import-comparison-title').textContent=`Comparar linha ${row.line}`;
    byId('import-comparison-proof').value=row.day||'';byId('import-comparison-proof').max=currentFinanceDay();
    byId('import-comparison-window').value='3';
    comparisonDialog.showModal();
    void loadComparison(row);
  }
  async function loadComparison(row){
    const current=++comparisonGeneration;
    comparisonRequest?.abort();
    const requestController=new AbortController();
    comparisonRequest=requestController;
    const windowDays=Number(byId('import-comparison-window').value);
    comparisonRow=row;
    const card=Boolean(row.card_part_comparable);
    byId('import-comparison-window').closest('.field-row').hidden=card;
    byId('import-comparison-help').textContent=card
      ?'Confira a previsão da mesma parcela e fatura. A escolha só será aplicada ao importar os selecionados.'
      :'A comparação só consulta possibilidades. Escolha manualmente uma ação; nada será vinculado ou conciliado até confirmar o lote.';
    byId('import-comparison-message').textContent='Comparando possíveis correspondências…';
    byId('import-comparison-list').replaceChildren();comparisonBusy=true;
    try{
      const report=await request(`/api/workspaces/${workspace}/imports/candidates`,{preview_id:preview.preview_id,line:row.line,window_days:windowDays},requestController.signal);
      if(current!==comparisonGeneration||comparisonRow!==row)return;
      if(report.scope==='card_part'){
        renderCardComparison(report);
        return;
      }
      byId('import-comparison-message').textContent=report.candidates.length
        ?`${report.candidates.length} possibilidade(s). Confira os dados; nenhuma será escolhida automaticamente.${report.more?' Há mais resultados; reduza a janela.':''}`
        :'Nenhuma correspondência nesta janela.';
      renderComparison(report);
    }catch(error){if(current===comparisonGeneration)byId('import-comparison-message').textContent=error.message;}
    finally{if(current===comparisonGeneration){comparisonBusy=false;comparisonRequest=null;}}
  }
  function renderCardComparison(report){
    const message=byId('import-comparison-message'),host=byId('import-comparison-list');
    const [item]=report.candidates;
    if(!item){
      message.textContent=report.ambiguous?'Há mais de uma previsão compatível. Nenhuma pode ser reaproveitada nesta comparação.':'Nenhuma previsão correspondente nesta fatura.';
      return;
    }
    message.textContent='Previsão encontrada';
    const title=document.createElement('p');title.textContent=`${item.description} · ${item.account}`;
    const bill=document.createElement('p');bill.textContent=`Compra em ${displayDate(item.day)} · Fatura em ${displayDate(item.invoice_due)} · `;
    const amount=document.createElement('span');amount.className='negative';amount.textContent=money.format(-item.cents/100);bill.append(amount);
    const note=document.createElement('p');note.textContent='Ao confirmar o lote, a previsão passa a realizada na mesma fatura. As outras parcelas permanecem como estão.';
    const actions=document.createElement('div');actions.className='actions';
    for(const [label,useForecast] of [['Manter como novo',false],['Reaproveitar previsão',true]]){
      const button=document.createElement('button');button.type='button';button.textContent=label;
      if(useForecast)button.className='primary';
      button.addEventListener('click',()=>chooseCardComparison(useForecast?item:null));actions.append(button);
    }
    host.append(title,bill,note,actions);
  }
  function chooseCardComparison(item){
    if(!comparisonRow||!preview?.rows.includes(comparisonRow)||draftDirty||validationBusy)return;
    const line=comparisonRow.line;
    if(item&&[...comparisonChoices.card_part_links.values()].some(saved=>saved.line!==line&&saved.reference===item.reference)){
      byId('import-comparison-message').textContent='Esta previsão já foi escolhida para outra linha do lote.';return;
    }
    discardComparisonChoice(line);
    if(item)comparisonChoices.card_part_links.set(line,{line,reference:item.reference,signature:item.signature});
    else byId('import-allow-duplicates').checked=false;
    markComparisonLine(line,item?'Reaproveitar previsão · pendente do lote':'Criar outro lançamento · confirme a possível duplicata');
    closeComparison();
  }
  function renderComparison(report){
    const host=byId('import-comparison-list');host.replaceChildren();
    if(report.candidates?.length){
    const table=document.createElement('table');table.innerHTML='<thead><tr><th>Data</th><th>Registro</th><th>Descrição</th><th>Conta(s)</th><th>Valor</th><th>Coincidências e ações</th></tr></thead>';
    const body=document.createElement('tbody');
    for(const item of report.candidates){
      const tr=document.createElement('tr'),values=[displayDate(item.day),item.status==='planned'?'Previsão':item.already_reconciled?'Realizado · conciliado':'Realizado',item.description,item.account+(item.destination?` → ${item.destination}`:'')];
      for(const value of values){const td=document.createElement('td');td.textContent=String(value);tr.append(td);}
      const amount=document.createElement('td'),sign=comparisonRow.kind==='income'?1:-1;
      if(sign<0)amount.className='negative';
      if(item.amount_difference_cents){
        const planned=document.createElement('div'),effective=document.createElement('div');
        planned.textContent='Previsto '+money.format(sign*item.cents/100);
        effective.textContent='No extrato '+money.format(sign*item.actual_cents/100);
        amount.append(planned,effective);
      }else amount.textContent=money.format(sign*item.cents/100);
      tr.append(amount);
      const actions=document.createElement('td');actions.textContent=item.reasons.join(' · ');
      if(!comparisonRow.requires_reconciliation){
        const action=document.createElement('button');action.type='button';action.className='secondary';action.textContent=item.status==='planned'?'Realizar esta previsão':'Usar realizado existente';
        action.addEventListener('click',()=>chooseComparison(item,false));actions.append(document.createElement('br'),action);
      }
      const reconcile=document.createElement('button');reconcile.type='button';reconcile.className='secondary';reconcile.textContent=item.status==='planned'?'Realizar e conciliar':item.already_reconciled?'Vincular e manter conciliação':'Vincular e conciliar';
      reconcile.addEventListener('click',()=>chooseComparison(item,true));actions.append(document.createElement('br'),reconcile);tr.append(actions);body.append(tr);
    }
    table.append(body);host.append(table);
    }
    if(comparisonRow.possible_forecast&&!comparisonRow.requires_reconciliation){
      const add=document.createElement('button');add.type='button';add.textContent='Importar como novo';
      add.addEventListener('click',()=>{
        if(!comparisonRow||!preview?.rows.includes(comparisonRow)||draftDirty||validationBusy)return;
        const line=comparisonRow.line;
        discardComparisonChoice(line);forecastNewChoices.add(line);
        markComparisonLine(line,forecastNewLabel);
        closeComparison();
      });
      host.append(add);
    }
  }
  function chooseComparison(item,conference){
    if(!comparisonRow||!preview?.rows.includes(comparisonRow)||draftDirty||validationBusy)return;
    const line=comparisonRow.line,windowDays=Number(byId('import-comparison-window').value);
    const choice={line,reference:item.reference,signature:item.signature,window_days:windowDays};
    if(Object.values(comparisonChoices).some(values=>[...values.values()].some(saved=>saved.line!==line&&saved.reference===item.reference))){
      byId('import-comparison-message').textContent='Este registro já foi escolhido para outra linha do lote.';return;
    }
    if(conference){
      const proof=item.already_reconciled?item.reconciled_day:byId('import-comparison-proof').value,actual=item.status==='planned'?comparisonRow.day:item.day;
      if(!/^\d{4}-\d{2}-\d{2}$/.test(proof)||proof>currentFinanceDay()||proof<actual){byId('import-comparison-message').textContent='Informe uma data de conferência entre a realização e hoje.';return;}
      discardComparisonChoice(line);
      comparisonChoices.conference_choices.set(line,{...choice,checked:true,reconciled_day:proof});
    }else{
      discardComparisonChoice(line);
      if(item.status==='planned')comparisonChoices.planning_realizations.set(line,choice);
      else comparisonChoices.existing_links.set(line,choice);
    }
    markComparisonLine(line,bankChoiceLabels[conference?'conference_choices':item.status==='planned'?'planning_realizations':'existing_links']);
    byId('import-comparison-message').textContent=conference
      ?'Conferência escolhida. A linha só será conciliada ao confirmar o lote.'
      :item.status==='planned'?'Previsão escolhida. Será realizada uma única vez ao confirmar o lote.'
      :'Realizado escolhido. O movimento existente será preservado ao confirmar o lote.';
    if(comparisonRow.possible_forecast)closeComparison();
  }
  function markComparisonLine(line,description,update=true){
    selectionToReview.delete(line);
    const checkbox=[...byId('import-preview').querySelectorAll('tbody input[type=checkbox][data-line]')].find(node=>Number(node.dataset.line)===line);
    if(checkbox){checkbox.disabled=false;checkbox.checked=true;}
    if(checkbox){const cell=checkbox.closest('tr')?.lastElementChild;cell?.querySelector('[data-comparison-choice]')?.remove();
      if(cell){const details=document.createElement('span');details.dataset.comparisonChoice=String(line);
        const note=document.createElement('small');note.className='panel-note';
        note.textContent=description;
        const undo=document.createElement('button');undo.type='button';undo.className='icon';undo.textContent='×';undo.title=`Remover escolha da linha ${line}`;undo.setAttribute('aria-label',undo.title);
        undo.addEventListener('click',()=>{resetComparisonLine(preview.rows.find(row=>row.line===line),checkbox);updateCommitButton();});
        details.append(document.createElement('br'),note,undo);cell.append(details);
      }
    }
    if(update)updateCommitButton();
  }
  function clearComparisonRequest(){
    comparisonGeneration++;
    comparisonRequest?.abort();
    comparisonRequest=null;
    comparisonBusy=false;
    comparisonRow=null;
  }
  function closeComparison(){clearComparisonRequest();comparisonDialog.close();}
  function resetComparisonLine(row,checkbox){
    discardComparisonChoice(row.line);
    checkbox.checked=false;
    checkbox.disabled=Boolean(row.rule_ignored||row.errors.length||row.requires_reconciliation||forecastPending(row));
    checkbox.closest('tr')?.querySelector('[data-comparison-choice]')?.remove();
  }
  for(const id of ['import-comparison-close','import-comparison-done'])byId(id).addEventListener('click',closeComparison);
  comparisonDialog.addEventListener('cancel',clearComparisonRequest);
  byId('import-comparison-window').addEventListener('change',()=>{
    if(comparisonRow&&preview)void loadComparison(comparisonRow);
  });
  byId('import-comparison-unselect').addEventListener('click',()=>{
    if(!comparisonRow)return;const line=comparisonRow.line;
    const checkbox=[...byId('import-preview').querySelectorAll('tbody input[type=checkbox][data-line]')].find(node=>Number(node.dataset.line)===line);
    if(checkbox)resetComparisonLine(comparisonRow,checkbox);
    updateCommitButton();closeComparison();
  });
  // Os cadastros de regras também abrem fora da página de importação.
  document.body.append(ruleDialog,ruleCreate,rulesDialog,columnDialog);
  byId('import-use-rules').addEventListener('change',async()=>{
    const control=byId('import-use-rules'),owner=workspace,value=control.checked;
    if(validationBusy||draftDirty||pendingAttempt){control.checked=!value;return;}
    const expanded=[];
    for(let parent=control.parentElement;parent;parent=parent.parentElement){if(parent.tagName==='DETAILS'&&parent.open)expanded.push(parent);}
    let saved=false;
    control.disabled=true;validationBusy=true;updateCommitButton();
    try{
      await request(`/api/workspaces/${owner}/imports/rule-settings`,{enabled:value});
      saved=true;
      if(workspace!==owner)return;
      byId('import-rules-status').textContent=value?'Regras ativadas.':'Regras desativadas para suas importações neste espaço.';
      if(preview&&filePayload)await recheckPreview();
      if(workspace===owner&&!dialog.hidden)for(const section of expanded)section.open=true;
    }catch(error){if(workspace===owner){if(!saved)control.checked=!value;showError(error.message);}}
    finally{if(workspace===owner){control.disabled=false;validationBusy=false;updateCommitButton();}}
  });
  byId('import-ai').addEventListener('change',async()=>{
    const control=byId('import-ai'),owner=workspace,value=control.checked;
    let saved=false;
    control.disabled=true;
    try{
      await request(`/api/workspaces/${owner}/imports/ai-settings`,{enabled:value});
      saved=true;
      if(workspace!==owner)return;
      byId('import-ai-status').textContent=value?'IA ativada.':'Modo normal · IA desativada.';
      window.dispatchEvent(new CustomEvent('terakron:ai-setting-changed',{detail:{workspace:owner,enabled:value}}));
      if(preview&&filePayload)await recheckPreview();
    }catch(error){if(workspace===owner){if(!saved)control.checked=!value;showError(error.message);}}
    finally{if(workspace===owner)control.disabled=false;}
  });
  const onImportWorkspace=event=>{
    const next=event.detail.workspace;
    if(workspace!==next){
      rulesGeneration++;
      if(rulesDialog.open)rulesDialog.close();
      byId('import-rules-list').replaceChildren();byId('import-rules-message').textContent='';
      previewSession++;replaceablePreviewId=null;remoteCatalogPending=false;
      if(workspace){
        closeImportPage();showError();showMessage('');
        byId('import-correction-form').reset();
        for(const id of ['import-quick-create-name','import-comparison-proof'])byId(id).value='';
        for(const id of ['import-summary-data','import-summary-line','import-comparison-list','import-comparison-message',
          'import-payment-summary','import-payment-detail','import-payment-bank','import-correction-errors','import-correction-message',
          'import-quick-create-message'])byId(id).replaceChildren();
      }
      for(const resource of catalogResources)catalog[resource]=[];
      appliedCatalog.clear();
      for(const list of ['accounts','cards','contacts','categories','subcategories'])
        fillSuggestionList(`import-${list}-list`,[]);
      updateProfileDestination();
    }
    workspace=next;
    try{byId('import-auto-fill').checked=localStorage.getItem('terakron.import.auto-fill:'+workspace)==='true';}
    catch{byId('import-auto-fill').checked=false;}

  };
  window.addEventListener('terakron:workspace',onImportWorkspace);
  // 1.0089 r30 (P_IMPORT_DESFAZER_LOTE_01): Importações feitas, com prévia antes de desfazer e Restaurar.
  {
    const setup=byId('import-setup');
    if(setup&&!byId('import-history')){
      const box=document.createElement('details');box.id='import-history';
      box.innerHTML='<summary>Importações feitas</summary><div class="import-history-body"><p class="muted">Abra para ver as importações.</p></div>';
      setup.after(box);
      const body=box.querySelector('.import-history-body');
      const day=value=>{const m=/^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/.exec(value||'');return m?`${m[3]}/${m[2]}/${m[1]}${m[4]?' '+m[4]+':'+m[5]:''}`:'';};
      const cents=value=>{const span=document.createElement('span');span.textContent=money.format(value/100);if(value<0)span.className='negative';return span;};
      const call=(action,data)=>request(`/api/workspaces/${workspace}/${action}`,{request_key:crypto.randomUUID(),...data});
      const note=(text,kind)=>{const p=document.createElement('p');p.className='import-history-note'+(kind?' '+kind:'');p.textContent=text;return p;};
      const labels={intact:'Serão removidos',edited:'Alterados depois da importação',blocked:'Ficam fora (motivo ao lado)',undone:'Já removidos ao desfazer',gone:'Já excluídos antes'};
      async function list(){
        body.replaceChildren(note('Carregando…'));
        try{
          const {batches}=await call('import-undo-preview',{batch_id:''});
          body.replaceChildren();
          if(!batches.length){body.append(note('Nenhuma importação gravada neste espaço.'));return;}
          for(const b of batches){
            const row=document.createElement('div');row.className='import-history-row';
            const info=document.createElement('div');info.className='import-history-info';
            const name=document.createElement('strong');name.textContent=b.filename;
            const meta=document.createElement('small');meta.textContent=`${day(b.created_at)} · ${b.count} lançamento(s)`+(b.undone?` · ${b.undone} removido(s)`:'');
            info.append(name,meta);
            const open=document.createElement('button');open.type='button';open.className='icon import-history-open';
            open.textContent='↶';open.title='Conferir e desfazer esta importação';open.setAttribute('aria-label',open.title+': '+b.filename);
            open.onclick=()=>review(b.id,row);
            row.append(info,open);body.append(row);
          }
        }catch(error){body.replaceChildren(note(error.message,'form-error'));}
      }
      async function review(id,row){
        body.querySelector('.import-undo-review')?.remove();
        const panel=document.createElement('div');panel.className='import-undo-review';panel.append(note('Conferindo…'));row.after(panel);
        try{
          const quote=await call('import-undo-preview',{batch_id:id});
          panel.replaceChildren();
          const groups={};for(const item of quote.items)(groups[item.group]||=[]).push(item);
          for(const key of ['intact','edited','blocked','undone','gone']){
            const items=groups[key];if(!items)continue;
            const group=document.createElement('details');group.className='import-undo-group import-undo-'+key;group.open=key!=='undone'&&key!=='gone';
            const total=items.reduce((s,i)=>s+i.cents,0);
            const summary=document.createElement('summary');summary.append(`${labels[key]} · ${items.length} · `,cents(total));group.append(summary);
            const ul=document.createElement('ul');
            for(const item of items){
              const li=document.createElement('li');
              const d=document.createElement('span');d.textContent=item.day?day(item.day):'';
              const desc=document.createElement('span');desc.textContent=item.description;
              li.append(d,desc,cents(item.cents));
              if(item.reason&&key!=='intact'){const r=document.createElement('small');r.textContent=item.reason;li.append(r);}
              ul.append(li);
            }
            group.append(ul);panel.append(group);
          }
          const actions=document.createElement('div');actions.className='import-undo-actions';
          let include=null;
          if(groups.edited){const label=document.createElement('label');include=document.createElement('input');include.type='checkbox';label.append(include,' Remover também os alterados');actions.append(label);}
          const error=note('','form-error');error.hidden=true;
          const cancel=document.createElement('button');cancel.type='button';cancel.className='secondary';cancel.textContent='Fechar';cancel.onclick=()=>panel.remove();
          actions.append(cancel);
          if(quote.restorable){
            const back=document.createElement('button');back.type='button';back.className='secondary';back.textContent='Restaurar importação';
            back.onclick=async()=>{back.disabled=true;try{const r=await call('import-undo-restore',{batch_id:id});
              panel.replaceChildren(note(`${r.restored} lançamento(s) restaurado(s).`+(r.cards_pending?` Compras de cartão: importe o mesmo arquivo de novo para trazê-las de volta.`:''),'ok'));setTimeout(list,2500);}
              catch(e){error.textContent=e.message;error.hidden=false;back.disabled=false;}};
            actions.append(back);
          }
          if(groups.intact||groups.edited){
            const go=document.createElement('button');go.type='button';go.className='danger';go.textContent='Desfazer importação';
            go.onclick=async()=>{go.disabled=true;try{const r=await call('import-undo',{batch_id:id,expected_signature:quote.signature,include_edited:Boolean(include?.checked)});
              panel.replaceChildren(note(`${r.removed} lançamento(s) removido(s). Dá para restaurar os de conta por aqui; compras de cartão voltam importando o arquivo de novo.`,'ok'));setTimeout(list,3000);}
              catch(e){error.textContent=e.message;error.hidden=false;go.disabled=false;}};
            actions.append(go);
          }
          panel.append(actions,error);
        }catch(error){panel.replaceChildren(note(error.message,'form-error'));}
      }
      box.addEventListener('toggle',()=>{if(box.open)list();});
    }
  }
  // Carregado sob demanda (r77): assume o espaço de trabalho já aberto.
  {const initial=window.terakronWorkspace?.();if(initial)onImportWorkspace({detail:{workspace:initial}});}
})();
