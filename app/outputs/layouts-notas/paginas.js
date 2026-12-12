const noteSiteViews = ['portfolio-note','note-history','note-detail','portfolio-balance','portfolio-valuation','invest-dialog'];
let noteView = null;
// Eleva o cartão inteiro somente quando existe espaço livre acima dele.
// A posição em fluxo é preservada: operações, campos e estados continuam intactos.
(() => {
  const preview=byId('portfolio-note-preview');
  const card=preview.querySelector('.portfolio-note-summary');
  const nav=preview.querySelector('.portfolio-note-navigation');
  const candidates=[nav,byId('note-trade-editor'),byId('note-live-batch'),byId('note-live-values')];
  let shift=0, pending=false;
  function reposition(){
    pending=false;
    const rect=card.getBoundingClientRect(), naturalTop=rect.top+shift;
    let next=0;
    if(innerWidth>=1000 && card.getClientRects().length && rect.left>=innerWidth*.45){
      const bottoms=candidates.filter(e=>e&&e.getClientRects().length).map(e=>e.getBoundingClientRect()).filter(r=>r.right>rect.left&&r.left<rect.right&&r.top<naturalTop).map(r=>r.bottom);
      const floor=bottoms.length?Math.max(...bottoms)+10:naturalTop;
      next=Math.max(0,Math.min(120,Math.floor(naturalTop-floor)));
    }
    if(next!==shift){shift=next;card.style.transform=shift?`translateY(-${shift}px)`:'';}
  }
  function schedule(){if(!pending){pending=true;requestAnimationFrame(reposition);}}
  window.addEventListener('resize',schedule,{passive:true});
  if(window.ResizeObserver){const observer=new ResizeObserver(schedule);[preview,card,...candidates].filter(Boolean).forEach(e=>observer.observe(e));}
  new MutationObserver(schedule).observe(preview,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['hidden','open','data-note-layout']});
  document.addEventListener('click',schedule,true);
  schedule();
})();
function displayNotePage(id) {
  const nav=document.querySelector('#investment-home .invest-home-nav, .note-page-navigation .invest-home-nav');
  const menu=nav&&investmentNavigation.get(nav);
  if(menu){
    if(id){
      const page=byId(id);let shell=page.querySelector(':scope > .note-page-navigation');
      if(!shell){
        shell=document.createElement('div');shell.className='note-page-navigation';
        const content=document.createElement('div');content.className='note-page-content';
        while(page.firstChild)content.append(page.firstChild);
        shell.append(content);page.append(shell);
      }
      shell.prepend(nav);
      shell.querySelector('.note-page-content').prepend(menu.tabs);
    }else{
      menu.home.prepend(nav);
      menu.content.insertBefore(menu.tabs,menu.content.lastElementChild);
    }
  }
  for (const name of noteSiteViews) byId(name).hidden=name!==id;
  byId('investment-note-home').hidden=!!id;
  noteView=id;
  if(id){
    const heading=byId(id).querySelector('h2');
    heading.focus();
    heading.scrollIntoView({block:'start'});
  }
  syncLayoutButtons();
}
function leaveNotePage(next=null) {
  const old=noteView;
  displayNotePage(next);
  if(old && old!==next) byId(old).dispatchEvent(new Event('close'));
  if(old==='note-detail' && !next) byId('note-history').dispatchEvent(new Event('close'));
  if(!next && old && !byId('investments-view').hidden){
    const current=document.querySelector('#investment-home .investment-area-tabs:not([hidden]) [aria-current="page"], #investment-home .invest-home-nav [aria-current="page"]');
    current?.focus();
  }
}
function openNotePage(id) {
  displayNotePage(id);
  window.history.pushState({...window.history.state,tkNotePage:id},'', '#investimentos/'+({'portfolio-note':'importar-notas','note-history':'historico-de-notas','note-detail':'nota','portfolio-balance':'balanco','portfolio-valuation':'evolucao','invest-dialog':'cadastros'}[id]));
}
const investmentManagementPage=byId('invest-dialog');
Object.defineProperty(investmentManagementPage,'open',{get(){return !this.hidden}});
// 1.0089 r10: lançamentos (aplicação, venda/resgate, provento e evento) abrem em pop-up sobre a página;
// o cadastro geral continua como página. window.terakronInvestPopup é marcado por manage() em beta.js.
let investPopup=false,investPopupDirty=false,investPopupOpener=null,investPopupLastButton=null;
document.addEventListener('click',event=>{const button=event.target.closest?.('button');if(button)investPopupLastButton=button;},true);
investmentManagementPage.showModal=()=>{
  if(window.terakronInvestPopup){
    window.terakronInvestPopup=false;
    if(noteView==='invest-dialog')leaveNotePage();
    investPopup=true;investmentManagementPage.hidden=false;investmentManagementPage.classList.add('invest-popup');
    // a página de cadastros é uma seção (não um <dialog>): o pop-up é sobreposto com fundo e Esc para fechar.
    let shade=document.querySelector('.invest-popup-backdrop');
    if(!shade){shade=document.createElement('div');shade.className='invest-popup-backdrop';shade.onclick=()=>{if(matchMedia('(max-width:600px)').matches)return;closeInvestPopupByUser();};/* 1.0089 r14 (P_LOTE18_28): no celular, toque no fundo não fecha. */document.body.append(shade);}
    investPopupDirty=false;
    shade.hidden=false;document.body.classList.add('invest-popup-open');
    // 1.0089 r12 (P_LOTE16_11): guarda quem abriu, para devolver o foco ao fechar.
    investPopupOpener=investPopupLastButton&&!investmentManagementPage.contains(investPopupLastButton)?investPopupLastButton:null;
    // P_LOTE16_10: dica discreta do atalho de salvar.
    setTimeout(()=>{for(const button of investmentManagementPage.querySelectorAll('form .primary')){
      if(button.parentElement.querySelector(':scope > .invest-popup-shortcut'))continue;
      const tip=document.createElement('small');tip.className='invest-popup-shortcut';tip.textContent='Ctrl+Enter ou Ctrl+S salva';button.before(tip);}},0);
    investmentManagementPage.setAttribute('role','dialog');investmentManagementPage.setAttribute('aria-modal','true');
    // 1.0089 r13 (P_LOTE17_05/06): abre no topo e foca o primeiro campo vazio.
    investmentManagementPage.scrollTop=0;
    setTimeout(()=>{const fields=[...investmentManagementPage.querySelectorAll('form select:not([disabled]),form input:not([disabled]):not([type=hidden]):not([type=file]):not([type=search])')].filter(e=>e.getClientRects().length);
      (fields.find(e=>!e.value)||fields[0])?.focus();investmentManagementPage.scrollTop=0;},60);
    setTimeout(()=>{
      try{const draft=JSON.parse(sessionStorage.getItem('terakron.invest-draft')||'null'),title=(byId('invest-title')?.textContent||'').split(' · ')[0];
        investmentManagementPage.querySelector('.invest-draft-restore')?.remove();
        investmentManagementPage.querySelector('.invest-repeat-last')?.remove();
        let last=null;try{last=JSON.parse(localStorage.getItem('terakron.invest-last.'+title)||'null');}catch(e){}
        if(last&&!(draft&&draft.title===title)){const bar=document.createElement('p');bar.className='invest-draft-restore invest-repeat-last';
          const use=document.createElement('button');use.type='button';use.className='investment-review-link';use.textContent='Repetir o último lançamento';
          use.title='Preenche ativo, contas, operação e valores do último lançamento salvo; confira datas e valores antes de salvar.';
          bar.append(use);(byId('invest-form')||investmentManagementPage.querySelector('form'))?.prepend(bar);
          use.onclick=async()=>{const form=byId('invest-form');for(const pass of [0,1])for(const [name,value] of last){const node=form.querySelector('[name="'+CSS.escape(name)+'"]');
              if(!node||(pass===0)!==(node.tagName==='SELECT'))continue;node.value=value;node.dispatchEvent(new Event('input',{bubbles:true}));node.dispatchEvent(new Event('change',{bubbles:true}));if(pass===0)await new Promise(r=>setTimeout(r,250));}
            bar.remove();investPopupDirty=true;};}
        if(draft&&draft.title===title){const bar=document.createElement('p');bar.className='invest-draft-restore';
          const use=document.createElement('button');use.type='button';use.textContent='Recuperar rascunho';use.className='investment-review-link';
          const drop=document.createElement('button');drop.type='button';drop.textContent='Descartar';drop.className='investment-review-link';
          bar.append('Há um rascunho deste lançamento. ',use,' · ',drop);(byId('invest-form')||investmentManagementPage.querySelector('form'))?.prepend(bar);
          drop.onclick=()=>{sessionStorage.removeItem('terakron.invest-draft');bar.remove();};
          use.onclick=async()=>{const form=byId('invest-form')||investmentManagementPage.querySelector('form');
            for(const pass of [0,1])for(const [name,value] of draft.values){const node=form.querySelector('[name="'+CSS.escape(name)+'"]');if(!node||(pass===1&&node.tagName==='SELECT'))continue;
              if(pass===0&&node.tagName!=='SELECT')continue;
              if(node.type==='checkbox')node.checked=value==='true';else node.value=value;
              node.dispatchEvent(new Event('input',{bubbles:true}));node.dispatchEvent(new Event('change',{bubbles:true}));if(pass===0)await new Promise(r=>setTimeout(r,250));}
            sessionStorage.removeItem('terakron.invest-draft');bar.remove();investPopupDirty=true;};}}catch(e){}
    },700);
    return;
  }
  openNotePage('invest-dialog');
};
investmentManagementPage.close=()=>{
  if(investPopup){
    if(investPopupDirty&&!confirm('Fechar este lançamento? O que foi digitado fica guardado como rascunho para recuperar ao reabrir.'))return;
    // 1.0089 r16 (P_LOTE19_18): guarda o rascunho (sem arquivos) para oferecer ao reabrir a mesma operação.
    if(investPopupDirty)try{const values=[...investmentManagementPage.querySelectorAll('form [name]')].filter(e=>e.name&&e.type!=='file'&&e.type!=='hidden'&&e.type!=='button'&&e.value)
      .map(e=>[e.name,e.type==='checkbox'?String(e.checked):e.value]);
      if(values.length)sessionStorage.setItem('terakron.invest-draft',JSON.stringify({title:(byId('invest-title')?.textContent||'').split(' · ')[0],values}));}catch(e){}
    investPopupDirty=false;
    investPopup=false;investmentManagementPage.classList.remove('invest-popup');
    investmentManagementPage.hidden=true;investmentManagementPage.removeAttribute('role');investmentManagementPage.removeAttribute('aria-modal');
    const shade=document.querySelector('.invest-popup-backdrop');if(shade)shade.hidden=true;document.body.classList.remove('invest-popup-open');
    investmentManagementPage.dispatchEvent(new Event('close'));
    const opener=investPopupOpener;investPopupOpener=null;
    // a Carteira pode redesenhar e focar o título ao fechar; depois disso, o foco volta ao botão de origem (ou ao equivalente redesenhado).
    if(opener){const label=opener.textContent.trim();setTimeout(()=>{let target=opener.isConnected&&opener.getClientRects().length?opener:null;
      if(!target&&label)target=[...document.querySelectorAll('button')].find(b=>b.textContent.trim()===label&&b.getClientRects().length&&!investmentManagementPage.contains(b));
      target?.focus();},400);}
    return;
  }
  if(noteView==='invest-dialog')leaveNotePage();
};
// 1.0089 r11 (P_LOTE15_04): fechar pelo ×, Esc ou fundo com dados digitados pede confirmação; o rascunho fica se a pessoa desistir.
investmentManagementPage.addEventListener('input',event=>{if(investPopup&&event.isTrusted)investPopupDirty=true;});
// 1.0089 r18 (P_LOTE19_12/13): guarda o último lançamento salvo (sem datas, referência e arquivo) para repetir.
function investSnapshot(){return [...(byId('invest-form')?.querySelectorAll('[name]')||[])].filter(e=>e.name&&e.value&&!['file','hidden','button','checkbox'].includes(e.type)&&!/^(day|settlement_day|receipt|description)$/.test(e.name)).map(e=>[e.name,e.value]);}
investmentManagementPage.addEventListener('click',event=>{
  if(!investPopup||!event.target.closest?.('form .primary'))return;
  const title=(byId('invest-title')?.textContent||'').split(' · ')[0],values=investSnapshot(),form=byId('invest-form');
  if(!values.length)return;
  // só guarda quando o formulário é limpo depois de salvar (sinal de gravação concluída).
  const before=form?.querySelector('[name=proceeds]')?.value;
  setTimeout(()=>{const now=form?.querySelector('[name=proceeds]')?.value;if(before&&!now)try{localStorage.setItem('terakron.invest-last.'+title,JSON.stringify(values));}catch(e){}},2500);
},true);
function closeInvestPopupByUser(){investmentManagementPage.close();}
document.addEventListener('keydown',event=>{
  if(!investPopup)return;
  if(event.key==='Escape'){event.preventDefault();closeInvestPopupByUser();}
  // 1.0089 r15 (P_LOTE19_45): ? fora de um campo de texto lista os atalhos do pop-up.
  if(event.key==='?'&&!/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName||'')){event.preventDefault();
    alert('Atalhos do lançamento:\n\nCtrl+Enter ou Ctrl+S — conferir e salvar\nEsc — fechar (pergunta antes se houver algo digitado)\nTab / Shift+Tab — próximo / campo anterior\n? — esta lista');return;}
  // P_LOTE15_15: Ctrl+Enter confere e salva o lançamento aberto no pop-up.
  // P_LOTE17_04: Ctrl+S também confere e salva (sem abrir o salvar do navegador).
  if((event.key==='s'||event.key==='S')&&(event.ctrlKey||event.metaKey)){event.preventDefault();investmentManagementPage.querySelector('form .primary:not([disabled])')?.click();return;}
  if(event.key==='Enter'&&(event.ctrlKey||event.metaKey)){event.preventDefault();investmentManagementPage.querySelector('form .primary:not([disabled])')?.click();}
});
investmentManagementPage.addEventListener('submit',()=>{investPopupDirty=false;},true);
investmentManagementPage.addEventListener('click',event=>{
  if(investPopup&&event.target.closest('[data-note-back]')){event.preventDefault();event.stopImmediatePropagation();closeInvestPopupByUser();}
},true);
document.addEventListener('click',event=>{
  if(noteView && event.target.closest('.note-page-navigation :is(.invest-home-nav, .investment-area-tabs) button'))leaveNotePage();
},true);
function returnFromNotePage(){
  if(window.history.state?.tkNotePage===noteView) window.history.back();
  else leaveNotePage(noteView==='note-detail'?'note-history':null);
}
window.addEventListener('popstate',()=>{
  if(!noteView)return;
  const target=window.history.state?.tkNotePage;
  leaveNotePage(noteView==='note-detail' && target==='note-history' ? target : null);
});
for (const button of document.querySelectorAll('[data-note-back]')) button.onclick=returnFromNotePage;
const layoutPreference = 'terakron.homologacao.note-layout';
const narrowBudget = matchMedia('(max-width:600px)');
const budgetSummary = byId('budget-month-summary');
const budgetSidebar = document.querySelector('#budget-view .budget-sidebar');
function syncBudgetReadingOrder() {
  if (narrowBudget.matches) {
    document.querySelector('#budget-view .budget-workspace').append(budgetSummary);
    budgetSidebar.setAttribute('aria-label','Período do orçamento');
  } else {
    budgetSidebar.append(budgetSummary);
    budgetSidebar.setAttribute('aria-label','Período e resumo do orçamento');
  }
}
narrowBudget.addEventListener('change',syncBudgetReadingOrder);
syncBudgetReadingOrder();
const layoutControls = document.querySelector('.notas-layouts');
function syncLayoutButtons() {
  if (!layoutControls) return;
  const layout = byId('investments-view').dataset.noteLayout;
  for (const button of layoutControls.querySelectorAll('button')) {
    button.setAttribute('aria-pressed', String(button.dataset.noteLayout === layout));
  }
}
function applyNoteLayout(layout) {
  byId('investments-view').dataset.noteLayout = /^[1-7]$/.test(layout) ? layout : '1';
  syncLayoutButtons();
}
let savedLayout;
try { if (layoutControls) savedLayout = localStorage.getItem(layoutPreference); } catch {}
applyNoteLayout(savedLayout);
layoutControls?.addEventListener('click', event => {
  const button = event.target.closest('button[data-note-layout]');
  if (!button) return;
  const layout = button.dataset.noteLayout;
  applyNoteLayout(layout);
  try { localStorage.setItem(layoutPreference, layout); } catch {}
});
window.addEventListener('terakron:leave-note-page',()=>{
  if(noteView) leaveNotePage();
});


const uploadForm=byId('portfolio-note-form');
const uploadToggle=document.createElement('button');
uploadToggle.type='button';
uploadToggle.textContent='Selecionar PDFs';
uploadToggle.setAttribute('aria-controls','portfolio-note-form');
uploadToggle.setAttribute('aria-expanded','true');
uploadToggle.hidden=true;
const noteHeader=byId('portfolio-note').querySelector('.statement-header');
const uploadActions=document.createElement('div');
uploadActions.className='note-upload-actions';
const backToInvestments=noteHeader.querySelector('[data-note-back]');
noteHeader.insertBefore(uploadActions,backToInvestments);
uploadActions.append(uploadToggle,backToInvestments);
noteHeader.after(uploadForm);
uploadToggle.onclick=()=>{
  uploadForm.hidden=!uploadForm.hidden;
  uploadToggle.setAttribute('aria-expanded',String(!uploadForm.hidden));
  uploadToggle.textContent=uploadForm.hidden?'Alterar PDFs':'Fechar seleção';
  if(!uploadForm.hidden)uploadForm.elements.account_id.focus();
};
const previewPanel=byId('portfolio-note-preview');
new MutationObserver(()=>{
  if(!previewPanel.hidden){
    uploadToggle.hidden=false;
    uploadForm.hidden=true;
    uploadToggle.setAttribute('aria-expanded','false');
    uploadToggle.textContent='Alterar PDFs';
  }
}).observe(previewPanel,{attributes:true,attributeFilter:['hidden']});

/* Nova importação: restaura a seleção após encerrar a conferência anterior. */
byId('portfolio-note-open').addEventListener('click',()=>{
  uploadForm.hidden=false;
  uploadToggle.hidden=true;
  uploadToggle.setAttribute('aria-expanded','true');
  uploadToggle.textContent='Selecionar PDFs';
});

