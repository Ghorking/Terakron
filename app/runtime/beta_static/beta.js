function categorySupports(row,kind){return (row.kinds??[row.kind]).includes(kind);}
'use strict';
// r47: pares de ativos que parecem o mesmo (código igual, nome igual sem datas e pontuação, um nome contido no outro
// ou palavras-chave quase todas em comum). Devolve [sai, fica], preferindo manter o cadastro com condições do título.
function assetNameKey(name){
  return String(name||'').normalize('NFD').replace(/\p{M}/gu,'').toLowerCase()
    .replace(/\(juntado em.*$/,'').replace(/\d{2}\/\d{2}\/\d{4}/g,' ').replace(/[^a-z0-9]+/g,' ').trim();
}
function assetKeywords(name){
  const stop=new Set(['de','da','do','das','dos','e','fii','fundo','investimento','imobiliario','sa','s','a','cdb','lci','lca','banco','tesouro','direto','cotas','ci']);
  return new Set(assetNameKey(name).split(' ').filter(word=>word.length>1&&!stop.has(word)));
}
function likelyAssetDuplicates(assets,dismissed){
  const live=(assets||[]).filter(a=>a.active),skip=new Set((dismissed||[]).map(([a,b])=>a+':'+b)),pairs=[],seen=new Set();
  for(const a of live)for(const b of live){
    if(a.id>=b.id)continue;
    const key=Math.min(a.id,b.id)+':'+Math.max(a.id,b.id);
    if(skip.has(key)||seen.has(key))continue;
    const na=assetNameKey(a.name),nb=assetNameKey(b.name);
    const code=(a.ticker&&a.ticker===b.ticker)||(a.isin&&a.isin===b.isin)||(a.ticker&&nb.split(' ').includes(a.ticker.toLowerCase()))||(b.ticker&&na.split(' ').includes(b.ticker.toLowerCase()));
    const contained=na.length>=5&&nb.length>=5&&(na===nb||nb.startsWith(na+' ')||na.startsWith(nb+' '));
    const ka=assetKeywords(a.name),kb=assetKeywords(b.name),common=[...ka].filter(word=>kb.has(word)).length;
    const words=common>=2&&common/Math.max(ka.size,kb.size)>=0.75;
    if(!(code||contained||words))continue;
    seen.add(key);
    pairs.push(b.fixed_terms&&!a.fixed_terms?[a,b]:a.fixed_terms&&!b.fixed_terms?[b,a]:a.name.length>b.name.length?[a,b]:[b,a]);
  }
  return pairs;
}


const byId = id => document.getElementById(id);
const accessCodeHours=Number(document.body.dataset.codeValidityHours);
const views = ['notice', 'thanks', 'access', 'workspace'];
const money = new Intl.NumberFormat('pt-BR', {style: 'currency', currency: 'BRL'});
const financeDateFormat = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'America/Sao_Paulo', year: 'numeric', month: '2-digit', day: '2-digit',
});
function currentFinanceDay(){
  const parts = financeDateFormat.formatToParts(new Date());
  const part = type => parts.find(item => item.type === type).value;
  return `${part('year')}-${part('month')}-${part('day')}`;
}
const pending = new WeakMap();
const balanceConfirmations = new WeakMap();
let workspace = null;
let accessGeneration=0;
let accessMode = 'login';
let recoveryGrant = null;
let recoveryStrong=false;
let emailRecoveryContext=null;
let signupContext=null;
let signupDraft=null;
const passwordRule='Use pelo menos 9 caracteres, com maiúscula, minúscula, número e símbolo, sem espaços.';
function passwordStrength(value){
  const valid=value.length>=9&&value.length<=256&&/[a-z]/.test(value)&&/[A-Z]/.test(value)&&/[0-9]/.test(value)&&/[^A-Za-z0-9\s]/u.test(value)&&!/[\s\u0085\u001c-\u001f]/u.test(value);
  let score=value?Math.min(95,value.length*4+new Set(value).size*2):0;
  if(!valid)score=Math.min(score,30);
  if(/senha|password|qwerty|123456|terakron/i.test(value))score=Math.min(score,55);
  return {valid,score,label:!value?'Digite uma senha':!valid?'Fraca':score<75?'Regular':score<90?'Forte':'Muito forte'};
}
function attachPasswordStrength(input){
  const box=document.createElement('div');box.className='password-strength';
  const track=document.createElement('div');track.className='password-strength-track';track.setAttribute('role','meter');track.setAttribute('aria-label','Força estimada da senha');track.setAttribute('aria-valuemin','0');track.setAttribute('aria-valuemax','100');
  const fill=document.createElement('div');fill.className='password-strength-fill';track.append(fill);const text=document.createElement('small');text.id='password-strength-'+document.querySelectorAll('.password-strength').length;text.setAttribute('aria-live','polite');box.append(track,text);(input.closest('label')||input).insertAdjacentElement('afterend',box);input.setAttribute('aria-describedby',[input.getAttribute('aria-describedby'),text.id].filter(Boolean).join(' '));
  const update=()=>{const result=passwordStrength(input.value);fill.style.width=result.score+'%';fill.style.background=`linear-gradient(90deg,#bf3838,${result.valid?'hsl('+Math.min(140,result.score*1.5)+' 55% 34%)':'#bf3838'})`;track.setAttribute('aria-valuenow',String(result.score));track.setAttribute('aria-valuetext',result.label);text.textContent=result.label+(result.valid?' — estimativa de força.':' — '+passwordRule);};
  input.addEventListener('input',update);input.form.addEventListener('reset',()=>queueMicrotask(update));input.updateStrength=update;input.strengthBox=box;update();return box;
}
let statementRequest = null;
const columnWidthHint = 'Alt + Shift + seta ajusta a largura.';
let budgetVersion = 0;
let budgetRequest = null;
const budgetDetailRequests=new Set();
function cancelBudgetDetailReads(){
  for(const request of budgetDetailRequests)request.abort();
  budgetDetailRequests.clear();
}
let loadedBudget = null;
const expandedBudgetCategories = new Set();
let sessionActivityState = null;
let editingEntry = null;
let deleteEntryContext=null,ledgerActionGeneration=0;
let entryCatalogKind = null;
let cardCatalogContext=null;
let classifications = null;
let accountTypes = [];
let accountNames = new Map();
let statementAccounts = new Map();
let bankAccounts = [];
let cardCatalog = new Map();
let cardMemberCatalog=[];
let cardMembersReady=Promise.resolve();
let invoiceStatementVersion=0;
let currentInvoiceRequest=null;
let cardVersion = 0;
let cardPreview = null;
let purchasePreview = null;
let purchaseFormGeneration=0,purchasePreviewGeneration=0;
let paymentPreview = null;
let paymentCancelPreview = null;
let paymentHistory = {};
const paymentHistoryQueries = new Map();
const paymentHistoryFields = new Map();
let paymentHistoryFilterTimer;
let purchaseHistory = {};
let cardPurchaseActionGeneration=0;
const purchaseHistoryQueries = new Map();
const purchaseHistoryFields = new Map();
let purchaseHistoryFilterTimer;
let cardRealizationPreview = null;
let cardRealizationContext = null;
let cardPlanCancelPreview = null;
let cardRefundPreview = null;
let cardRefundVersion = 0;
let cardRefundCancelPreview = null;
let futureCardReport=null,futureCardProjection=null;

let ledgerResizeFrame = 0;
function fitLedgerHeight() {
  cancelAnimationFrame(ledgerResizeFrame);
  ledgerResizeFrame = requestAnimationFrame(() => {
    for (const ledger of [byId('ledger-view'), byId('cards-view')]) {
    if (window.innerWidth <= 800 || byId('workspace').hidden || ledger.hidden) {
      ledger.style.removeProperty('--ledger-available-height');
      continue;
    }
    const top = ledger.getBoundingClientRect().top;
    ledger.style.setProperty('--ledger-available-height', `${Math.max(0, Math.floor(window.innerHeight - top - 16))}px`);
    }
  });
}
window.addEventListener('resize', fitLedgerHeight);
function show(view) {
  for (const name of views) byId(name).hidden = name !== view;
  if (view !== 'access' || accessMode !== 'login') {
    byId(view).querySelector('h1[tabindex]')?.focus();
  }
  fitLedgerHeight();
}

function status(message = '') {
  const output = byId('status');
  output.textContent = message;
  output.hidden = !message;
  fitLedgerHeight();
}

function webErrorMessage(payload, status) {
  const statusCodes = {400:'201',401:'102',403:'103',404:'301',405:'303',409:'203',
    413:'302',415:'304',422:'202',429:'104'};
  const supplied = String(payload.code ?? '');
  const code = /^[0-9]{3}$/.test(supplied) ? supplied : (statusCodes[status] || '901');
  const fallback = {
    400:'Confira os dados informados e tente novamente.',
    401:'Entre novamente para continuar.',
    403:'Esta sessão não tem acesso à operação.',
    404:'O recurso solicitado não foi encontrado.',
    409:'O registro mudou. Atualize e confira novamente.',
    413:'O arquivo excede o tamanho permitido.',
    429:'Aguarde antes de tentar novamente.',
  };
  const message = payload.error || fallback[status] || 'Não foi possível concluir a operação nesta tentativa.';
  return /^[0-9]{3} - /.test(message) ? message : code + ' - ' + message;
}

async function sendRequest(path, data, signal) {
  const body = data === undefined ? undefined : JSON.stringify(data);
  const noteUpload = path.includes('/investment-notes/');
  const uploadWarning = 'O envio ultrapassa o limite de 3 MB. Selecione menos PDFs por vez. Se houver apenas um PDF, confira o tamanho do arquivo.';
  if (noteUpload && body && new Blob([body]).size > 3 * 1024 * 1024) {
    throw Object.assign(new Error(uploadWarning), {status: 413});
  }
  let response;
  try {
    response = await fetch(path, data === undefined ? {cache: 'no-store', signal} : {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body, signal,
    });
  } catch {
    const error = new Error('902 - Não foi possível conectar ao TeraKron. Confira a rede e tente novamente.');
    error.network = true;
    throw error;
  }
  if (!response.ok) {
    if (noteUpload && response.status === 413) {
      throw Object.assign(new Error(uploadWarning), {status: 413});
    }
    const payload = await response.json().catch(() => ({}));
    const message = webErrorMessage(payload,response.status);
    const reference = response.status === 503 && /^[a-f0-9]{16}$/.test(payload.reference);
    const error = new Error(reference ? message + ' Referência: ' + payload.reference + '.' : message);
    error.reference = reference ? payload.reference : null;
    error.status = response.status;
    error.field = payload.field;
    error.code = payload.code;
    error.balanceConfirmation = payload.balance_confirmation;
    error.balanceWarnings = payload.balance_warnings;
    throw error;
  }
  if (data !== undefined) {
    notifyCatalogTabs(path);
    const movement = ledgerWritePath.exec(path);
    if (movement) markLedgerBalancesChanged(movement[1]);
  }
  return response;
}

const catalogTabKey = 'terakron.catalog.changed:';
const catalogWritePath = /^\/api\/workspaces\/([0-9a-f-]{36})\/(?:accounts|account-edit|account-archive|account-types|account-type-(?:archive|edit|migrate)|categories|category-tree|category-edit|category-archive|category-removal|contacts|contact-edit|contact-archive|payment-methods|payment-method-(?:edit|archive)|cards|card-edit|card-member-save)$/;
function notifyCatalogTabs(path) {
  const change = catalogWritePath.exec(path);
  if (change) broadcastCatalogChange(change[1]);
}
function broadcastCatalogChange(owner) {
  try { localStorage.setItem(catalogTabKey + owner, crypto.randomUUID()); } catch {}
}

const ledgerMobileFilters=byId('ledger-mobile-filters');
const leveAccountFilters = byId('leve-account-filters');
function toggleAccountFilters() {
  const expanded = String(ledgerMobileFilters.getAttribute('aria-expanded') !== 'true');
  ledgerMobileFilters.setAttribute('aria-expanded', expanded);
  leveAccountFilters.setAttribute('aria-expanded', expanded);
}
ledgerMobileFilters.addEventListener('click', toggleAccountFilters);
leveAccountFilters.addEventListener('click', toggleAccountFilters);

async function api(path, data, signal) {
  const response=await sendRequest(path,data,signal);
  try{
    const result=await response.json();
    const owner=path.match(/^\/api\/workspaces\/([^/]+)\//)?.[1];
    if(owner===workspace&&Array.isArray(result.goal_notices)&&result.goal_notices.length)
      window.dispatchEvent(new CustomEvent('terakron:goal-notices',{detail:{owner,notices:result.goal_notices}}));
    return result;
  }
  catch(error){
    if(signal?.aborted)throw error;
    throw new Error('304 - A resposta do TeraKron chegou em formato inválido. Confira e tente novamente.');
  }
}

function setMode(mode) {
  accessMode=mode;
  const register=mode==='register',signupCode=mode==='register-code',signupPassword=mode==='register-password';
  const signup=register||signupCode||signupPassword;
  const validating=mode==='recovery-code',choosing=mode==='recovery-password';
  const requesting=mode==='recovery-email-request',mailValidating=mode==='recovery-email-verify',login=mode==='login';
  if(!choosing)recoveryGrant=null;
  if(login){signupContext=null;signupDraft=null;}
  const views={
    login:['Acesse sua conta','Entre com seu e-mail ou apelido e sua senha.','Entrar'],
    register:['Cadastre-se','Escolha um apelido e informe seu e-mail para receber o código de confirmação.','Validar meu e-mail'],
    'register-code':['Confirme seu e-mail','Enviamos um código para '+(signupContext?.email||'seu e-mail')+'. Informe-o abaixo para continuar.','Confirmar e-mail'],
    'register-password':['Crie sua senha','E-mail confirmado. '+passwordRule,'Concluir cadastro'],
    'recovery-code':['Recuperar acesso com ajuda do suporte','Informe seu e-mail ou apelido e o código de recuperação fornecido pelo suporte.','Continuar'],
    'recovery-password':['Crie sua nova senha',passwordRule,'Salvar nova senha'],
    'recovery-email-request':['Esqueci minha senha','Informe o e-mail cadastrado e confirmado. Enviaremos uma senha temporária de uso único, válida por '+accessCodeHours+' horas.','Enviar senha temporária'],
    'recovery-email-verify':['Recupere sua senha','Se este e-mail estiver cadastrado e confirmado, enviaremos uma senha temporária. Informe a senha recebida para continuar.','Continuar'],
  };
  const [title,help,action]=views[mode];byId('access-title').textContent=title;byId('access-help').textContent=help;byId('access-submit').textContent=action;
  byId('access-mode').textContent=login?'Ainda não tem conta? Cadastre-se':'Voltar ao login';
  byId('registration-email-field').hidden=!register;byId('registration-email').disabled=!register;byId('registration-email').required=register;
  byId('access-username-label').textContent=requesting||mailValidating?'E-mail cadastrado':signup?'Apelido':'E-mail ou apelido';
  byId('alias').type=requesting||mailValidating?'email':'text';byId('alias').maxLength=signup?40:254;
  if(register)byId('alias').pattern='[a-zA-Z0-9][a-zA-Z0-9._\\-]{1,39}';else byId('alias').removeAttribute('pattern');
  byId('alias').readOnly=choosing||signupCode||signupPassword||mailValidating;
  byId('alias').parentElement.hidden=signupCode||signupPassword;byId('access-username-label').hidden=signupCode||signupPassword;
  byId('access-recovery').hidden=!login;byId('access-operator-recovery').hidden=false;
  byId('signup-code-field').hidden=!signupCode;byId('signup-code').disabled=!signupCode;byId('signup-code').required=signupCode;byId('signup-code').value='';
  byId('signup-resend').hidden=!signupCode;byId('signup-correct-email').hidden=!signupCode;
  const password=byId('password');const showPassword=!(register||signupCode||requesting);
  password.hidden=!showPassword;password.disabled=!showPassword;password.required=showPassword;byId('access-password-label').hidden=!showPassword;byId('access-show-password').hidden=!showPassword;
  password.type='password';setPasswordEye(false);byId('access-password-wrap').hidden=!showPassword;password.value='';
  password.removeAttribute('minlength');password.removeAttribute('maxlength');password.removeAttribute('pattern');
  password.maxLength=validating?4:256;password.minLength=validating?4:login?6:9;password.inputMode=validating?'numeric':'text';
  password.autocomplete=validating||mailValidating?'one-time-code':login?'current-password':'new-password';
  if(validating)password.pattern='[0-9]{4}';
  if(choosing||signupPassword)password.pattern='(?=.*[a-z])(?=.*[A-Z])(?=.*[0-9])(?=.*[^A-Za-z0-9])\\S{9,256}';
  if(password.strengthBox){password.strengthBox.hidden=!(signupPassword||choosing);password.updateStrength();}
  byId('access-confirmation-field').hidden=!(choosing||signupPassword);byId('access-confirmation').disabled=!(choosing||signupPassword);byId('access-confirmation').required=choosing||signupPassword;byId('access-confirmation').value='';byId('access-confirmation').type='password';setPasswordEye(false,'access-show-confirmation','confirmação da senha');
  byId('access-password-label').textContent=validating?'Código de recuperação':choosing?'Nova senha':mailValidating?'Senha temporária recebida por e-mail':signupPassword?'Criar senha':'Senha';
  byId('legacy-invite-fields').hidden=true;byId('legacy-invite-fields').open=false;
  byId('invite-field').hidden=!register;byId('invite').disabled=!register;byId('invite').required=false;byId('invite-consent').disabled=!register;byId('invite-consent').required=register;
  if(login){
    byId('invite').value='';
    byId('registration-email').value='';
    byId('invite-consent').checked=false;
  }
  byId('access-form').querySelector('.form-error').hidden=true;
}

function signed(cents, element) {
  element.textContent = money.format(cents / 100);
  element.classList.toggle('negative', cents < 0);
}

function balanceText(cents, element) {
  if (cents === null) {
    element.textContent = 'Pendente';
    element.classList.remove('negative');
  } else signed(cents, element);
}

function appendSecondary(element, className, text) {
  const note = document.createElement('small');
  note.className = className;
  note.textContent = text;
  element.append(note);
}

// Only a date preference is kept locally; drafts and financial data are not cached.
const lastEntryDates=new Map();
function validEntryDate(value){if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value))return false;const d=new Date(value+'T00:00:00Z');return Number.isFinite(d.getTime())&&d.toISOString().slice(0,10)===value;}
function entryDateKey(owner,scope){return 'terakron.entry-date.v1:'+owner+':'+scope;}
function rememberEntryDate(owner,scope,day){if(!owner||!validEntryDate(day))return;const key=entryDateKey(owner,scope);lastEntryDates.set(key,day);try{localStorage.setItem(key,day);}catch{}}
function defaultEntryDate(scope){
  const currentDay=currentFinanceDay();
  if(!workspace)return currentDay;
  const key=entryDateKey(workspace,scope);let day=lastEntryDates.get(key);
  if(!day)try{day=localStorage.getItem(key);}catch{}
  if(validEntryDate(day))return day;
  const month=byId('month').value;
  return scope==='ledger'&&/^\d{4}-\d{2}$/.test(month)&&month!==currentDay.slice(0,7)&&validEntryDate(month+'-01')?month+'-01':currentDay;
}

function clearFinanceLocation() {
  try { sessionStorage.removeItem(financeLocationKey); } catch {}
}
function resetSession() {
  for(const restore of workspaceSubmissions.values())restore();
  clearFinanceLocation();
  renderHeaderProfile();
  byId('closure-dialog').close();
  byId('closure-form').reset();
  resetCardDiagnosticQueue();
  byId('release-notice').close();
  byId('occurrence-scope-dialog').close();byId('bulk-ledger-state-dialog').close();
  byId('card-realization-dialog').close();
  byId('payment-dialog').close();byId('payment-cancel-dialog').close();
  byId('card-closing-dialog').close();
  byId('ledger-reversal-dialog').close();
  resetLedgerReversalDialog();
  byId('entry-dialog').close();
  byId('delete-entry-dialog').close();
  byId('deleted-dialog').close();clearDeletedEntries();
  byId('budget-dialog').close();
  clearSecondFactorDrafts();
  clearBudgetAdditions();
  clearWealthHistory();
  byId('profile-dialog').close();byId('profile-email-form').reset();byId('profile-code-form').reset();byId('profile-password-form').reset();byId('profile-details-form').reset();byId('profile-email-status').textContent='';byId('profile-details-result').textContent='';byId('email-completion-banner').hidden=true;
  cardCatalogContext=null;
  workspace = null;
  window.dispatchEvent(new CustomEvent('terakron:workspace', {detail:{workspace:null}}));
  editingEntry = null;
  classifications = null;
  accountNames.clear();
  bankAccounts = [];
  cardCatalog.clear();
  cardVersion++;
  byId('card-select').replaceChildren();
  byId('leve-card-cards').replaceChildren();
  clearCardReport();
  clearCardPreview();
  clearPurchasePreview();
  resetPaymentDialog();
  resetPaymentCancelDialog();
  showCardConsultation('card-statement-panel');
  clearCardRealizationPreview();
  clearCardPlanCancelPreview();
  clearCardRefundPreview();
  clearCardRefundCancelPreview();
  cardRefundVersion++;
  statementRequest?.abort();
  statementRequest=null;
  budgetVersion++;
  budgetRequest?.abort();
  budgetRequest = null;
  cancelBudgetDetailReads();
  loadedBudget = null;
  expandedBudgetCategories.clear();
  expandedBudgetEntries.clear();
  sessionActivityState = null;
  byId('budget-kind').value = '';
  setExtraFilters(false);
  byId('summary').open = true;
  byId('budget-table').tBodies[0].replaceChildren();
  byId('budget-table').hidden = true;
  byId('budget-summary-groups').replaceChildren();
  byId('budget-month-summary').hidden = true;
  byId('budget-defaults').hidden = true;
  budgetMessage('');
  showFinanceView('ledger');
  byId('accounts').replaceChildren();
  byId('leve-account-cards').replaceChildren();
  byId('filter-account').replaceChildren(new Option('Todas as contas', ''));
  statementAccounts.clear();
  renderInstitutionSelect(byId('filter-account'));
  renderInstitutionSelect(byId('card-select'));
  byId('filter-category').replaceChildren(new Option('Todas as categorias', ''), new Option('Sem categoria', 'none'));
  for(const field of document.querySelectorAll('#summary dd,#category-count,#category-net,#ledger-metrics dd,#statement-opening-date,#statement-opening-amount,#overdue-warning')){
    field.textContent='';
  }
  byId('summary').hidden = true;
  byId('ledger-metrics').hidden = true;
  byId('statement-opening').hidden = true;
  byId('overdue-warning').hidden = true;
  byId('entries').tBodies[0].replaceChildren();
  byId('entries').hidden = true;
  byId('truncated').hidden = true;
  byId('empty').hidden = false;
  byId('empty').textContent = 'Carregando lançamentos…';
  byId('new-entry').disabled = true;
  byId('entry-form').elements.account_id.replaceChildren();
  byId('entry-form').elements.destination_id.replaceChildren();
  for (const dialog of document.querySelectorAll('dialog[open]')) dialog.close();
  byId('entry-form').reset();
  byId('purchase-form').reset();
  byId('logout').hidden = true;byId('app-help-open').hidden=true;byId('app-help-dialog').close();
  setMode('login');byId('alias').value='';byId('registration-email').value='';
  show('access');
}

const ledgerBalanceTabKey = 'terakron.ledger.changed:';
const ledgerWritePath = /^\/api\/workspaces\/([0-9a-f-]{36})\/(?:accounts|account-edit|account-archive|movements|movement-with-attachment|edit-entry-with-attachments|(?:edit|realize|delete)-(?:entry|occurrence)|planned|recurring|ledger-bulk-(?:state|conference)|ledger-reversal(?:-cancel)?|card-(?:payments|payment-cancel|invoice-close)|investment-manual-(?:edit|confirm)|investment-fund-position|investment-disposal|investment-payout|investment-operation-change|investment-note-edit|investment-notes\/(?:commit|settlement|correction|daytrade-commit))$/;
let ledgerBalanceRevision = 0;
let renderedLedgerBalanceRevision = 0;
let ledgerAccountsRequest=0,ledgerCatalogsRequest=0;

function markLedgerBalancesChanged(owner) {
  if (workspace === owner) ledgerBalanceRevision++;
  try { localStorage.setItem(ledgerBalanceTabKey + owner, crypto.randomUUID()); } catch {}
}

window.addEventListener('storage',event=>{
  if (!workspace || !event.newValue || event.key !== ledgerBalanceTabKey + workspace) return;
  ledgerBalanceRevision++;
  if (!byId('ledger-view').hidden) void refresh();
});
async function loadLists(includeCategories = false) {
  const activeWorkspace = workspace;
  const sessionGeneration = accessGeneration;
  const accountRequest=++ledgerAccountsRequest;
  const balanceRevision=ledgerBalanceRevision;
  const catalogRequest=includeCategories?++ledgerCatalogsRequest:null;
  const base = `/api/workspaces/${activeWorkspace}`;
  const current=()=>workspace===activeWorkspace&&accessGeneration===sessionGeneration;
  const accounts=api(base+'/accounts').then(rows=>{
    if(current()&&accountRequest===ledgerAccountsRequest){
      renderLedgerAccounts(rows);
      renderedLedgerBalanceRevision=balanceRevision;
    }
  });
  const catalogs = includeCategories ? Promise.all(
    ['account-types', 'categories', 'contacts', 'payment-methods'].map(name => api(base + '/' + name))
  ).then(rows=>{
    if(current()&&catalogRequest===ledgerCatalogsRequest)renderLedgerCatalogs(rows);
  }) : null;
  await Promise.all([accounts,catalogs]);
}

function renderLedgerAccounts(accounts) {
  const list = byId('accounts');
  const options = byId('entry-form').elements.account_id;
  const destinations = byId('entry-form').elements.destination_id;
  const selectedEntryAccount = options.value;
  const selectedEntryDestination = destinations.value;
  const filter = byId('filter-account');
  const selected = filter.value;
  accountNames = new Map(accounts.map(account => [account.id, account.name]));
  statementAccounts = new Map(accounts.map(account => [account.name,account]));
  const ordinary = accounts.filter(account => !account.card_id);
  const activeAccounts=ordinary.filter(account=>account.active); const completeBalances=activeAccounts.every(account=>Number.isSafeInteger(account.cents)); const totalBalance=completeBalances?activeAccounts.reduce((total,account)=>total+account.cents,0):null; balanceText(Number.isSafeInteger(totalBalance)?totalBalance:null,byId('leve-total'));
  bankAccounts = ordinary.filter(account => account.active && account.initial_day);
  list.replaceChildren();
  options.replaceChildren();
  destinations.replaceChildren(new Option('Selecione a conta de destino', ''));
  filter.replaceChildren(new Option('Todas as contas', ''));
  for (const account of ordinary) {
    filter.add(new Option(account.name, account.id));
    if (!account.active) continue;
    const item = document.createElement('li');
    item.className = 'account-item';
    const details = document.createElement('div');
    details.className = 'account-identity';
    const balance = document.createElement('strong');
    signed(account.cents, balance);
    const title = document.createElement('span');
    title.append(account.name,balance);
    details.append(accountBankIdentity(account, title));
    item.append(details);
    const actions=document.createElement('div');actions.className='account-actions';item.append(actions);
    if (account.account_stamp) {
      const edit = document.createElement('button');
      edit.type = 'button';
      edit.className = 'icon';
      setUiGlyph(edit,'edit','✎');
      edit.title = 'Editar conta';
      edit.setAttribute('aria-label', 'Editar conta ' + account.name);
      edit.addEventListener('click', () => openAccount(account));
      actions.append(edit);
    }
    list.append(item);
    const archive = document.createElement('button');
    archive.type = 'button'; archive.className = 'icon'; setUiGlyph(archive,'archive','▣');
    archive.title = 'Inativar conta';
    archive.setAttribute('aria-label', archive.title + ' ' + account.name);
    archive.addEventListener('click', () => openAccountArchive(account)); actions.append(archive);
    options.add(new Option(account.name, account.id));
    destinations.add(new Option(account.name, account.id));
  }
  byId('new-entry').disabled = options.length === 0;
  if (byId('entry-dialog').open) {
    if (selectedEntryAccount && editingEntry) selectEntryAccount(options, Number(selectedEntryAccount));
    else if (selectedEntryAccount) options.value = selectedEntryAccount;
    if (selectedEntryDestination && editingEntry) selectEntryAccount(destinations, Number(selectedEntryDestination));
    else destinations.value = selectedEntryDestination;
  }
  filter.value = ordinary.some(account => String(account.id) === selected) ? selected : '';
  renderInstitutionSelect(filter, ordinary.find(account => String(account.id) === filter.value));
  renderLeveAccountCards(activeAccounts);
}

function renderLeveAccountCards(accounts) {
  const holder = byId('leve-account-cards');
  const filter = byId('filter-account');
  holder.replaceChildren();
  for (const account of accounts) {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.accountId = String(account.id);
    const label = document.createElement('span');
    const name = document.createElement('span');
    name.className = 'leve-account-name';
    name.textContent = account.name;
    const balance = document.createElement('span');
    balance.className = 'leve-account-balance';
    balanceText(Number.isSafeInteger(account.cents) ? account.cents : null, balance);
    label.append(name, balance);
    button.append(accountBankIdentity(account, label));
    button.title = 'Filtrar o extrato por ' + account.name + ' (clique de novo para ver todas as contas)';
    button.addEventListener('click', () => {
      // Clicar de novo na conta selecionada volta a todas as contas.
      filter.value = filter.value === button.dataset.accountId ? '' : button.dataset.accountId;
      filter.dispatchEvent(new Event('change', {bubbles:true}));
    });
    const card = document.createElement('div');
    card.className = 'leve-account-card';
    const edit = document.createElement('button');
    edit.type = 'button';
    edit.className = 'icon leve-account-edit';
    edit.textContent = '✎';
    edit.title = 'Editar conta';
    edit.setAttribute('aria-label', 'Editar cadastro da conta ' + account.name);
    edit.addEventListener('click', () => openAccount(account));
    card.append(button, edit);
    holder.append(card);
  }
  const add = document.createElement('button');
  add.type = 'button';
  add.className = 'leve-account-add';
  add.title = 'Nova conta';
  add.setAttribute('aria-label', 'Nova conta');
  add.textContent = '+';
  add.addEventListener('click', () => openAccount());
  holder.append(add);
  syncLeveAccountSelection();
}

function syncLeveAccountSelection() {
  const selected = byId('filter-account').value;
  for (const button of byId('leve-account-cards').querySelectorAll('button[data-account-id]')) {
    button.setAttribute('aria-pressed', String(button.dataset.accountId === selected));
  }
  window.leveAccountOverview?.();
}

function renderLedgerCatalogs([types,categories,contacts,methods]) {
  accountTypes=types;
  const typeSelect=byId('account-form').elements.account_type;
  const selectedType=typeSelect.value;
  const selectedOption=typeSelect.selectedOptions[0];
  typeSelect.replaceChildren(...types.filter(type=>!type.archived).map(type=>new Option(type.name,type.id)));
  if(selectedType&&byId('account-dialog').open&&![...typeSelect.options].some(option=>option.value===selectedType)){
    selectedOption.dataset.unavailable='';
    typeSelect.add(selectedOption);
  }
  if([...typeSelect.options].some(option=>option.value===selectedType))typeSelect.value=selectedType;
  classifications={categories,contacts,methods};
  const categoryFilter=byId('filter-category');
  const selectedCategory=categoryFilter.value;
  categoryFilter.replaceChildren(new Option('Todas as categorias',''),new Option('Sem categoria','none'));
  for(const category of categories)categoryFilter.add(new Option(category.label,category.id));
  if([...categoryFilter.options].some(option=>option.value===selectedCategory))categoryFilter.value=selectedCategory;
}

function renderSummary(statement) {
  const outgoing = new Set(['expense', 'transfer_out']);
  for (const output of byId('summary').querySelectorAll('[data-total]')) {
    const name = output.dataset.total;
    const value = statement.summary[name];
    balanceText(outgoing.has(name) && value > 0 ? -value : value, output);
  }
  balanceText(statement.projection.net, byId('projection-net'));
  balanceText(statement.projection.final, byId('projection-final'));
  byId('category-total').hidden = !statement.category_filtered;
  if (statement.category_filtered) {
    byId('category-count').textContent = `Realizados na categoria: ${statement.matched_count}`;
    signed(statement.matched_net, byId('category-net'));
  }
  byId('summary').hidden = false;
  renderWorkspaceMetrics('ledger-metrics', {
    ...statement.summary,
    expense: statement.summary.expense > 0 ? -statement.summary.expense : statement.summary.expense,
    projected: statement.projection.final
  });
}

// P_PAINEL_ATENCAO_01 (11/12/2026): pendências do período exibido, cada uma com a ação que resolve.
function renderAttention(statement){
  const list=byId('attention-list'),panel=byId('attention');
  if(!list||!panel)return;
  // No layout leve, a lista entra no quadro Precisa de atenção já existente; no clássico, no painel lateral.
  const leveBox=document.documentElement.dataset.layout==='leve'&&document.querySelector('.leve-attention-box');
  if(leveBox&&list.parentElement!==leveBox)leveBox.append(list);
  else if(!leveBox&&list.parentElement!==panel)panel.append(list);
  const today=currentFinanceDay(),rows=statement.rows||[];
  const realized=rows.filter(r=>r.state==='Confirmado'||r.state==='Conciliado');
  const items=[];
  const uncategorized=realized.filter(r=>!r.is_transfer&&!r.transfer_id&&!r.reversal_id&&!r.category_id).length;
  if(uncategorized&&byId('filter-category').value!=='none')items.push([uncategorized+(uncategorized>1?' realizados sem categoria':' realizado sem categoria'),'Mostrar',()=>{
    byId('extra-filters').hidden=false;byId('toggle-filters')?.setAttribute('aria-expanded','true');
    byId('filter-category').value='none';byId('filter-category').dispatchEvent(new Event('change',{bubbles:true}));
  }]);
  // Usa os chips de situação do Extrato; sem eles, o filtro da coluna Situação.
  const statusFilter=(label)=>()=>{const chip=[...document.querySelectorAll('#ledger-view .ledger-state-chip')].find(c=>c.textContent.trim()===label);
    if(chip){if(chip.getAttribute('aria-pressed')!=='true')chip.click();chip.scrollIntoView({block:'nearest'});chip.focus();return}
    const field=statementColumnFields.get('column_status');if(!field)return;field.hidden=false;field.value=label==='Pendentes'?'Previsto':'Confirmado';field.oninput();field.focus()};
  const pending=realized.filter(r=>r.state==='Confirmado'&&r.day<=today).length;
  if(pending&&!document.querySelector('#ledger-view .ledger-state-chip[aria-pressed="true"]'))items.push([pending+(pending>1?' lançamentos a conciliar':' lançamento a conciliar'),'Mostrar',statusFilter('Confirmados')]);
  const overdue=rows.filter(r=>(r.state==='Previsto'||r.state==='A definir')&&r.day<today).length;
  if(overdue&&!document.querySelector('#ledger-view .ledger-state-chip[aria-pressed="true"]'))items.push([overdue+(overdue>1?' previstos vencidos':' previsto vencido'),'Mostrar',statusFilter('Pendentes')]);
  list.replaceChildren(...items.map(([text,label,action])=>{
    const li=document.createElement('li');const span=document.createElement('span');span.textContent=text;
    const button=document.createElement('button');button.type='button';button.className='link';button.textContent=label;
    button.setAttribute('aria-label',label+': '+text);button.onclick=action;li.append(span,button);return li;
  }));
  list.hidden=!items.length;panel.hidden=Boolean(leveBox)||!items.length;
}

function renderWorkspaceMetrics(id, values) {
  const metrics = byId(id);
  for (const output of metrics.querySelectorAll('[data-metric]')) {
    balanceText(values[output.dataset.metric] ?? null, output);
  }
  metrics.hidden = false;
}

const statementColumnQueries = new Map();
const statementColumnFields = new Map();
let statementColumnTimer;
const invoiceColumnQueries = new Map();
const invoiceColumnFields = new Map();
function statementQuery() {
  const filters = new URLSearchParams();
  for (const [name, id] of [['account_id', 'filter-account'], ['category', 'filter-category']]) {
    if (byId(id).value) filters.set(name, byId(id).value);
  }
  if (byId('statement-order').value === 'asc') filters.set('order', 'asc');
  if (byId('cashflow-mode').checked) filters.set('include_planned', '1');
  for(const [name,query] of statementColumnQueries) filters.set(name,query);
  return filters.size ? '?' + filters : '';
}

let renderedStatementContext;

function ledgerSelectionKey(item) {
  if (item.occurrence) {
    const {kind, id, number} = item.occurrence;
    return JSON.stringify(['occurrence', kind, id, number, item.account_id]);
  }
  if (item.projected_invoice) return JSON.stringify(['invoice', item.card_id, item.account_id, item.invoice_due, item.state, item.day]);
  if (item.entry_id != null) return JSON.stringify(['entry', item.entry_id, item.account_id]);
  return JSON.stringify(['movement', item.id, item.account_id]);
}

async function refresh(options) {
  statementRequest?.abort();
  statementRequest=null;
  if (!workspace || !byId('month').value) return;
  const request = statementRequest = new AbortController();
  if (renderedLedgerBalanceRevision !== ledgerBalanceRevision) {
    void loadLists().catch(error=>{
      if(statementRequest===request && !byId('ledger-view').hidden)status(error.message);
    });
  }
  const singleAccount = Boolean(byId('filter-account').value);
  const base = `/api/workspaces/${workspace}`;
  try {
    const url = base + '/statement/' + byId('month').value + statementQuery();
    const context = JSON.stringify([accessGeneration,url]);
    const statement = await api(url,undefined,request.signal);
    if (statementRequest !== request) return;
    byId('entries').classList.toggle('single-account', singleAccount);
    renderSummary(statement);
    renderAttention(statement);
    const opening = byId('statement-opening');
    const lastDay = new Date(byId('month').value + '-01T00:00:00Z');
    lastDay.setUTCDate(0);
    const openingDay = new Intl.DateTimeFormat('pt-BR', {timeZone:'UTC',day:'2-digit',month:'2-digit',year:'numeric'}).format(lastDay);
    byId('statement-opening-date').textContent = 'Saldo anterior em ' + openingDay;
    const openingAmount = byId('statement-opening-amount');
    if (statement.summary?.previous == null || statement.previous_covered === false) {
      openingAmount.textContent = statement.summary?.previous == null
        ? 'Indisponível · confira as datas de abertura'
        : 'Sem histórico antes do início deste mês';
      openingAmount.classList.remove('negative');
    } else {
      signed(statement.summary.previous, openingAmount);
    }
    opening.hidden = false;
    const projected=byId('cashflow-mode').checked;
    byId('cashflow-mode-note').hidden=!projected;
    const balanceLabel=byId('entry-balance-label');
    balanceLabel.textContent=projected?'Saldo projetado':'Saldo';
    const balanceHint=projected?'Saldo projetado ao fim do dia, incluindo previstos':'Saldo realizado após o lançamento';
    balanceLabel.closest('th').title=balanceHint+' · '+columnWidthHint;
    const currentDateParts = new Intl.DateTimeFormat('en-CA', {
      timeZone: 'America/Sao_Paulo', year: 'numeric', month: '2-digit', day: '2-digit',
    }).formatToParts(new Date());
    const currentDatePart = type => currentDateParts.find(part => part.type === type).value;
    const overdueToday = `${currentDatePart('year')}-${currentDatePart('month')}-${currentDatePart('day')}`;
    const isOverdue = item => Boolean(['Previsto','Confirmado · previsto'].includes(item.state) &&
      item.day && !item.projected_invoice && item.day < overdueToday);
    const overdue = statement.rows.filter(isOverdue).length;
    const overdueWarning = byId('overdue-warning');
    overdueWarning.hidden = overdue === 0;
    overdueWarning.textContent = overdue ? `${overdue} lançamento(s) previsto(s) com data passada nesta lista. Revise e realize, reagende ou exclua conforme o caso.` : '';
    byId('empty').textContent = statementColumnQueries.size ? 'Nenhum lançamento corresponde aos filtros.' : 'Nenhum lançamento no período.';
    byId('empty').hidden = statement.rows.length !== 0;
    byId('entries').hidden = statement.rows.length === 0 && !statementColumnQueries.size;
    byId('truncated').hidden = !statement.truncated;
    byId('truncated').textContent = byId('statement-order').value === 'asc'
      ? 'Mostrando os 200 lançamentos mais antigos deste mês.'
      : 'Mostrando os 200 lançamentos mais recentes deste mês.';
    const tbody = byId('entries').tBodies[0];
    const categoryLabels = new Map((classifications?.categories ?? []).map(category => [category.id, category.label]));
    const contactNames = new Map((classifications?.contacts ?? []).map(contact => [contact.id, contact.name]));
    // r74: as marcações continuam após excluir, editar, conciliar ou recarregar o mesmo período/filtro.
    const selected = new Set(options?.preserveSelection !== false && renderedStatementContext === context
      ? getBulkSelection(byId('entries')).map(check => ledgerSelectionKey(check.bulkItem)) : []);
    tbody.replaceChildren();
    let levePreviousDay = null;
    for (const item of statement.rows) {
      if(item.day !== levePreviousDay){ const group=tbody.insertRow(); group.className='leve-day-heading'; const heading=document.createElement('th'); heading.scope='rowgroup'; heading.colSpan=100; heading.textContent=item.day.split('-').reverse().join('/'); group.append(heading); }
      const row = tbody.insertRow();
      if(item.day !== levePreviousDay) row.classList.add('leve-day-start'); else row.classList.add('leve-day-repeat');
      levePreviousDay = item.day;
      if (isOverdue(item)) row.classList.add("entry-overdue");
      const index = item.recurrence_index;
      const suffix = index ? ` (${index.number}/${index.total})` : '';
      // 1.0088 r37: série de valor variável prevista pela média das 3 últimas; avisa quando difere do valor da série.
      const averageChanged = item.variable_amount && item.series_cents != null && item.series_cents !== Math.abs(item.cents);
      const description = (item.is_transfer ? '⇄ ' : '') + item.description + suffix + (averageChanged ? (item.average_samples === 1 ? ' · valor da última' : ' · média das ' + (item.average_samples || 3) + ' últimas') : '');
      row.insertCell().textContent = item.day.split('-').reverse().join('/');
      const details = row.insertCell();
      details.className = 'entry-description';
      if (averageChanged) { row.classList.add('entry-variable-average'); details.title = 'Valor previsto atualizado pela média das ' + (item.average_samples || 3) + ' últimas ocorrências. Valor da série: ' + money.format(item.series_cents / 100) + '.'; }
      const investmentLock = item.investment_lock || null;
      // 08/12/2026: o IR da nota (locked=false) continua ligado ao investimento, mas se edita no Extrato.
      const ledgerLock = investmentLock && investmentLock.locked !== false ? investmentLock : null;
      const editable = !ledgerLock && !item.card_payment_id && (item.entry_id != null || item.occurrence);
      if (editable || investmentLock || item.projected_invoice || item.card_payment_id) {
        const link = document.createElement('button');
        link.type = 'button';
        link.className = 'entry-description-action';
        link.textContent = description;
        link.title = ledgerLock ? 'Abrir no investimento' : editable ? 'Editar lançamento' :
          item.card_payment_id ? 'Conferir pagamento registrado' : 'Abrir fatura de origem';
        link.setAttribute('aria-label', `${link.title}: ${item.description}`);
        link.addEventListener('click', () => {
          if (ledgerLock) openInvestmentFromEntry(ledgerLock);
          else if (editable) openStatementEntry(item, link);
          else if (item.card_payment_id) openPaymentCancel(item);
          else {
            showFinanceView('cards');
            showCardConsultation('card-statement-panel', {focus:true});
            loadCards(item.card_id, item.invoice_due ?? item.day);
          }
        });
        details.append(link);
      } else {
        details.textContent = description;
      }
      if (investmentLock) {
        const origin = document.createElement('small');
        origin.className = 'entry-investment-origin';
        origin.textContent = ledgerLock ? 'Gerado por investimento' : 'Gerado por investimento · editável aqui';
        origin.title = ledgerLock ? 'Altere, exclua ou estorne pela operação no investimento.'
          : 'O IR pode ser editado, excluído ou estornado no Extrato. ↗ abre a nota.';
        details.append(origin);
      }
      const category = categoryLabels.get(item.category_id);
      if(category)appendSecondary(details,'entry-category-mobile',category);
      const contactName = contactNames.get(item.contact_id);
      if(contactName)appendSecondary(details,'entry-contact-meta',contactName);
      if(item.account){
        const mobileAccount=document.createElement('small');mobileAccount.className='entry-account-mobile';
        mobileAccount.append(accountBankIdentity(statementAccounts.get(item.account) || item.account,item.account));details.append(mobileAccount);
      }
      if (item.balance != null) {
        const mobileBalance = document.createElement('small');
        mobileBalance.className = 'entry-balance-mobile';
        signed(item.balance, mobileBalance);
        mobileBalance.textContent = (projected ? 'Saldo projetado: ' : 'Saldo: ') + mobileBalance.textContent;
        details.append(mobileBalance);
      }
      const compactInfo=document.createElement('details');
      compactInfo.className='entry-compact-info';
      const compactSummary=document.createElement('summary');
      const metadata=[item.account,category,contactName].filter(Boolean).join(' · ');
      compactSummary.textContent=metadata||'Detalhes';
      const expanded=document.createElement('div');
      expanded.textContent=[description,metadata,details.querySelector('.entry-balance-mobile')?.textContent,
        details.querySelector('.entry-investment-origin')?.textContent].filter(Boolean).join(' · ');
      compactInfo.append(compactSummary,expanded);
      details.append(compactInfo);
      const classification = row.insertCell();
      classification.className = 'entry-category';
      classification.textContent = category ?? '—';
      const account = row.insertCell();
      account.className = 'entry-account';
      if(item.account) account.append(accountBankIdentity(statementAccounts.get(item.account) || item.account,item.account));
      const badge = document.createElement('span');
      badge.className = 'entry-state';
      badge.dataset.state = item.state;
      badge.textContent = isOverdue(item) ? item.state + " · vencido" : item.state;
      row.insertCell().append(badge);
      const value = row.insertCell();
      value.className = 'amount';
      signed(item.cents, value);
      const balance = row.insertCell();
      balance.className = 'amount entry-balance';
      if (item.balance == null) balance.textContent = '—';
      else signed(item.balance, balance);
      const actions = row.insertCell();
      actions.className = 'table-actions';
      const contact = row.insertCell();
      contact.className = 'entry-contact';
      contact.textContent = contactName ?? '—';
      appendBulkConference(row,item,item.bulk_entry_id).checked = selected.has(ledgerSelectionKey(item));
      if (investmentLock) {
        const open = document.createElement('button');
        open.type = 'button';
        open.className = 'icon entry-investment-open';
        open.textContent = '↗';
        open.title = 'Abrir no investimento';
        open.setAttribute('aria-label', 'Abrir no investimento: ' + item.description);
        open.addEventListener('click', () => openInvestmentFromEntry(investmentLock));
        actions.append(open);
      }
      if (ledgerLock) {
        const copy = document.createElement('button');
        copy.type = 'button';
        copy.className = 'icon';
        setUiGlyph(copy,'copy','⧉');
        copy.title = 'Clonar lançamento';
        copy.setAttribute('aria-label', 'Clonar lançamento: ' + item.description);
        copy.addEventListener('click', () => copyStatementEntry(item, copy));
        actions.append(copy);
      }
      if(item.reversal_reference && !ledgerLock) {
        const reversal = document.createElement('button');
        reversal.type = 'button';
        reversal.className = 'icon';
        setUiGlyph(reversal,'undo','↶');
        reversal.title = item.reversal_id ? 'Cancelar estorno' : 'Conferir estornos';
        reversal.setAttribute('aria-label',reversal.title + ': ' + item.description);
        reversal.addEventListener('click',()=>openLedgerReversal(item,reversal));
        actions.append(reversal);
      }
      if (editable) {
        const edit = document.createElement('button');
        edit.type = 'button';
        edit.className = 'icon';
        setUiGlyph(edit,'edit','✎');
        edit.title = 'Editar lançamento';
        edit.setAttribute('aria-label', 'Editar ' + item.description);
        edit.addEventListener('click', () => openStatementEntry(item, edit));
        actions.append(edit);
        const copy = document.createElement('button');
        copy.type = 'button';
        copy.className = 'icon';
        setUiGlyph(copy,'copy','⧉');
        copy.title = 'Clonar lançamento';
        copy.setAttribute('aria-label', 'Clonar lançamento: ' + item.description);
        copy.addEventListener('click', () => copyStatementEntry(item, copy));
        actions.append(copy);
      }
      // 1.0089 r2: lançamento gerado por compra, venda, resgate ou provento — editar e excluir abrem a operação de origem
      // em pop-up sobre o Extrato (posição, caixa e histórico continuam coerentes).
      if (ledgerLock && ledgerLock.operation_entry && window.terakronInvestmentChange) {
        const row = {entry_id: String(ledgerLock.operation_entry), label: 'Extrato', name: item.description};
        for (const [action, glyph, symbol, title] of [['edit','edit','✎','Corrigir a operação de origem'],['delete','delete','⌫','Excluir a operação de origem']]) {
          const button = document.createElement('button');
          button.type = 'button'; button.className = 'icon'; setUiGlyph(button, glyph, symbol);
          button.title = title; button.setAttribute('aria-label', title + ': ' + item.description);
          button.addEventListener('click', () => window.terakronInvestmentChange(row, action, async () => refresh()));
          actions.append(button);
        }
      }
      const deletionId=item.deletable_entry_id??item.entry_id;
      if (!ledgerLock && (deletionId || item.occurrence) && !item.card_payment_id) {
        const remove = document.createElement('button');
        remove.type = 'button'; remove.className = 'icon'; setUiGlyph(remove,'delete','⌫');
        remove.title = 'Excluir lançamento';
        remove.setAttribute('aria-label', 'Excluir ' + item.description);
        remove.addEventListener('click', () => deletionId
          ? openDeleteEntry({...item,entry_id:deletionId}, true) : openVirtualDeletion(item, remove));
        actions.append(remove);
      }
      if (item.card_payment_id) {
        const cancel = document.createElement('button');
        cancel.type = 'button';
        cancel.className = 'icon';
        cancel.textContent = '↶';
        cancel.title = 'Cancelar pagamento registrado';
        cancel.setAttribute('aria-label', cancel.title);
        cancel.addEventListener('click', () => openPaymentCancel(item));
        actions.append(cancel);
      }
    }
    renderedStatementContext = context;
    updateBulkConference(byId('entries'));
  } catch (error) {
    if (statementRequest !== request) return;
    if (error.status === 401) resetSession();
    status(error.message);
  }finally{if(statementRequest===request)statementRequest=null;}
}

const exportDialog = byId('export-dialog');
const exportDownload = byId('export-download');
const exportLayout = byId('export-layout'), exportScope = byId('export-scope');
let exportUrl = null,exportContext=null,exportRequest=null;

function clearExportDownload() {
  if (exportUrl) URL.revokeObjectURL(exportUrl);
  exportUrl = null;
  exportDownload.hidden = true;
  exportDownload.removeAttribute('href');
}

function clearExportRequest() {
  exportRequest?.abort();
  exportRequest=null;
}

function exportBusy(busy) {
  byId('export-progress').hidden=!busy;
  for(const control of exportDialog.querySelectorAll('button[data-format], select'))control.disabled=busy;
}

function refreshExportOptions() {
  const card=exportContext?.kind==='card';
  const showScope=card&&Boolean(exportContext.month)&&exportLayout.value==='spreadsheet';
  byId('export-scope-field').hidden=!showScope;
  const note=byId('export-scope-note');
  note.hidden=!card;
  note.textContent=showScope&&exportScope.value==='month'
    ? `Inclui apenas os lançamentos da fatura de ${exportContext.monthLabel.toLocaleLowerCase('pt-BR')}.`
    : card?'Inclui compras de todos os meses.':'';
  byId('export-error').hidden=true;
  clearExportDownload();
}

for(const select of [exportLayout,exportScope])select.addEventListener('change',refreshExportOptions);
exportDialog.addEventListener('close',()=>{
  if(exportDialog.open)return;
  clearExportRequest();clearExportDownload();exportContext=null;exportBusy(false);
});
const searchDialog = byId('movement-search-dialog');
let searchCursor = null;
let searchQuery = null;
let searchGeneration = 0;
let searchCatalogGeneration = 0;
function fillSearchSelect(id, items, emptyLabel, label = item => item.name) {
  const select = byId(id), previous = select.value;
  select.replaceChildren(new Option(emptyLabel, ''));
  for (const item of items) select.add(new Option(label(item), String(item.id)));
  if ([...select.options].some(option => option.value === previous)) select.value = previous;
}
function searchScopeChanged() {
  const form = byId('movement-search-form'), scope = form.elements.scope.value;
  const undated = scope === 'undated', planned = scope === 'planned';
  form.elements.start.disabled = form.elements.end.disabled = undated;
  form.elements.start.required = form.elements.end.required = planned;
  form.elements.movement_id.disabled = planned || undated;
  const state = byId('search-state'), previous = state.value;
  const options = scope === 'realized' ? [['','Todas'],['2','Confirmado'],['3','Conciliado']] : undated ? [['','Todas'],['0','A definir']] : [['','Todas'],['0','A definir · com estimativa'],['1','Previsto'],['2','Confirmado · previsto']];
  state.replaceChildren(...options.map(([value, text]) => new Option(text, value)));
  if (options.some(([value]) => value === previous)) state.value = previous;
  if (planned) {
    const month = byId('month').value || currentFinanceDay().slice(0, 7);
    const lastDay = new Date(Number(month.slice(0, 4)), Number(month.slice(5)), 0).getDate();
    if (!form.elements.start.value) form.elements.start.value = `${month}-01`;
    if (!form.elements.end.value) form.elements.end.value = `${month}-${String(lastDay).padStart(2, '0')}`;
  }
}
const movementSearchColumns=new Map();
let movementSearchColumnTimer;
function resetMovementSearchResults(){
  clearTimeout(movementSearchColumnTimer);
  searchGeneration++;
  searchCursor=null;
  searchQuery=null;
  const table=byId('movement-search-results'),more=byId('movement-search-more');
  table.hidden=true;
  table.tBodies[0].replaceChildren();
  more.hidden=true;
  more.disabled=false;
  byId('movement-search-form').querySelector('button.primary').disabled=false;
  byId('movement-search-status').textContent='Defina os filtros e selecione Buscar.';
}
byId('search-scope').addEventListener('change',()=>{
  byId('search-state').value='';
  searchScopeChanged();
});
for(const eventName of ['input','change']){
  byId('movement-search-form').addEventListener(eventName,event=>{
    if(!event.target.closest('#movement-search-results'))resetMovementSearchResults();
  });
}
byId('movement-search-open').addEventListener('click', async () => {
  const form = byId('movement-search-form');
  const owner=workspace, generation=++searchCatalogGeneration;
  form.reset();
  searchScopeChanged();
  resetMovementSearchResults();
  searchDialog.showModal();
  try {
    const base = `/api/workspaces/${owner}`;
    const [accounts, categories, contacts, methods] = await Promise.all(['accounts','categories','contacts','payment-methods'].map(resource => api(`${base}/${resource}`)));
    if (!searchDialog.open || workspace!==owner || generation!==searchCatalogGeneration) return;
    fillSearchSelect('search-account', accounts.filter(item => !item.card_id), 'Todas as contas', item => item.name + (item.active ? '' : ' (inativa)'));
    fillSearchSelect('search-category', [{id:'none',label:'Sem categoria'}, ...categories], 'Todas as categorias', item => item.label);
    fillSearchSelect('search-contact', [{id:'none',name:'Sem contato'},...contacts], 'Todos os contatos', item => item.name + (item.archived ? ' (arquivado)' : ''));
    fillSearchSelect('search-method', [{id:'none',name:'Sem meio de pagamento'},...methods], 'Todos os meios', item => item.name + (item.archived ? ' (arquivado)' : ''));
  } catch (error) {
    if(searchDialog.open && workspace===owner && generation===searchCatalogGeneration)byId('movement-search-status').textContent = error.message;
  }
});
document.querySelectorAll('[data-close]').forEach(button => button.addEventListener('click', () => byId(button.dataset.close).close()));
async function runMovementSearch(more = false, keepHeader = false) {
  clearTimeout(movementSearchColumnTimer);
  if (more && (!searchQuery || !searchCursor)) return;
  const generation = ++searchGeneration;
  const owner = workspace;
  const form = byId('movement-search-form'), submit = form.querySelector('button.primary');
  submit.disabled = true;
  byId('movement-search-more').disabled = true;
  byId('movement-search-status').textContent = 'Buscando…';
  if(!more){
    searchCursor=null;
    searchQuery=null;
    byId('movement-search-more').hidden=true;
    if(!keepHeader)byId('movement-search-results').hidden=true;
    byId('movement-search-results').tBodies[0].replaceChildren();
  }
  try {
    const filters = more ? searchQuery : new URLSearchParams();
    if (!more) {
      for (const [key, value] of moneyFormData(form)) {
        if (String(value).trim()) filters.set(key, String(value).trim());
      }
      for(const [key,field] of movementSearchColumns){
        if(field.value.trim())filters.set(key,field.value.trim());
      }
    }
    const params = new URLSearchParams(filters);
    if (more) {
      for (const [key, value] of Object.entries(searchCursor)) params.set(key, String(value));
    }
    const result = await api(`/api/workspaces/${owner}/movement-search?${params}`);
    if (generation !== searchGeneration || workspace !== owner || !searchDialog.open) return;
    searchQuery = filters;
    const table = byId('movement-search-results');
    table.hidden = false;
    const body = table.tBodies[0];
    if (!more) body.replaceChildren();
    for (const item of result.rows) {
      const row = body.insertRow();
      row.dataset.searchIdentity=String(item.search_key??item.id);
      row.insertCell().textContent = item.day ? item.day.split('-').reverse().join('/') : '—';
      const description=row.insertCell();
      const occurrenceMatch=/^([rt]):([1-9]\d*):([1-9]\d*)$/.exec(item.search_key||'');
      const editable=item.entry_id!=null||Boolean(occurrenceMatch);
      const hasReversal=item.reversal_id||item.has_linked_reversal;
      if(item.card_payment_id||hasReversal||editable){
        const edit=document.createElement('button');
        edit.type='button';edit.className='entry-description-action';
        edit.textContent=item.description||'—';
        edit.title=item.card_payment_id?'Conferir pagamento registrado':
          item.reversal_id?'Cancelar estorno':hasReversal?'Conferir estornos':'Editar lançamento';
        edit.setAttribute('aria-label',item.card_payment_id||hasReversal ? edit.title+': '+edit.textContent : 'Editar '+(item.description||'lançamento'));
        const target={...item,is_transfer:Boolean(item.transfer_id)||item.kind==='transfer',state:item.planned?({0:'A definir',1:'Previsto',2:'Confirmado · previsto'}[item.state]||'Previsto'):item.state===3?'Conciliado':'Confirmado'};
        if(occurrenceMatch)target.occurrence={kind:occurrenceMatch[1]==='t'?'transfer':item.kind,id:Number(occurrenceMatch[2]),number:Number(occurrenceMatch[3])};
        edit.addEventListener('click',()=>{
          if(item.card_payment_id)openPaymentCancel(item);
          else if(hasReversal)openLedgerReversal(item,edit);
          else openStatementEntry(target,edit);
        });
        description.append(edit);
      }else description.textContent=item.description||'—';
      // 1.0089 r11 (P_LOTE15_02): linha com apelido mostra a descrição gravada completa na dica.
      if(item.full_description){description.title=item.full_description;description.dataset.fullDescription=item.full_description;}
      row.insertCell().textContent = item.account || '—';
      row.insertCell().textContent = item.category || '—';
      row.insertCell().textContent = item.state_label || 'Realizado';
      const amount = row.insertCell(); amount.className = 'amount'; signed(item.cents, amount);
    }
    searchCursor = result.next;
    byId('movement-search-more').hidden = !searchCursor;
    byId('movement-search-status').textContent = body.rows.length ? `${body.rows.length} lançamento(s) encontrado(s).` : 'Nenhum lançamento encontrado.';
    return true;
  } catch (error) {
    if (generation !== searchGeneration || workspace !== owner || !searchDialog.open) return;
    if (error.status === 401) { resetSession(); return; }
    byId('movement-search-status').textContent = error.message;
  } finally {
    if (generation === searchGeneration) { submit.disabled = false; byId('movement-search-more').disabled = false; }
  }
}
async function refreshMovementSearch(previousGeneration) {
  if(!searchDialog.open||!searchQuery||searchGeneration!==previousGeneration)return;
  const table=byId('movement-search-results'),body=table.tBodies[0],viewport=table.closest('.table-wrap');
  const previousCount=body.rows.length,scrollTop=viewport?.scrollTop;
  const focused=document.activeElement;
  const focusKey=focused?.closest('tr')?.dataset.searchIdentity;
  let generation=searchGeneration+1;
  let loaded=await runMovementSearch(false,true);
  while(loaded&&searchDialog.open&&searchGeneration===generation&&searchCursor&&body.rows.length<previousCount){
    generation++;
    loaded=await runMovementSearch(true);
  }
  if(!loaded||searchGeneration!==generation)return;
  if(viewport)viewport.scrollTop=scrollTop;
  if(focusKey&&!focused.isConnected&&document.activeElement===document.body){
    const row=[...body.rows].find(item=>item.dataset.searchIdentity===focusKey);
    (row?.querySelector('button')??byId('movement-search-form').elements.q)?.focus({preventScroll:true});
  }
}
byId('movement-search-form').addEventListener('submit', event => { event.preventDefault(); runMovementSearch(); });
byId('movement-search-more').addEventListener('click', () => runMovementSearch(true));
searchDialog.addEventListener('close', () => {
  if(searchDialog.open)return;
  searchCatalogGeneration++;
  resetMovementSearchResults();
});
window.addEventListener('terakron:workspace',()=>{
  searchDialog.close();
  searchCatalogGeneration++;
  for(const field of movementSearchColumns.values())field.value='';
  byId('movement-search-form').reset();
  byId('search-state').value='';
  searchScopeChanged();
  fillSearchSelect('search-account',[],'Todas as contas');
  fillSearchSelect('search-category',[{id:'none',name:'Sem categoria'}],'Todas as categorias');
  fillSearchSelect('search-contact',[],'Todos os contatos');
  fillSearchSelect('search-method',[],'Todos os meios');
  resetMovementSearchResults();
});

let auditCursor = null;
let auditGeneration = 0;
const auditDialog=byId('audit-dialog');
const auditResults=byId('audit-results');
const auditStatus=byId('audit-status');
const auditMore=byId('audit-more');
let auditRequest=null;
function clearAuditHistory(){
  auditGeneration++;
  auditRequest?.abort();
  auditRequest=null;
  auditCursor=null;
  auditResults.replaceChildren();
  auditStatus.textContent='';
  auditMore.hidden=true;
  auditMore.disabled=false;
}
function textCell(row, value) { const cell = row.insertCell(); cell.textContent = value == null ? '—' : String(value); return cell; }
async function loadAudit(more = false) {
  const owner=workspace, generation=++auditGeneration;
  auditRequest?.abort();
  const request=auditRequest=new AbortController();
  const current=()=>owner===workspace&&generation===auditGeneration&&auditDialog.open;
  const params = new URLSearchParams();
  if (more && auditCursor) params.set('before', String(auditCursor));
  const query = params.size ? `?${params}` : '';
  auditStatus.textContent = 'Carregando histórico…';
  auditMore.disabled = true;
  try {
    const result = await api(`/api/workspaces/${owner}/audit${query}`,undefined,request.signal);
    if (!current()) return;
    let table = auditResults.querySelector('table');
    if (!more || !table) {
      auditResults.replaceChildren(); table = document.createElement('table');
      const head = table.createTHead().insertRow();
      for (const label of ['Quando','Autor','Item','Ação','Detalhes']) { const th = document.createElement('th'); th.scope = 'col'; th.textContent = label; head.append(th); }
      table.createTBody(); auditResults.append(table);
    }
    for (const item of result.rows) {
      const row = table.tBodies[0].insertRow();
      textCell(row, item.created_at ? new Date(item.created_at).toLocaleString('pt-BR',{timeZone:'America/Sao_Paulo'}) : '—');
      textCell(row, item.actor || '—'); textCell(row, item.entity || '—');
      textCell(row, `${item.operation || 'Alterado'} · ${item.action || 'registro'}`);
      const cell = row.insertCell(); const details = document.createElement('details'); const summary = document.createElement('summary'); summary.textContent = 'Ver campos'; details.append(summary);
      for (const [label, data] of [['Antes',item.before],['Depois',item.after]]) if (data) { const title = document.createElement('p'); title.textContent = label; const pre = document.createElement('pre'); pre.textContent = JSON.stringify(data, null, 2); details.append(title, pre); }
      cell.append(details);
    }
    auditCursor = result.next_before;
    auditMore.hidden = !auditCursor;
    auditStatus.textContent = result.rows.length ? `${result.rows.length} alteração(ões) nesta página.` : (more ? 'Não há alterações anteriores.' : 'Nenhuma alteração registrada.');
  } catch (error) {
    if (!current()) return;
    if (error.status === 401) { resetSession(); return; }
    auditStatus.textContent = error.message;
  } finally {
    if (current()) auditMore.disabled = false;
    if (auditRequest===request) auditRequest=null;
  }
}
byId('audit-open').addEventListener('click', () => { clearAuditHistory(); auditDialog.showModal(); loadAudit(); });
auditMore.addEventListener('click', () => loadAudit(true));
auditDialog.addEventListener('close', () => { if(!auditDialog.open)clearAuditHistory(); });
window.addEventListener('terakron:workspace',()=>{
  auditDialog.close();
  clearAuditHistory();
});
byId('export-statement').addEventListener('click', () => {
  clearExportRequest();
  exportContext={kind:'statement',workspace,month:byId('month').value};
  byId('export-title').textContent='Exportar extrato';
  byId('export-help').textContent='Lançamentos e previsões do mês com os filtros atuais. Escolha o formato e depois clique em Baixar.';
  exportBusy(false);
  refreshExportOptions();
  exportDialog.showModal();
});

async function downloadStatement(event) {
  const format = event.currentTarget.dataset.format;
  const excel = format === 'xlsx';
  const context=exportContext,activeWorkspace=context?.workspace,month=context?.month;
  if(!context||workspace!==activeWorkspace||exportRequest||context.kind==='statement'&&!month)return;
  const controller=new AbortController();
  const {signal}=controller;
  exportRequest=controller;
  exportBusy(true);
  const errorMessage = byId('export-error');
  errorMessage.hidden = true;
  clearExportDownload();
  try {
    const route = excel ? 'excel' : 'export';
    const layout=exportLayout.value;
    const invoice=context.kind==='card'&&layout==='spreadsheet'&&exportScope.value==='month'?month:null;
    const filters=new URLSearchParams(statementQuery());
    filters.set('layout',layout);
    const path = `/api/workspaces/${activeWorkspace}/${route}/${month}?${filters}`;
    let file;
    if(context.kind==='card'){
      const cardFilters=new URLSearchParams({format,layout});
      if(invoice)cardFilters.set('month',invoice);
      const response=await sendRequest(`/api/workspaces/${activeWorkspace}/card-export/${context.card_id}?${cardFilters}`,undefined,signal);
      const expected=excel?'spreadsheetml':'text/csv';if(!response.headers.get('Content-Type')?.includes(expected))throw new Error('O arquivo do cartão não está disponível.');file=await response.blob();
    }else if (excel) {
      const document = await api(path,undefined,signal);
      if (document.encoding !== 'base64' || typeof document.content !== 'string') throw new Error('O arquivo Excel não está disponível.');
      const bytes = Uint8Array.from(atob(document.content), character => character.charCodeAt(0));
      file = new Blob([bytes], {type:'application/octet-stream'});
    } else {
      const response = await sendRequest(path,undefined,signal);
      if (!response.headers.get('Content-Type')?.startsWith('text/csv')) throw new Error('O arquivo CSV não está disponível.');
      file = await response.blob();
    }
    if(signal.aborted||workspace!==activeWorkspace||exportContext!==context||!exportDialog.open)return;
    exportUrl = URL.createObjectURL(file);
    exportDownload.href = exportUrl;
    exportDownload.download = context.kind==='card'
      ? `compras_cartao_${context.card_id}${invoice?'_'+invoice:''}.${format}` : `extrato_${month}.${format}`;
    exportDownload.textContent = excel ? 'Baixar Excel' : 'Baixar CSV';
    exportDownload.hidden = false;
    exportDownload.focus();
  } catch (error) {
    if (signal.aborted || workspace !== activeWorkspace || exportContext !== context || !exportDialog.open) return;
    if (error.status === 401) {
      resetSession();
      status(error.message);
    } else {
      errorMessage.textContent = error.message;
      errorMessage.hidden = false;
    }
  } finally {
    if(exportRequest===controller){exportRequest=null;exportBusy(false);}
  }
}

for (const button of exportDialog.querySelectorAll('[data-format]')) {
  button.addEventListener('click', downloadStatement);
}

function moneyFormData(form){
  const data=new FormData(form);
  for(const input of form.querySelectorAll('input[inputmode="decimal"][name]')){
    if(input.disabled || !data.has(input.name) || !input.value.trim()) continue;
    try {
      data.set(input.name, MoneyInput.canonical(input.value));
    } catch (error) {
      error.field = input.name;
      throw error;
    }
  }
  return data;
}
const draftConflictDialog=byId('draft-conflict-dialog');
const draftConflictForms=new Set(['entry-form','account-form','purchase-form','budget-form','budget-schedule-form']);
let draftConflictField;
byId('draft-conflict-close').addEventListener('click',()=>draftConflictDialog.close());
draftConflictDialog.addEventListener('close',()=>{
  if(draftConflictDialog.open)return;
  const field=draftConflictField;
  draftConflictField=null;
  if(field?.isConnected&&field.closest('dialog')?.open&&!field.disabled)field.focus();
});

function showDraftConflict(form,message,field){
  if(!form.closest('dialog')?.open)return false;
  draftConflictField=field;
  byId('draft-conflict-title').textContent=form.id.startsWith('budget-')?'Meta incompatível':'Dados incompatíveis';
  byId('draft-conflict-message').textContent=message;
  if(!draftConflictDialog.open)draftConflictDialog.showModal();
  return true;
}

const ledgerEditorSubmissions=new WeakMap();
const workspaceSubmissions=new Map();
function bindSubmit(form, run, diagnostic = null) {
  let invalidField = null;
  function clearFieldError() {
    invalidField?.removeAttribute('aria-invalid');
    invalidField = null;
  }
  form.addEventListener('input', clearFieldError);
  form.addEventListener('reset', clearFieldError);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if(workspaceSubmissions.has(form))return;
    const owner=workspace,generation=accessGeneration;
    clearFieldError();
    const attempt = diagnostic?.begin();
    const controls = [...form.elements];
    const output = form.querySelector('.form-error');
    const priorDisabled = controls.map(control => control.disabled);
    let controlsRestored = false;
    const restoreControls = () => {
      if (controlsRestored) return;
      controls.forEach((control, index) => { control.disabled = priorDisabled[index]; });
      if(ledgerEditorSubmissions.get(form)===restoreControls)ledgerEditorSubmissions.delete(form);
      if(workspaceSubmissions.get(form)===restoreControls)workspaceSubmissions.delete(form);
      controlsRestored = true;
    };
    if (output) output.hidden = true;
    status();
    try {
      const data = Object.fromEntries(moneyFormData(form));
      if ('remember_template' in data) data.remember_template = true;
      controls.forEach(control => { control.disabled = true; });
      if(owner)workspaceSubmissions.set(form,restoreControls);
      if(form.id==='entry-form'||form.id==='account-form')ledgerEditorSubmissions.set(form,restoreControls);
      await run(data, restoreControls);
      diagnostic?.finish(attempt);
    } catch (error) {
      diagnostic?.finish(attempt, error);
      if(owner&&(workspace!==owner||accessGeneration!==generation))return;
      if (error.status === 401 && workspace) resetSession();
      if (output && (workspace || form.id === 'access-form' || form.id==='recovery-password-form')) {
        output.textContent = webErrorMessage({error:error.message,code:error.field?'202':undefined},error.status||400);
        if (error.balanceConfirmation) {
          const button = form.querySelector('button.primary');
          const previous = balanceConfirmations.get(form);
          balanceConfirmations.set(form, {token:error.balanceConfirmation,
            signature:pending.get(form)?.signature, label:previous?.label ?? button.textContent});
          for (const warning of error.balanceWarnings ?? []) {
            const note = document.createElement('span');
            const day = warning.day ? ' em ' + warning.day.split('-').reverse().join('/') : '';
            const amount = document.createElement('strong');
            signed(warning.cents, amount);
            note.append(' ' + warning.account + day + ': ', amount, '.');
            output.append(note);
          }
          button.textContent = 'Confirmar saldo negativo';
        } else {
          clearBalanceConfirmation(form);
        }
        const field = error.field && (controls.find(control => control.name === error.field) ??
          (['expected_day','realized_day','purchased'].includes(error.field) && controls.find(control => control.name === 'day')));
        let presented=false;
        if (field) {
          const editor = field.closest('.month-br-control')?.querySelector('.month-br-text') ?? field;
          if (editor.type !== 'hidden') {
            restoreControls();
            if (form.id === 'card-form' && editor.closest('#card-registration-opening')) {
              byId('card-registration-opening').open = true;
            }
            invalidField = field;
            field.setAttribute('aria-invalid', 'true');
            presented=!error.balanceConfirmation&&draftConflictForms.has(form.id)&&
              showDraftConflict(form,output.textContent,editor);
            if(!presented)editor.focus();
          }
        }
        output.hidden=presented;
      } else {
        status(error.message);
      }
    } finally {
      restoreControls();
      if(form.id==='access-form'){
        byId('password').disabled=['recovery-email-request','register','register-code'].includes(accessMode);
        byId('registration-email').disabled=accessMode!=='register';byId('invite').disabled=accessMode!=='register';byId('invite-consent').disabled=accessMode!=='register';
        byId('access-confirmation').disabled=!['recovery-password','register-password'].includes(accessMode);
        byId('signup-code').disabled=accessMode!=='register-code';
      }
    }
  });
}

async function readDialogPreview(dialog,current,restoreControls,request){
  const controller=new AbortController();
  const close=()=>{controller.abort();restoreControls();};
  for(const button of dialog.querySelectorAll('.close-dialog,.cancel'))button.disabled=false;
  dialog.addEventListener('close',close,{once:true});
  try{
    const result=await request(controller.signal);
    return current()?result:null;
  }catch(error){
    if(current()&&!controller.signal.aborted)throw error;
    return null;
  }finally{
    dialog.removeEventListener('close',close);
  }
}

async function saveCommand(form, route, data) {
  const signature = JSON.stringify([workspace, route, data]);
  let attempt = pending.get(form);
  if (attempt?.signature !== signature) {
    attempt = {signature, key: crypto.randomUUID()};
    pending.set(form,attempt);
  }
  const confirmation = balanceConfirmations.get(form);
  const payload = {...data, request_key:attempt.key};
  if (confirmation?.signature === signature) payload.balance_confirmation = confirmation.token;
  const result = await api(`/api/workspaces/${workspace}/${route}`, payload);
  if (pending.get(form)===attempt&&balanceConfirmations.get(form)===confirmation) {
    pending.delete(form);
    clearBalanceConfirmation(form);
  }
  return result;
}

function clearBalanceConfirmation(form) {
  const previous = balanceConfirmations.get(form);
  if (!previous) return;
  form.querySelector('button.primary').textContent = previous.label;
  balanceConfirmations.delete(form);
}

const financeViews = new Set(['ledger','budget','cards','investments','dashboard']);
const financeLocationKey = 'terakron.current-finance-view';
function readFinanceLocation(owner) {
  try {
    const state = JSON.parse(sessionStorage.getItem(financeLocationKey));
    if (state?.workspace === owner && financeViews.has(state.view)) return state;
  } catch {}
  return null;
}
window.addEventListener('pagehide', () => {
  if (!workspace) return;
  const view = [...financeViews].find(name => !byId(name+'-view').hidden);
  if (!view) return;
  const fields = {
    ledger:['month','filter-account','statement-order','filter-category','cashflow-mode'],
    cards:['card-select','card-invoice-month','card-statement-state','card-statement-order','card-statement-flow'],
    budget:['budget-month','budget-kind'],
    investments:[],dashboard:[],
  };
  const values = {};
  for (const id of fields[view]) {
    const field = byId(id);
    values[id] = field.type==='checkbox' ? String(field.checked) : (invoiceFilterDraft?.[id]??field.value);
  }
  if(view==='ledger')values.columnQueries=Object.fromEntries(statementColumnQueries);
  if(view==='budget'){
    values.openCategories=[...expandedBudgetCategories];
    values.openEntries=expandedBudgetEntryMonth===values['budget-month']?[...expandedBudgetEntries]:[];
  }
  if(view==='dashboard')window.dispatchEvent(new CustomEvent('terakron:save-dashboard',{detail:values}));
  if(view==='cards'){
    values.columnQueries=Object.fromEntries(invoiceColumnQueries);
    values.purchaseQueries=Object.fromEntries(purchaseHistoryQueries);
    values.paymentQueries=Object.fromEntries(paymentHistoryQueries);
    values.search=byId('card-statement-search').value;
    values.consultation=byId('card-consultations').querySelector('[aria-current="true"]')?.getAttribute('aria-controls');
  }
  try { sessionStorage.setItem(financeLocationKey,JSON.stringify({workspace,view,values})); } catch {}
});
function restoreFinanceQueries(values,queries,fields){
  for(const [name,field] of fields){
    const query=values?.[name];
    if(typeof query!=='string'||!query.trim()||query.length>field.maxLength||field.closest('th').classList.contains('column-user-hidden'))continue;
    queries.set(name,query);
    field.value=query;
    field.hidden=false;
  }
}
function restoreFinanceValues(values, ids) {
  for (const id of ids) {
    const node = byId(id);
    const value = values?.[id];
    if (!node || typeof value !== 'string') continue;
    if (node instanceof HTMLSelectElement) {
      if ([...node.options].some(option => option.value === value)) node.value = value;
    } else if (node.type==='checkbox') node.checked=value==='true';
    else if (/^\d{4}-(0[1-9]|1[0-2])$/.test(value)) node.value = value;
  }
}

function showFinanceView(view) {
  if (view!=='cards'&&!byId('cards-view').hidden) ++cardPurchaseActionGeneration;
  byId('investments-view').hidden=view!=='investments';
  byId('invest-open').setAttribute('aria-current',view==='investments'?'page':'false');
  for (const name of ['ledger','budget','cards','dashboard']) {
    byId(`${name}-view`).hidden = name !== view;
    byId(`show-${name}`).setAttribute('aria-current', name===view?'page':'false');
    const destination = menu.querySelector(`[data-menu-action="${name}"]`);
    if (name === view) destination.setAttribute('aria-current', 'page');
    else destination.removeAttribute('aria-current');
  }
  fitLedgerHeight();
}

const menu = byId('main-menu');

const svgNamespace = 'http://www.w3.org/2000/svg';
const uiIcons = {
  'rules-checklist': 'm3 6 1.5 1.5L7 5M10 6h11M3 12l1.5 1.5L7 11m3 1h11M3 18l1.5 1.5L7 17m3 1h11',
  'receipt-add': 'M4 2h11a2 2 0 0 1 2 2v16l-2-1.6-2.4 1.8-2.4-1.8-2.4 1.8-2.4-1.8L2 21V4a2 2 0 0 1 2-2z',
  menu: 'M4 5h16M4 12h11M4 19h16',
  minus: 'M5 12h14',
  outgoing: 'M6 18 18 6M8 6h10v10',
  close: 'm6 6 12 12M6 18 18 6',
  ledger: 'M5 4h14v16H5zM8 8h8M8 12h8m-8 4h5',
  card: 'M4 6h16v12H4zM4 10h16M7 15h4',
  budget: 'M4 19V5m0 14h16M8 16v-4m4 4V8m4 8v-6',
  analysis: 'M4 20V4M4 20h17M8 16v-5M13 16V7M18 16v-3',
  investments: 'm3 17 6-6 4 4 8-10M15 5h6v6',
  calendar: 'M5 6h14v14H5zM8 4v4m8-4v4M5 10h14m-10 4h2m2 0h2',
  bank: 'm3 9 9-5 9 5H3zm2 10h14M7 10v6m5-6v6m5-6v6',
  layers: 'm4 8 8-4 8 4-8 4-8-4zm0 5 8 4 8-4m-16 5 8 4 8-4',
  tag: 'M4 5h8l8 8-7 7-9-9V5zm4 3h.01',
  wallet: 'M19 8V6H5v12h14v-3m-6-7h8v7h-8V8zm3 3.5h.01',
  person: 'M4 20v-2a4 4 0 0 1 4-4h8a4 4 0 0 1 4 4v2M12 4a4 4 0 1 0 .01 8A4 4 0 0 0 12 4',
  upload: 'M12 16V4m-4 4 4-4 4 4M4 16v4h16v-4',
  download: 'M4 15v5h16v-5M12 4v11m-5-5 5 5 5-5',
  delete: 'M5 7h14M9 7V4h6v3M7 7l1 13h8l1-13m-7 3v7m4-7v7',
  history: 'M4 10a8 8 0 1 1 1 7M4 5v5h5m3-3v5l3 2',
  help: 'M12 3a9 9 0 1 0 .01 18A9 9 0 0 0 12 3m-2.5 6a2.5 2.5 0 0 1 5 0c0 2-2.5 2-2.5 4m0 3h.01',
  logout: 'M11 4H5v16h6m3-12 4 4-4 4m4-4H9',
  search: 'M10 4a6 6 0 1 0 .01 12A6 6 0 0 0 10 4m4.5 10.5L20 20',
  filter: 'M4 5h16l-6 7v6l-4 2v-8L4 5z',
  add: 'M5 12h14M12 5v14',
  edit: 'm5 15 10-10 4 4L9 19H5v-4zm8-8 4 4',
  copy: 'M9 9h11v11H9zM15 6V4H4v11h2',
  undo: 'M4 11h10a5 5 0 0 1 0 10M4 11l5-5m-5 5 5 5',
  check: 'm5 12 5 5 9-10',
  reconcile: 'm5 12 7-7 7 7-7 7-7-7z',
  left: 'm15 6-6 6 6 6',
  right: 'm9 6 6 6-6 6',
  archive: 'M4 5h16v4H4zM6 9v10h12V9m-8 4h4',
  'archive-drawers': 'M5.9 2.5h12.2a1.4 1.4 0 0 1 1.4 1.4v16.2a1.4 1.4 0 0 1-1.4 1.4H5.9a1.4 1.4 0 0 1-1.4-1.4V3.9a1.4 1.4 0 0 1 1.4-1.4zM5 12h14M9 6v2h6V6M9 15v2h6v-2'
};
const glyphIcons = {'✎':'edit','⧉':'copy','⌫':'delete','↺':'undo','↶':'undo','◇':'reconcile','✓':'check','ⓘ':'help'};
const toolbarIcons = {
  'menu-open':'menu','menu-close':'close','movement-search-open':'search','audit-open':'history',
  'export-statement':'download','import-statement':'upload','new-entry':'receipt-add','toggle-filters':'filter',
  'new-account':'add','new-card':'add','import-card-purchases':'upload','export-card-purchases':'download',
  'new-card-purchase':'receipt-add','manage-card-members':'person','edit-card-profile':'edit','app-help-open':'help'
};
const menuIcons = {
  'import-rules':'rules-checklist',
  dashboard:'analysis',investments:'investments',
  ledger:'ledger', cards:'card', budget:'budget', planned:'calendar', accounts:'bank',
  'card-catalog':'card', 'account-types':'layers', categories:'tag', 'payment-methods':'wallet',
  contacts:'person', import:'upload', deleted:'delete', audit:'history', profile:'person', help:'help', logout:'logout'
};

function addUiIcon(control, name) {
  if (!uiIcons[name]) return;
  const icon = document.createElementNS(svgNamespace,'svg');
  icon.classList.add('appearance-icon');
  icon.setAttribute('data-icon',name);
  icon.setAttribute('viewBox','0 0 24 24');
  icon.setAttribute('aria-hidden','true');
  icon.setAttribute('focusable','false');
  if(name==='rules-checklist'){
    icon.style.width='18px';icon.style.height='18px';icon.style.strokeWidth='1.6';
    icon.style.strokeLinecap='round';icon.style.strokeLinejoin='round';
  }
  if(name==='analysis'||name==='investments'){
    icon.style.width='16px';icon.style.height='16px';icon.style.strokeWidth='1.6';
    icon.style.strokeLinecap='round';icon.style.strokeLinejoin='round';
  }
  const path = document.createElementNS(svgNamespace,'path');
  path.setAttribute('d',uiIcons[name]);
  icon.append(path);
  if (name === 'receipt-add') {
    path.style.fill = 'white';
    path.style.stroke = 'none';
    const detail = (shape, attrs) => {
      const element = document.createElementNS(svgNamespace, shape);
      for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
      icon.append(element);
      return element;
    };
    const lines = detail('path', {d:'M6 6h6M6 9h8M6 12h5'});
    lines.style.stroke = 'var(--workspace-accent-ink)';
    lines.style.strokeWidth = '1.4';
    const badge = detail('circle', {cx:17.5,cy:17,r:5.5});
    badge.style.fill = '#ffad42';
    badge.style.stroke = 'var(--workspace-accent)';
    badge.style.strokeWidth = '1';
    const plus = detail('path', {d:'M14.8 17h5.4M17.5 14.3v5.4'});
    plus.style.stroke = '#193e35';
    plus.style.strokeWidth = '1.8';
  }
  control.prepend(icon);
}

function setUiGlyph(control, name, glyph = control.textContent) {
  if (!name) {
    control.textContent = glyph;
    return;
  }
  const legacy = document.createElement('span');
  legacy.className = 'appearance-legacy';
  legacy.setAttribute('aria-hidden','true');
  if (glyph === control.textContent && control.childElementCount) legacy.append(...control.childNodes);
  else legacy.textContent = glyph;
  control.replaceChildren(legacy);
  addUiIcon(control,name);
}


// Normalize icon-only controls when a dialog opens or its list is refreshed.
const dialogGlyphs = {...glyphIcons, '×':'close', '+':'add', '＋':'add',
  '▣':'archive', '♙':'person', '⌕':'search', '↗':'outgoing', '−':'minus'};
function formatDialogButton(button) {
  if (button.childElementCount) return;
  const glyph = button.textContent.trim();
  if (dialogGlyphs[glyph] && (button.title || button.hasAttribute('aria-label'))) {
    setUiGlyph(button, dialogGlyphs[glyph], glyph);
  }
}
for (const dialog of document.querySelectorAll('dialog')) {
  const updates = new MutationObserver(records => {
    for (const record of records) {
      if (record.target instanceof HTMLButtonElement) formatDialogButton(record.target);
      for (const node of record.addedNodes) {
        if (!(node instanceof HTMLElement)) continue;
        if (node.matches('button')) formatDialogButton(node);
        else node.querySelectorAll('button').forEach(formatDialogButton);
      }
    }
  });
  const refresh = () => {
    updates.disconnect();
    if (!dialog.open) return;
    dialog.querySelectorAll('button').forEach(formatDialogButton);
    updates.observe(dialog, {childList:true, subtree:true});
  };
  dialog.addEventListener('toggle', refresh);
  refresh();
}

for (const [id,name] of Object.entries(toolbarIcons)) setUiGlyph(byId(id),name);
for (const button of document.querySelectorAll('button[data-offset]')) {
  setUiGlyph(button, Number(button.dataset.offset) < 0 ? 'left' : 'right');
}
for (const button of menu.querySelectorAll('[data-menu-action]')) addUiIcon(button,menuIcons[button.dataset.menuAction]);
for (const [id,name] of [['show-ledger','ledger'],['show-budget','budget'],['show-cards','card'],['show-dashboard','analysis'],['invest-open','investments']]) {
  addUiIcon(byId(id),name);
}


for (const preference of ['layout', 'theme', 'density']) {
  const attribute = `data-${preference}-choice`;
  const options = [...menu.querySelectorAll(`[${attribute}]`)];
  const storageKey = `terakron.appearance.${preference}`;
  function apply(option) {
    document.documentElement.dataset[preference] = option.getAttribute(attribute);
    if(preference==='layout') syncLeveNoteNavigation();
    if(preference==='theme')document.querySelector('meta[name="theme-color"]').content=
      getComputedStyle(document.documentElement).getPropertyValue('--workspace-accent-ink').trim();
    byId(`${preference}-choice`).textContent = option.textContent;
    for (const button of options) button.setAttribute('aria-pressed', String(button === option));
    fitLedgerHeight();
  }
  let saved;
  try { saved = localStorage.getItem(storageKey); } catch {}
  const defaultChoice = {layout:'leve', theme:'mist'}[preference] ?? options[0].getAttribute(attribute);
  apply(options.find(option => option.getAttribute(attribute) === saved)
    ?? options.find(option => option.getAttribute(attribute) === defaultChoice));
  for (const option of options) option.addEventListener('click', () => {
    apply(option);
    try { localStorage.setItem(storageKey, option.getAttribute(attribute)); } catch {}
  });
}
let menuReturnFocus = null;
function closeMenu() {
  menu.hidden = true;
  byId('menu-backdrop').hidden = true;
  byId('menu-open').setAttribute('aria-expanded', 'false');
  menuReturnFocus?.focus();
}
function openMenu() {
  menuReturnFocus = document.activeElement;
  menu.hidden = false;
  byId('menu-backdrop').hidden = false;
  byId('menu-open').setAttribute('aria-expanded', 'true');
  byId('menu-close').focus();
}
for(const group of document.querySelectorAll('[data-menu-group]')){
  const key='terakron.menu.group.'+group.dataset.menuGroup;
  try{
    const saved=localStorage.getItem(key);
    if(saved==='open'||saved==='closed')group.open=saved==='open';
  }catch{}
  group.addEventListener('toggle',()=>{
    try{localStorage.setItem(key,group.open?'open':'closed');}catch{}
  });
}
byId('menu-open').addEventListener('click', openMenu);
byId('menu-close').addEventListener('click', closeMenu);
byId('menu-backdrop').addEventListener('click', closeMenu);
document.addEventListener('keydown', event => {
  if (menu.hidden) return;
  if (event.key === 'Escape') {
    event.preventDefault();
    closeMenu();
    return;
  }
  if (event.key !== 'Tab') return;
  const focusable = [...menu.querySelectorAll('button:not([disabled]), a[href], summary')]
    .filter(control => control.getClientRects().length);
  const first = focusable[0], last = focusable.at(-1);
  if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
});
byId('catalog-form').elements.kind.addEventListener('change', () => {
  const form = byId('catalog-form');
  if (form.dataset.catalog !== 'categories' || form.elements.category_id.value) return;
  const parent = form.elements.parent_id;
  parent.replaceChildren(new Option('Nenhuma · categoria principal', ''));
  for (const item of (classifications?.categories ?? []).filter(row => categorySupports(row,form.elements.kind.value) && row.parent_id === null && !row.unavailable)) parent.add(new Option(item.name, item.id));
});
let catalogVersion=0;
async function openCatalog(kind, record = null) {
  catalogVersion++;
  const form = byId('catalog-form');
  form.reset();
  byId('catalog-error').hidden = true;
  form.dataset.catalog = kind;
  const labels = {'account-types':['Tipos de conta','Crie ou renomeie tipos. A identidade das contas existentes é preservada.'],
    contacts:['Pagadores e recebedores','Cadastre seus contatos; edição e arquivamento preservam os vínculos históricos.'],
    'payment-methods':['Meios de pagamento','Escolha em quais tipos de lançamento cada meio poderá ser usado. Os vínculos antigos permanecem no histórico.'],
    categories:['Categorias e subcategorias','Edite e arquive categorias sem apagar lançamentos nem metas vinculadas.']};
  byId('catalog-title').textContent = labels[kind][0];
  byId('catalog-help').textContent = labels[kind][1];
  byId('catalog-records-title').textContent = 'Cadastrados';
  byId('catalog-kind-field').hidden = kind !== 'categories'||!record;
  byId('catalog-method-kinds').hidden = kind !== 'payment-methods';
  byId('catalog-parent-field').hidden = kind !== 'categories'||!record;
  const kindSelect = form.elements.kind;
  kindSelect.disabled = kind !== 'categories';
  kindSelect.replaceChildren(new Option('Despesas','expense'), new Option('Receitas','income'),new Option('Receitas e despesas','both'));
  for (const checkbox of form.querySelectorAll('[name="method_kind"]')) {
    const entryKind = entryCatalogKind === 'payment-methods' ? byId('entry-form').elements.kind.value : 'expense';
    checkbox.checked = record ? (record.kinds ?? []).includes(checkbox.value) : checkbox.value === entryKind;
  }
  for (const name of ['contact_id','method_id','category_id','type_id']) form.elements[name].disabled = !record;
  if (record) {
    form.elements.name.value = record.name;
    if (kind === 'contacts') form.elements.contact_id.value = record.id;
    if (kind === 'payment-methods') form.elements.method_id.value = record.id;
    if (kind === 'account-types') form.elements.type_id.value = record.id;
    if (kind === 'categories') {
      form.elements.category_id.value = record.id;
      form.elements.kind.value = record.scope??record.kind;
      form.elements.kind.disabled = record.parent_id!==null;
      const parent = form.elements.parent_id;
      const parents = (classifications?.categories ?? []).filter(row => categorySupports(row,record.kind) && row.parent_id === null && row.id !== record.id && (!row.unavailable || row.id === record.parent_id));
      parent.replaceChildren(new Option('Nenhuma · categoria principal', ''));
      for (const item of parents) parent.add(new Option(item.name, item.id));
      if (record.parent_id && !parents.some(row => row.id === record.parent_id)) parent.add(new Option(record.label.split(' / ')[0], record.parent_id));
      parent.value = record.parent_id ?? '';
    }
  }
  const nameField = form.elements.name;
  nameField.maxLength=kind==='contacts'?120:80;
  const createCategory=kind==='categories'&&!record;
  nameField.closest('label').hidden=createCategory;
  nameField.disabled=createCategory;
  byId('catalog-submit').hidden=createCategory;
  byId('catalog-new-category').hidden=!createCategory;
  byId('catalog-records-title').textContent = record ? 'Editando cadastro' : 'Cadastrados';
  nameField.closest('label').firstChild.textContent = record ? 'Nome atual ' : 'Novo nome ';
  byId('catalog-items').replaceChildren();
  byId('catalog-items').hidden=kind==='categories';
  byId('category-general-wrap').hidden=kind!=='categories';
  byId('category-general-rows').replaceChildren();
  const records = kind === 'account-types' ? accountTypes : kind === 'categories' ? (classifications?.categories ?? []) :
    kind === 'contacts' ? (classifications?.contacts ?? []) : (classifications?.methods ?? []);
  for (const item of records) {
    const line = document.createElement('li');
    line.className = 'catalog-item';
    const text = document.createElement('span');
    text.textContent = (kind === 'categories' ? item.label + (item.kind === 'income' ? ' · Receita' : ' · Despesa') : item.name) +
      (item.archived ? ' · Arquivado' : '');
    const actions = document.createElement('span');
    actions.className = 'catalog-actions';
    if (kind !== 'account-types' || item.editable) {
      const edit = document.createElement('button');
      edit.type = 'button'; setUiGlyph(edit,'edit','✎'); edit.title = 'Editar'; edit.setAttribute('aria-label', 'Editar ' + (item.name ?? item.label));
      edit.addEventListener('click', () => openCatalog(kind, item));
      actions.append(edit);
    }
    if(kind==='account-types'&&item.id.startsWith('custom_')){
      const remove=document.createElement('button');
      remove.type='button';remove.textContent='⌫';remove.title='Migrar contas e excluir '+item.name;
      remove.setAttribute('aria-label',remove.title);
      remove.addEventListener('click',()=>openAccountTypeMigration(item));
      actions.append(remove);
    }
    const customAccountType = kind === 'account-types' && item.id.startsWith('custom_');
    if (customAccountType || kind === 'contacts' || kind === 'categories' || kind === 'payment-methods') {
      const toggle = document.createElement('button');
      toggle.type = 'button'; toggle.textContent = item.archived ? '↶' : '▣';
      if (customAccountType && !item.archived) {
        toggle.replaceChildren();
        addUiIcon(toggle, 'archive-drawers');
      }
      toggle.title = item.archived ? 'Reativar' : 'Arquivar';
      toggle.setAttribute('aria-label', toggle.title + ' ' + (item.name ?? item.label));
      toggle.addEventListener('click', async () => {
        const owner=workspace,session=accessGeneration,opening=catalogVersion;
        const sameSession=()=>workspace===owner&&accessGeneration===session;
        const current=()=>sameSession()&&opening===catalogVersion&&byId('catalog-dialog').open;
        const errorBox = byId('catalog-error');
        errorBox.hidden = true;
        toggle.disabled = true;
        const route = customAccountType ? 'account-type-archive' : kind === 'contacts' ? 'contact-archive' : kind === 'categories' ? 'category-archive' : 'payment-method-archive';
        const identity = customAccountType ? {type_id:item.id} : kind === 'contacts' ? {contact_id:item.id} : kind === 'categories' ? {category_id:item.id} : {method_id:item.id};
        try {
          await saveCommand(form, route, {...identity, archived:!item.archived});
          if(!sameSession())return;
          await loadLists(true);
          if(!current())return;
          await openCatalog(kind);
          if(sameSession())status(item.archived ? 'Cadastro reativado.' : 'Cadastro arquivado.');
        } catch (error) {
          if(current()){
            errorBox.textContent = error.message;
            errorBox.hidden = false;
          }
        } finally {
          toggle.disabled = false;
        }
      });
      if (kind === 'payment-methods' && item.archived && item.name.normalize('NFD').replace(/[\u0300-\u036f]/g,'').trim().toLowerCase().replace(/\s+/g,' ') === 'cartao de credito') {
        const note=document.createElement('small');
        note.textContent='Histórico. Para uma nova compra, escolha o cartão no lançamento.';
        actions.append(note);
      } else actions.append(toggle);
    }
    if(kind==='categories'){
      const review=document.createElement('button');
      review.type='button';review.className='category-remove';review.title='Excluir '+item.label;
      review.setAttribute('aria-label',review.title);
      addUiIcon(review,'delete');
      window.terakronCategoryRecords=records;
      review.addEventListener('click',()=>openCategoryRemovalPreview(item,records));
      actions.append(review);
      const row=byId('category-general-rows').insertRow();
      const parent=records.find(category=>category.id===item.parent_id);
      for(const value of [parent?.name??item.name,parent?item.name:'—',item.scope==='both'?'Receitas e despesas':item.kind==='income'?'Receita':'Despesa',
        item.archived?'Arquivada':item.unavailable?'Principal arquivada':'Ativa'])row.insertCell().textContent=value;
      row.insertCell().append(actions);
    }else{
      line.append(text, actions);
      byId('catalog-items').append(line);
    }
  }
  byId('catalog-submit').textContent = record ? 'Salvar alterações' : 'Adicionar cadastro';
  if (!byId('catalog-dialog').open) byId('catalog-dialog').showModal();
}
byId('catalog-dialog').addEventListener('close', () => {
  catalogVersion++;
  if (entryCatalogKind && byId('entry-dialog').open) renderClassifications();
  entryCatalogKind = null;
});
for (const [button, kind] of [['entry-add-contact','contacts'], ['entry-add-method','payment-methods']]) {
  byId(button).addEventListener('click', async () => {
    entryCatalogKind = kind;
    const draft=kind==='contacts'?byId(button).contactPicker?.draftName()||'':'';
    try { await openCatalog(kind);if(draft){byId('catalog-form').elements.name.value=draft;byId('catalog-form').elements.name.focus();} }
    catch (error) { entryCatalogKind = null; status(error.message); }
  });
}
for(const [button,formId] of [['entry-add-category','entry-form'],['purchase-add-category','purchase-form']]){
  byId(button).addEventListener('click',()=>{
    const form=byId(formId),kind=formId==='purchase-form'?'expense':form.elements.kind.value;
    const select=form.elements.category_id;
    const previous=select.value;
    const selected=classifications?.categories.find(item=>String(item.id)===previous&&!item.unavailable);
    openNewCategory({kind,name:byId(button).contactPicker?.draftName()||'',parentId:selected?.parent_id??selected?.id,
      onSaved(saved){
        if(!form.closest('dialog').open||select.value!==previous||saved.kind!==kind)return;
        if(formId==='purchase-form')fillCardClassifications(form);
        else renderClassifications();
        select.value=String(saved.id);
        select.dispatchEvent(new Event('change',{bubbles:true}));
      }
    });
  });
}
byId('catalog-new-category').addEventListener('click',()=>openNewCategory({
  onSaved(){if(byId('catalog-dialog').open)return openCatalog('categories');}
}));
const deletedDialog=byId('deleted-dialog');
let deletedGeneration=0;
let deletedRequest=null;
function clearDeletedEntries(){
  ++deletedGeneration;
  deletedRequest?.abort();
  deletedRequest=null;
  byId('deleted-results').replaceChildren();
  byId('deleted-status').textContent='';
}
deletedDialog.addEventListener('close',()=>{if(!deletedDialog.open)clearDeletedEntries();});
async function loadDeletedEntries() {
  const owner=workspace,session=accessGeneration,generation=++deletedGeneration;
  deletedRequest?.abort();
  const request=deletedRequest=new AbortController();
  const current=()=>workspace===owner&&session===accessGeneration&&generation===deletedGeneration&&deletedDialog.open;
  let result;
  try{
    result=await api(`/api/workspaces/${owner}/deleted`,undefined,request.signal);
  }catch(error){
    if(current()){
      if(error.status===401)resetSession();
      else byId('deleted-status').textContent=error.message;
    }
    return;
  }finally{if(deletedRequest===request)deletedRequest=null;}
  if(!current())return;
  const list = byId('deleted-results'); list.replaceChildren();
  byId('deleted-status').textContent = result.rows.length ?
    (result.truncated ? 'Mostrando os 200 mais recentes.' : '') : 'Nenhum lançamento avulso excluído.';
  for (const item of result.rows) {
    const row = document.createElement('li');
    const label = document.createElement('span');
    label.textContent = `${item.day ? item.day.split('-').reverse().join('/') : 'Sem data'} · ${item.description} · ${item.account}`;
    const restore = document.createElement('button'); restore.type = 'button'; restore.className = 'icon';
    restore.textContent = '↶'; restore.title = 'Restaurar lançamento';
    restore.setAttribute('aria-label', 'Restaurar ' + item.description);
    restore.addEventListener('click', () => { deletedDialog.close(); openDeleteEntry(item, false); });
    row.append(label, restore); list.append(row);
  }
}

function openDeleteEntry(item, deleting, virtual=null) {
  ++ledgerActionGeneration;
  deleteEntryContext={virtual,owner:workspace,session:accessGeneration};
  const form = byId('delete-entry-form'); clearBalanceConfirmation(form);
  form.querySelector('.form-error').hidden = true;
  form.elements.entry_id.value = item.entry_id ?? item.id;
  form.elements.expected_revision.value = item.revision;
  form.elements.deleted.value = deleting ? 'true' : 'false';
  const reconciled=deleting&&(item.state===3||item.state==='Conciliado');
  byId('delete-entry-reconciliation').hidden=!reconciled;
  form.elements.confirm_reconciled.disabled=!reconciled;
  form.elements.confirm_reconciled.value=reconciled?'true':'';
  byId('delete-entry-title').textContent = reconciled?'Você realmente quer excluir?':deleting?'Excluir lançamento?':'Restaurar lançamento?';
  const transferNote = item.is_transfer || item.kind === 'transfer' ? ' A operação é uma transferência: origem e destino serão atualizados juntos.' : '';
  byId('delete-entry-description').textContent = `${item.description}. ${deleting ? "Ao confirmar, o lançamento sairá do extrato ativo e seu efeito realizado será retirado do saldo." : "Ao confirmar, o lançamento voltará ao extrato e seu efeito realizado será reposto no saldo."}${transferNote} O histórico será preservado.`;
  form.querySelector('button.primary').textContent = reconciled?'Confirmar':deleting?'Excluir':'Restaurar';
  byId('delete-entry-dialog').showModal();
}

async function openVirtualDeletion(item, button) {
  const owner=workspace,session=accessGeneration,generation=++ledgerActionGeneration;
  const current=()=>workspace===owner&&accessGeneration===session&&generation===ledgerActionGeneration&&
    button.isConnected&&!byId('delete-entry-dialog').open;
  const {kind, id, number} = item.occurrence;
  button.disabled = true;
  try {
    const detail = await api(`/api/workspaces/${owner}/occurrence/${kind}/${id}/${number}`);
    if(!current())return;
    if (detail.deleted) { status('A ocorrência mudou. Atualize o extrato antes de excluir.'); return; }
    const virtual=detail.id==null?{recurrence_id:id,number,occurrence_kind:kind,
      occurrence_signature:detail.occurrence_signature,expected_revision:detail.revision}:null;
    openDeleteEntry({...item,entry_id:detail.id??0,revision:detail.revision},true,virtual);
  } catch (error) {
    if(current()){
      if(error.status===401)resetSession();
      status(error.message);
    }
  } finally { button.disabled = false; }
}
byId('delete-entry-dialog').addEventListener('close',event=>{
  if(!event.currentTarget.open)deleteEntryContext=null;
});
bindSubmit(byId('delete-entry-form'), async data => {
  const context=deleteEntryContext;
  if(!context)return;
  const dialog=byId('delete-entry-dialog');
  const sameSession=()=>workspace===context.owner&&accessGeneration===context.session;
  const current=()=>dialog.open&&deleteEntryContext===context&&sameSession();
  const form = byId('delete-entry-form');
  data.entry_id = Number(data.entry_id); data.expected_revision = Number(data.expected_revision);
  data.deleted = data.deleted === 'true';
  if('confirm_reconciled' in data)data.confirm_reconciled=Boolean(data.confirm_reconciled);
  try{
    if(context.virtual)await saveCommand(form,'delete-occurrence',context.virtual);
    else await saveCommand(form,'delete-entry',data);
  }catch(error){
    if(current())throw error;
    return;
  }
  if(!sameSession())return;
  if(current())dialog.close();
  status(data.deleted?'Lançamento excluído.':'Lançamento restaurado.');
  await loadLists();if(sameSession())await refresh();
});

const institutionBrands = {
  'banco-do-brasil':{name:'Banco do Brasil',pattern:/\b(?:banco do brasil|bb|ourocard)\b/,
    codes:['00000000','06043050','30822936','24933830','31546476']},
  bradesco:{name:'Bradesco',pattern:/\bbradesco\b/,
    codes:['60746948','06271464','07207996','33147315','52568821','47509120','61855045','58229246']},
  itau:{name:'Itaú',pattern:/\b(?:itau|itaubank|itaucard|unibanco)\b/,
    codes:['60701190','60394079','61190658','00000776','61194353','60872504','42421776']},
  btg:{name:'BTG Pactual',pattern:/\bbtg\b/,codes:['30306294','29650082','43815158','59281253']},
  xp:{name:'XP',pattern:/\bxp\b/,codes:['33264668','02332886','44475245','05389174']},
  bybit:{name:'Bybit',pattern:/\bbybit\b/,codes:['bybit']},
};
const foldInstitutionName=name=>name.normalize('NFD').replace(/\p{M}/gu,'').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim();
function identifyAccountBank(account) {
  const name = typeof account === 'string' ? account : account?.name ?? '';
  const explicit = typeof account === 'object' && account?.institution_code;
  const folded = foldInstitutionName(name);
  const matches = Object.entries(institutionBrands).filter(([,brand])=>explicit ? brand.codes.includes(explicit) : brand.pattern.test(folded));
  return matches.length===1 ? matches[0][0] : null;
}

function appendInstitutionIcon(container, account) {
  const bank=identifyAccountBank(account);
  if (!bank) {addUiIcon(container,'bank');return;}
  const image=document.createElement('img');
  image.className='account-bank-icon';
  image.alt='';
  image.addEventListener('error',()=>{
    if(image.parentNode===container){image.remove();addUiIcon(container,'bank');container.prepend(container.lastChild);}
  },{once:true});
  image.src='/bank-logos/'+bank+'.png';
  container.prepend(image);
}

function accountBankIdentity(account, label) {
  const identity = document.createElement('span');
  identity.className = 'account-bank-identity';
  appendInstitutionIcon(identity,account);
  identity.append(label);
  return identity;
}

function renderInstitutionSelect(select,account){
  const mark=select.parentElement.querySelector(':scope > .account-select-mark');
  if(!mark)return;
  if(CSS.supports('appearance','base-select')){
    select.classList.add('institution-options');
    for(const option of select.options){
      if(!option.value||option.querySelector('.account-bank-identity'))continue;
      const name=option.textContent;
      option.replaceChildren(accountBankIdentity(statementAccounts.get(name)||name,name));
    }
  }
  mark.hidden=!account;
  mark.replaceChildren();
  if(account)appendInstitutionIcon(mark,account);
}

let institutionDirectory;
let institutionNames=new Map();
function loadInstitutionDirectory(){
  institutionDirectory ??= fetch('/financial-institutions.json').then(response=>{
    if(!response.ok)throw new Error('Lista de instituições indisponível.');
    return response.json();
  }).then(directory=>{
    for(const {name} of directory.institutions)institutionNames.set(foldInstitutionName(name),name);
    return directory.institutions;
  }).catch(error=>{
    institutionDirectory=null;
    throw error;
  });
  return institutionDirectory;
}

function renderAccountBank() {
  const fields = byId('account-form').elements;
  const name = fields.name.value;
  const selected = fields.institution_code.selectedOptions[0];
  const account = {name,institution_code:fields.institution_code.value};
  const bank = identifyAccountBank(account);
  const institution = account.institution_code ? selected?.textContent :
    institutionBrands[bank]?.name || institutionNames.get(foldInstitutionName(name));
  const output = byId('account-bank-detection');
  output.hidden = !name.trim();
  output.replaceChildren();
  if (!output.hidden) output.append(accountBankIdentity(account,institution || 'Ícone genérico de conta'));
}
byId('account-form').elements.name.addEventListener('input',renderAccountBank);
byId('account-form').elements.institution_code.addEventListener('change',renderAccountBank);

let accountCatalogRequest=null;
byId('account-catalog-dialog').addEventListener('close',event=>{
  if(!event.currentTarget.open)accountCatalogRequest?.abort();
});
async function openAccountCatalog() {
  const dialog=byId('account-catalog-dialog'), list=byId('account-catalog-items'), error=byId('account-catalog-error');
  const currentWorkspace=workspace;
  accountCatalogRequest?.abort();
  const request=accountCatalogRequest=new AbortController();
  const current=()=>workspace===currentWorkspace&&dialog.open&&accountCatalogRequest===request&&!request.signal.aborted;
  list.replaceChildren(); error.hidden=true;
  dialog.showModal(); list.textContent='Carregando contas…';
  try {
    const accounts=await api(`/api/workspaces/${currentWorkspace}/accounts`,undefined,request.signal);
    if (!current()) return;
    list.replaceChildren();
    for (const account of accounts.filter(row=>!row.card_id)) {
      const row=document.createElement('li');row.className='catalog-item';
      const label=document.createElement('span');label.textContent=account.name+(account.active?'':' · Inativa');
      const balance=document.createElement('strong');signed(account.cents,balance);
      const actions=document.createElement('span');actions.className='catalog-actions';
      const edit=document.createElement('button');edit.type='button';edit.className='icon';edit.textContent='✎';
      edit.title='Editar conta';edit.setAttribute('aria-label','Editar cadastro da conta '+account.name);
      edit.addEventListener('click',()=>{dialog.close();openAccount(account);});
      const archive=document.createElement('button');archive.type='button';archive.className='icon';archive.textContent=account.active?'▣':'↶';
      archive.title=account.active?'Inativar conta':'Reativar conta';archive.setAttribute('aria-label',archive.title+' '+account.name);
      archive.addEventListener('click',()=>{dialog.close();openAccountArchive(account);});
      actions.append(edit,archive);
      row.append(accountBankIdentity(account,label),balance,actions);
      list.append(row);
    }
    if (!list.children.length) list.textContent='Nenhuma conta cadastrada.';
  } catch(failure) {if(current()){list.replaceChildren();error.textContent=failure.message;error.hidden=false;}}
  finally{if(accountCatalogRequest===request)accountCatalogRequest=null;}
}
byId('account-catalog-new').addEventListener('click',()=>{byId('account-catalog-dialog').close();openAccount();});
let menuDestinationVersion=0;
async function openMenuDestination(action) {
    const owner=workspace,session=accessGeneration,version=++menuDestinationVersion;
    if (action === 'help') {
      closeMenu();
      byId('app-help-open').click();
      return;
    }
    if (document.body.classList.contains('import-active')) {
      if (action === 'import') {
        closeMenu();
        return;
      }
      byId('import-back').click();
      if (document.body.classList.contains('import-active')) { closeMenu(); return; }
    }
    closeMenu();
    if (action === 'logout') {
      byId('logout').click();
    } else if (action==='import-rules'){await loadImportUi();await window.TeraKronImportRules.open();
    } else if (action==='investments'){byId('invest-open').click();
    } else if (action==='reports'){
      await openFinancialReports();
    } else if (action==='profile'){
      await openProfile();
    } else if (action === 'card-catalog') {
      await openCardCatalog();
    } else if (action === 'accounts') {
      await openAccountCatalog();
    } else if (['ledger', 'budget', 'cards','dashboard'].includes(action)) {
      byId(`show-${action}`).click();
    } else if (action === 'planned') {
      showFinanceView('ledger');
      byId('movement-search-form').reset();
      byId('search-scope').value = 'planned';
      byId('movement-search-open').click();
      byId('movement-search-form').requestSubmit();
    } else if (action === 'import') {
      showFinanceView('ledger');
      byId('import-statement').click();
    } else if (action === 'deleted') {
      clearDeletedEntries();
      deletedDialog.showModal();
      await loadDeletedEntries();
    } else if (action === 'audit') {
      byId('audit-open').click();
    } else if (action === 'account-types' || action === 'contacts' || action === 'payment-methods' || action === 'categories') {
      const current=()=>owner===workspace&&session===accessGeneration&&version===menuDestinationVersion;
      try{
        await loadLists(true);
        if(current())await openCatalog(action);
      }catch(error){
        if(current())throw error;
      }
    }
}
const menuLinks = new Map([...menu.querySelectorAll('a[data-menu-action]:not([hidden])')]
  .map(link => [link.hash, link.dataset.menuAction]));
for(const link of document.querySelectorAll('.workspace-tabs > a[href]')){
  const destination=link.hash.slice('#menu-'.length);
  menuLinks.set(link.hash,destination);
}
for (const item of menu.querySelectorAll('[data-menu-action]')) {
  item.addEventListener('click', event => {
    if (item.matches('a[href]')) {
      if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey ||
          event.shiftKey || event.altKey) return;
      event.preventDefault();
    }
    if (workspace) openMenuDestination(item.dataset.menuAction).catch(error => status(error.message));
  });
}
bindSubmit(byId('catalog-form'), async (data, restoreControls) => {
  const form = byId('catalog-form');
  const dialog = byId('catalog-dialog');
  const owner=workspace,session=accessGeneration,version=catalogVersion;
  const current=()=>workspace===owner&&accessGeneration===session;
  const stillOpen=()=>current()&&catalogVersion===version&&dialog.open;
  const kind = form.dataset.catalog;
  const editing = kind === 'account-types' ? Boolean(data.type_id) : kind === 'contacts' ? Boolean(data.contact_id) : kind === 'payment-methods' ? Boolean(data.method_id) : Boolean(data.category_id);
  let route;
  if (kind === 'account-types') {
    delete data.contact_id; delete data.method_id; delete data.category_id; delete data.parent_id; delete data.kind; delete data.method_kind;
    if (editing) { route = 'account-type-edit'; }
    else { delete data.type_id; route = 'account-types'; }
  } else if (kind === 'contacts') {
    delete data.kind; delete data.method_id; delete data.category_id; delete data.parent_id; delete data.type_id; delete data.method_kind;
    if (editing) { data.contact_id = Number(data.contact_id); route = 'contact-edit'; }
    else { delete data.contact_id; route = 'contacts';if((entryCatalogKind==='contacts'&&byId('entry-dialog').open)||(cardCatalogContext?.kind==='contacts'&&cardCatalogContext.form.closest('dialog')?.open))data.match_existing=true; }
  } else if (kind === 'payment-methods') {
    delete data.contact_id; delete data.category_id; delete data.parent_id; delete data.type_id;
    data.kinds = [...form.querySelectorAll('[name="method_kind"]:checked')].map(control => control.value);
    delete data.kind; delete data.method_kind;
    if (editing) { data.method_id = Number(data.method_id); delete data.kind; route = 'payment-method-edit'; }
    else { delete data.method_id; route = 'payment-methods'; }
  } else {
    delete data.contact_id; delete data.method_id; delete data.type_id; delete data.method_kind;
    data.parent_id = data.parent_id ? Number(data.parent_id) : null;
    if (editing) { data.category_id = Number(data.category_id); route = 'category-edit'; }
    else { delete data.category_id; data.kind = form.elements.kind.value || 'expense'; route = 'categories'; }
  }
  let saved;
  try{saved=await saveCommand(form,route,data);}
  catch(error){
    // r72: renomear para um nome que já existe no mesmo nível oferece fundir as duas categorias.
    const fold=s=>String(s||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').trim().toLowerCase().replace(/\s+/g,' ');
    const all=window.terakronCategoryRecords||[];
    const source=route==='category-edit'&&/Já existe uma categoria com esse nome/.test(error.message)&&all.find(row=>row.id===data.category_id);
    const twin=source&&all.find(row=>row.id!==source.id&&(row.parent_id??null)===(source.parent_id??null)&&fold(row.name)===fold(data.name)&&!row.archived);
    if(twin&&stillOpen()&&confirm('Já existe a categoria "'+twin.label+'".\n\nQuer fundir "'+source.label+'" nela? Os lançamentos e as subcategorias passam para "'+twin.label+'" (subcategorias com o mesmo nome são unidas). Antes de gravar você confere o impacto; é feito backup.')){
      form.closest('dialog')?.close();
      openCategoryRemovalPreview(source,all,twin.id);
      return;
    }
    if(stillOpen())throw error;return;
  }
  if(!current())return;
  await loadLists(true);
  if (kind === 'categories'&&current()) await loadBudget();
  if(!stillOpen())return;
  if(cardCatalogContext?.kind===kind&&!editing){
    const context=cardCatalogContext;fillCardClassifications(context.form);const select=context.form.elements[context.field];const selectable=[...select.options].some(o=>o.value===String(saved.id));if(selectable){select.value=String(saved.id);if(kind==='contacts'||kind==='categories')select.dispatchEvent(new Event('change',{bubbles:true}));}clearPurchasePreview();clearCardPurchaseEdit();byId('catalog-dialog').close();status(selectable?(saved.matched_existing?'Contato já cadastrado e selecionado no lançamento.':'Cadastro criado e selecionado no lançamento do cartão.'):'Cadastro criado. Selecione uma opção compatível com a compra.');
    if(kind==='categories')offerBudgetForCategory(saved.id,data.name,owner);
    return;
  }
  if (entryCatalogKind === kind && !editing) {
    renderClassifications();
    const field = {categories:'category_id', contacts:'contact_id', 'payment-methods':'payment_method_id'}[kind];
    const select = byId('entry-form').elements[field];
    const selectable = [...select.options].some(option => option.value === String(saved.id));
    if (selectable){select.value=String(saved.id);if(kind==='contacts'||kind==='categories')select.dispatchEvent(new Event('change',{bubbles:true}));}
    byId('catalog-dialog').close();
    status(selectable ? (saved.matched_existing?'Contato já cadastrado e selecionado no lançamento.':'Cadastro criado e selecionado no lançamento.') : 'Cadastro criado. Confira sua disponibilidade para este lançamento.');
    if(kind==='categories')offerBudgetForCategory(saved.id,data.name,owner);
    return;
  }
  restoreControls();
  await openCatalog(kind);
  status(editing ? 'Cadastro atualizado.' : 'Cadastro criado.');
  if(route==='categories')offerBudgetForCategory(saved.id,data.name,owner);
});

function budgetMessage(text = '') {
  const message = byId('budget-message');
  message.textContent = text;
  message.hidden = !text;
}

const compactBudget = matchMedia('(max-width: 540px)');
function budgetColumns() {
  return compactBudget.matches ? 5 : 6;
}
compactBudget.addEventListener('change', () => {
  for (const cell of document.querySelectorAll('#budget-table .budget-entry-row > td')) {
    cell.colSpan = budgetColumns();
  }
});

const budgetPercent = new Intl.NumberFormat('pt-BR', {style:'percent', maximumFractionDigits:1});

function appendBudgetProgress(container,planned,actual,kind){
  if(planned===null)return;
  const expense=kind==='expense', over=expense&&actual>planned;
  const ratio=planned>0?actual/planned:null;
  const group=document.createElement('div');
  group.className='budget-progress';
  group.dataset.band=over?'over':expense||actual>=planned?'on-target':'pending';
  const tag=document.createElement('span');
  const label=over?'Acima da meta':expense?'Dentro da meta':actual>=planned?'Meta atingida':'Abaixo da meta';
  tag.textContent=(ratio===null?'Meta zero':budgetPercent.format(ratio))+' · '+label;
  const bar=document.createElement('meter');
  bar.min=0;bar.max=100;
  bar.value=ratio===null?(actual>0?100:0):Math.max(0,Math.min(100,ratio*100));
  bar.setAttribute('aria-label','Progresso da meta');
  bar.setAttribute('aria-valuetext',tag.textContent);
  group.append(bar,tag);
  container.append(group);
}

function renderBudgetSummary(report,scope){
  const summary=byId('budget-month-summary'), groups=byId('budget-summary-groups');
  groups.replaceChildren();
  for(const [kind,label] of [['expense','Despesas'],['income','Receitas']]){
    if(scope&&scope!==kind)continue;
    const defined=report.rows.filter(row=>row.kind===kind&&row.planned!==null);
    const summaryRow=report.summary[kind];
    const included=defined.reduce((total,row)=>total+row.actual,0);
    const group=document.createElement('section');
    group.className='budget-summary-group';
    const heading=document.createElement('h3');
    heading.textContent=label;
    const fields=document.createElement('dl');
    function metric(title,value){
      const key=document.createElement('dt'), amount=document.createElement('dd');
      key.textContent=title;
      if(value===null)amount.textContent='—';else signed(value,amount);
      fields.append(key,amount);
    }
    group.append(heading);
    if(defined.length)appendBudgetProgress(group,summaryRow.planned,included,kind);
    metric('Meta definida',defined.length?summaryRow.planned:null);
    metric('Realizado nas categorias com meta',defined.length?included:null);
    metric(kind==='expense'?'Disponível nas categorias com meta':'Falta para a meta',
      defined.length?(kind==='expense'?summaryRow.planned-included:Math.max(0,summaryRow.planned-included)):null);
    metric('Total realizado no mês',summaryRow.actual);
    group.append(fields);
    if(kind==='expense'&&defined.length){
      const note=document.createElement('p');
      const count=defined.filter(row=>row.actual>row.planned).length;
      note.className='panel-note';
      note.textContent=count===1?'1 categoria acima da meta.':count+' categorias acima da meta.';
      group.append(note);
    }
    if(kind==='expense'&&typeof leveBudgetBars==='function'){
      const chart=leveBudgetBars(report.rows.filter(row=>row.kind==='expense').map(row=>({label:row.name,
        planned:Math.abs(row.planned||0),actual:Math.abs(row.actual||0)})),{title:'Despesas previstas e realizadas por categoria'});
      if(chart){
        const box=document.createElement('details');box.className='budget-chart';box.open=true;
        const head=document.createElement('summary');head.textContent='Previsto × realizado por categoria';
        box.append(head,chart);group.append(box);
      }
    }
    groups.append(group);
  }
  summary.hidden=false;
}

const expandedBudgetEntries=new Set();
let expandedBudgetEntryMonth=null;
function renderBudget(report) {
  cancelBudgetDetailReads();
  if(expandedBudgetEntryMonth!==report.month){
    expandedBudgetEntryMonth=report.month;
    expandedBudgetEntries.clear();
  }
  const table = byId('budget-table');
  const body = table.tBodies[0];
  body.replaceChildren();
  const types = {expense:'Despesa', income:'Receita'};
  const kind = byId('budget-kind').value;
  const unclassified = report.unclassified.map(row => ({...row, name:'Sem categoria', planned:null, remaining:null}));

  function insertBudgetRow(row, child = false) {
    const entryKey=(row.category_id??'none')+':'+row.kind+(row.direct?'-direct':'');
    const branchKey=row.shared?row.category_id+':'+row.kind:row.category_id;
    const line = body.insertRow();
    line.className = child ? 'budget-child' : 'budget-root';
    const category = line.insertCell();
    category.setAttribute('role','rowheader');
    category.textContent = row.name + (row.archived ? ' (arquivada)' : '');
    appendSecondary(category, 'budget-type-mobile', types[row.kind]);
    if (row.scheduled) {
      appendSecondary(category, 'budget-scheduled' + (row.kind === 'expense' ? ' negative' : ''), 'Recorrências previstas: ' + money.format((row.kind === 'expense' ? -1 : 1) * row.scheduled / 100));
      // 1.0088 r38: abre as opções das séries desta categoria (e subcategorias).
      const options = document.createElement('button');
      options.type = 'button'; options.className = 'link-button budget-series-options'; options.textContent = 'Opções das séries';
      options.setAttribute('aria-label', 'Opções das séries recorrentes de ' + row.name);
      const categories = [row.category_id, ...(row.children || []).map(child => child.category_id)];
      options.addEventListener('click', () => window.terakronSeriesOptions?.({categories, kind: row.kind}));
      category.append(options);
    }
    appendBudgetProgress(category,row.planned,row.actual,row.kind);
    const type = line.insertCell();
    type.className = 'budget-type';
    type.textContent = types[row.kind];
    for (const value of [row.planned, row.actual, row.remaining]) {
      const cell = line.insertCell();
      cell.className = 'amount';
      if (value === null) cell.textContent = '—';
      else signed(value, cell);
    }
    const actions = line.insertCell();
    actions.className = 'table-actions';
    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'icon';
    toggle.title = row.children?.length ? 'Abrir subcategorias' : 'Ver lançamentos deste orçamento';
    toggle.setAttribute('aria-label', toggle.title + ' de ' + (row.accessibleName ?? row.name));
    actions.append(toggle);
    if (row.category_id && !row.archived && !row.direct) {
      const edit = document.createElement('button');
      edit.type = 'button';
      edit.className = 'icon';
      setUiGlyph(edit,'edit','✎');
      edit.title = 'Editar meta';
      edit.setAttribute('aria-label', 'Editar meta de ' + row.name);
      edit.addEventListener('click', () => openBudget(row, report.month));
      actions.append(edit);
    }

    let branch;
    if (row.children?.length) {
      const children = row.children.map(item => insertBudgetRow(item, true));
      if (row.direct_actual != null) {
        children.push(insertBudgetRow({...row, name:'Sem subcategoria', accessibleName:row.name + ' sem subcategoria',
          planned:null, actual:row.direct_actual, remaining:null, children:[], direct:true}, true));
      }
      branch = expanded => {
        for (const item of children) {
          if (!expanded) item.setOpen(false);
          item.line.hidden = !expanded;
        }
      };
    } else {
      const details = body.insertRow();
      details.className = 'budget-entry-row';
      const region = details.insertCell();
      region.colSpan = budgetColumns();
      const id = 'budget-entries-' + entryKey;
      region.id = id;
      toggle.setAttribute('aria-controls', id);
      const setDetailsOpen = budgetEntryLoader(row, report.month, region);
      branch = expanded => {
        details.hidden = !expanded;
        setDetailsOpen(expanded);
      };
    }

    function setOpen(expanded) {
      toggle.setAttribute('aria-expanded', String(expanded));
      toggle.textContent = expanded ? '−' : '＋';
      branch(expanded);
    }
    const isCategoryBranch = !child && Boolean(row.children?.length);
    toggle.addEventListener('click', () => {
      const expanded = toggle.getAttribute('aria-expanded') === 'false';
      if (isCategoryBranch) {
        if (expanded) expandedBudgetCategories.add(branchKey);
        else expandedBudgetCategories.delete(branchKey);
      } else {
        if(expanded)expandedBudgetEntries.add(entryKey);
        else expandedBudgetEntries.delete(entryKey);
      }
      setOpen(expanded);
    });
    setOpen(isCategoryBranch?expandedBudgetCategories.has(branchKey):expandedBudgetEntries.has(entryKey));
    return {line, setOpen};
  }

  for (const row of [...report.rows, ...unclassified]) {
    if (!kind || row.kind === kind) insertBudgetRow(row);
  }
  table.hidden = body.rows.length === 0;
  byId('budget-defaults').hidden = report.rows.some(row => !row.archived);
  renderBudgetSummary(report,kind);
  budgetMessage(table.hidden ? 'Nenhuma categoria para este mês e tipo.' : '');
}

function budgetEntryLoader(row, month, region) {
  const message = document.createElement('p');
  message.className = 'panel-note';
  message.setAttribute('role', 'status');
  const list = document.createElement('ul');
  list.className = 'budget-entry-list';
  const more = document.createElement('button');
  more.type = 'button';
  more.hidden = true;
  region.append(message, list, more);
  const params = new URLSearchParams({category: row.category_id ?? 'none'});
  params.set('kind', row.kind);
  if (row.direct) params.set('scope', 'direct');
  const path = `/api/workspaces/${workspace}/budget-details/${month}`;
  let started = false;
  let request = null;

  async function load(offset) {
    request?.abort();
    const currentRequest=request=new AbortController();
    budgetDetailRequests.add(currentRequest);
    message.textContent = 'Carregando lançamentos…';
    more.disabled = true;
    params.set('offset', offset);
    try {
      const result = await api(`${path}?${params}`,undefined,currentRequest.signal);
      if (!region.isConnected || request!==currentRequest || currentRequest.signal.aborted) return;
      for (const item of result.rows) {
        const entry = document.createElement('li');
        const description = document.createElement('div');
        const canEdit = item.source === 'movement' && item.entry_id != null && [2,3].includes(item.state);
        if (canEdit) {
          const edit = document.createElement('button');
          edit.type = 'button'; edit.className = 'entry-description-action';
          edit.textContent = item.description; edit.title = 'Editar lançamento';
          edit.setAttribute('aria-label', 'Editar ' + item.description);
          edit.addEventListener('click',async()=>{
            const owner=workspace,request=++ledgerActionGeneration;
            const current=()=>owner===workspace&&request===ledgerActionGeneration&&region.isConnected&&
              !region.closest('tr').hidden&&!byId('budget-view').hidden;
            try{
              if(missingEntryClassification(item))await loadLists(true);
              if(missingEntryClassification(item))throw new Error('Um cadastro deste lançamento mudou. Atualize o orçamento antes de editar.');
              if(current())openEntry({entry_id:item.entry_id,revision:item.revision,
                account_id:item.account_id,description:item.description,cents:item.movement_cents,
                category_id:item.category_id,contact_id:item.contact_id,payment_method_id:item.payment_method_id,
                day:item.day,state:item.state===3?'Conciliado':'Confirmado'});
            }catch(error){
              if(current())message.textContent=error.message;
            }
          });
          description.append(edit);
        } else description.textContent = item.description;
        const source = {installment:`Parcela ${item.part} do cartão`, reversal:'Estorno',
          card_credit:'Crédito do cartão'}[item.source];
        const date = item.day.split('-').reverse().join('/');
        appendSecondary(description, 'panel-note', [date, item.account, source].filter(Boolean).join(' · '));
        const amount = document.createElement('span');
        amount.className = 'amount';
        signed(item.cents, amount);
        entry.append(description, amount);
        list.append(entry);
      }
      message.textContent = list.children.length ? '' : 'Nenhum lançamento compõe o realizado.';
      more.hidden = result.next_offset === null;
      more.textContent = 'Carregar mais';
      more.onclick = () => load(result.next_offset);
    } catch (error) {
      if (!region.isConnected || request!==currentRequest || currentRequest.signal.aborted) return;
      if (error.status === 401) {
        resetSession();
        status(error.message);
        return;
      }
      message.textContent = error.message;
      more.textContent = 'Tentar novamente';
      more.hidden = false;
      more.onclick = () => load(offset);
    } finally {
      budgetDetailRequests.delete(currentRequest);
      if(request===currentRequest){
        request=null;
        more.disabled=false;
      }
    }
  }

  return expanded => {
    if(!expanded){
      if(!request)return;
      request.abort();
      request=null;
      message.textContent='';
      more.disabled=false;
      if(!list.childElementCount){
        started=false;
        more.hidden=true;
      }
      return;
    }
    if (started) return;
    started = true;
    load(0);
  };
}

async function loadBudget() {
  const version = ++budgetVersion;
  budgetRequest?.abort();
  budgetRequest = null;
  cancelBudgetDetailReads();
  loadedBudget = null;
  const month = byId('budget-month').value;
  byId('budget-table').hidden = true;
  byId('budget-month-summary').hidden = true;
  byId('budget-defaults').hidden = true;
  if (!workspace || !month) {
    budgetMessage('Selecione um mês.');
    return;
  }
  const request = budgetRequest = new AbortController();
  budgetMessage('Carregando orçamento…');
  try {
    const report = await api(`/api/workspaces/${workspace}/budget/${month}`, undefined, request.signal);
    if (version === budgetVersion) {
      loadedBudget = report;
      renderBudget(report);
    }
  } catch (error) {
    if (version !== budgetVersion || error.name === 'AbortError') return;
    if (error.status === 401) resetSession();
    if (workspace) budgetMessage(error.message);
    else status(error.message);
  } finally {
    if (budgetRequest === request) budgetRequest = null;
  }
}

let budgetTargetDraft=null;
function openBudget(row, month) {
  resetBudgetSuggestion();
  const form = byId('budget-form');
  form.elements.scope.value='month';
  const period=new Intl.DateTimeFormat('pt-BR',{month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(month+'-01T12:00:00Z'));
  byId('budget-scope-month').textContent='Somente em '+period;
  byId('budget-scope-forward').textContent='A partir de '+period;
  form.elements.category_id.value = row.category_id;
  form.elements.month.value = month;
  const amount=value=>value==null?'':MoneyInput.format(value);
  budgetTargetDraft={owner:workspace,session:accessGeneration,kind:row.kind,amountEdited:false,expectedMonthly:String(row.monthly_planned??''),
    expectedDefault:String(row.default_planned??''),expectedTerm:row.term_revision,
    amounts:{month:amount(row.planned),forward:amount(row.term_amount??row.default_planned??row.planned)}};
  form.elements.amount.value = budgetTargetDraft.amounts[form.elements.scope.value];
  byId('budget-category').textContent = row.name;
  const minimum = byId('budget-parent-minimum');
  minimum.hidden = row.children_planned == null;
  minimum.textContent = minimum.hidden ? '' : 'Mínimo de ' + money.format(row.children_planned / 100) + ', a soma das subcategorias.';
  form.querySelector('.form-error').hidden = true;
  byId('budget-dialog').showModal();
}
byId('budget-form').elements.amount.addEventListener('input',()=>{
  if(budgetTargetDraft)budgetTargetDraft.amountEdited=true;
});
byId('budget-form').addEventListener('change',event=>{
  if(event.target.name!=='scope'||!budgetTargetDraft||budgetTargetDraft.amountEdited)return;
  event.target.form.elements.amount.value=budgetTargetDraft.amounts[event.target.value];
});
byId('budget-dialog').addEventListener('close',event=>{
  if(!event.currentTarget.open)budgetTargetDraft=null;
});

const budgetScheduleDialog=byId('budget-schedule-dialog');
const budgetScheduleForm=byId('budget-schedule-form');
const budgetScheduleTarget=byId('budget-schedule-target');
const budgetScheduleSubmit=budgetScheduleForm.querySelector('.primary');
const budgetScheduleAll=byId('budget-schedule-all');
const budgetScheduleStatus=byId('budget-schedule-status');
const budgetMonthNames=['Janeiro','Fevereiro','Março','Abril','Maio','Junho','Julho','Agosto','Setembro','Outubro','Novembro','Dezembro'];
const budgetScheduleBoxes=budgetMonthNames.map((name,index)=>{
  const label=document.createElement('label'), checkbox=document.createElement('input');
  label.className='budget-month-check';
  checkbox.type='checkbox';checkbox.value=String(index+1);checkbox.name='schedule_month_'+(index+1);
  label.append(checkbox,document.createTextNode(name));
  byId('budget-schedule-months').append(label);
  return checkbox;
});
let budgetScheduleContext;

function updateBudgetScheduleSelection(){
  const count=budgetScheduleBoxes.filter(box=>box.checked).length;
  budgetScheduleAll.checked=count===12;
  budgetScheduleAll.indeterminate=count>0&&count<12;
}

function budgetScheduleMessage(text=''){
  budgetScheduleStatus.textContent=text;
  budgetScheduleStatus.hidden=!text;
}

async function readBudgetSchedule(context){
  const year=budgetScheduleForm.elements.year.value;
  context.controller?.abort();
  context.controller=null;
  context.schedule=null;
  budgetScheduleSubmit.disabled=true;
  budgetScheduleMessage();
  if(!budgetScheduleForm.elements.year.validity.valid||!/^[0-9]{4}$/.test(year))return;
  if(context.draft&&!context.category){
    context.schedule={year,signature:''};
    budgetScheduleSubmit.disabled=false;
    return;
  }
  budgetScheduleMessage('Consultando metas do ano…');
  const controller=context.controller=new AbortController();
  const current=()=>budgetScheduleContext===context&&budgetScheduleDialog.open&&workspace===context.owner&&!controller.signal.aborted;
  try{
    const schedule=await api(`/api/workspaces/${context.owner}/budget-schedule/${year}/${context.category}${context.kind?'?kind='+context.kind:''}`,undefined,controller.signal);
    if(!current())return;
    context.schedule=schedule;
    const amounts=new Set(Object.values(schedule.targets));
    if(!context.enteredAmount){
      budgetScheduleForm.elements.amount.value=amounts.size===1?MoneyInput.format(amounts.values().next().value):
        amounts.size? '':context.initialAmount;
    }
    if(!context.enteredMonths){
      for(const box of budgetScheduleBoxes)box.checked=Object.hasOwn(schedule.targets,box.value);
      updateBudgetScheduleSelection();
    }
    budgetScheduleMessage(amounts.size>1?'Há metas com valores diferentes neste ano. Confira os meses antes de aplicar o novo valor.':'');
    budgetScheduleSubmit.disabled=false;
  }catch(error){if(current())budgetScheduleMessage(error.message);}
  finally{if(context.controller===controller)context.controller=null;}
}

function openBudgetSchedule(category,name,year,{fromBudget=false,amount='',enteredAmount=false,kind}={}){
  if(!workspace||budgetScheduleDialog.open)return;
  budgetScheduleContext?.controller?.abort();
  budgetScheduleForm.reset();
  const context=budgetScheduleContext={owner:workspace,category,kind,fromBudget,initialAmount:amount,
    enteredAmount,enteredMonths:false,schedule:null};
  budgetScheduleForm.elements.year.value=year;
  budgetScheduleForm.elements.amount.value=amount;
  budgetScheduleForm.querySelector('.form-error').hidden=true;
  budgetScheduleForm.querySelector('.cancel').textContent=fromBudget?'Cancelar':'Agora não';
  budgetScheduleSubmit.textContent='Salvar meta';
  byId('budget-schedule-category').textContent=name;
  byId('budget-schedule-category').hidden=false;
  byId('budget-schedule-target-field').hidden=true;
  updateBudgetScheduleSelection();
  updateBudgetTermEnd();
  budgetScheduleDialog.showModal();
  readBudgetSchedule(context);
}

function offerBudgetForCategory(category,name,owner=workspace){
  if(workspace!==owner)return;
  const label=classifications?.categories.find(item=>item.id===category)?.label||name;
  openBudgetSchedule(category,label,(byId('budget-month').value||currentFinanceDay()).slice(0,4));
}

byId('budget-select-months').addEventListener('click',()=>{
  const fields=byId('budget-form').elements;
  openBudgetSchedule(Number(fields.category_id.value),byId('budget-category').textContent,fields.month.value.slice(0,4),{
    fromBudget:true,amount:fields.amount.value,enteredAmount:Boolean(budgetTargetDraft?.amountEdited),kind:budgetTargetDraft?.kind
  });
});
window.addEventListener('terakron:category-created',event=>{
  const {id,name,owner}=event.detail;
  offerBudgetForCategory(id,name,owner);
});
function updateBudgetTermEnd(){
  const fields=budgetScheduleForm.elements;
  const finite=fields.duration.value==='until';
  fields.lastYear.disabled=!finite;
  fields.lastYear.min=fields.year.value||'1900';
  byId('budget-schedule-end').hidden=!finite;
}
budgetScheduleForm.elements.duration.addEventListener('change',updateBudgetTermEnd);
budgetScheduleForm.elements.year.addEventListener('input',()=>{updateBudgetTermEnd();if(budgetScheduleContext)readBudgetSchedule(budgetScheduleContext);});
budgetScheduleTarget.addEventListener('change',()=>{
  const context=budgetScheduleContext;
  if(!context?.draft)return;
  const fields=budgetScheduleForm.elements;
  context.draftValues.set(context.editingTarget,{
    year:fields.year.value,amount:fields.amount.value,duration:fields.duration.value,lastYear:fields.lastYear.value,
    months:budgetScheduleBoxes.filter(box=>box.checked).map(box=>Number(box.value)),
    enteredAmount:context.enteredAmount,enteredMonths:context.enteredMonths,
  });
  loadCategoryGoalDraft(context);
});
budgetScheduleForm.elements.amount.addEventListener('input',()=>{if(budgetScheduleContext)budgetScheduleContext.enteredAmount=true;});
budgetScheduleAll.addEventListener('change',()=>{
  for(const box of budgetScheduleBoxes)box.checked=budgetScheduleAll.checked;
  budgetScheduleContext.enteredMonths=true;
  updateBudgetScheduleSelection();
});
for(const box of budgetScheduleBoxes)box.addEventListener('change',()=>{
  budgetScheduleContext.enteredMonths=true;
  updateBudgetScheduleSelection();
});
budgetScheduleDialog.addEventListener('close',()=>{
  if(budgetScheduleDialog.open)return;
  budgetScheduleContext?.controller?.abort();
  budgetScheduleContext=null;
});
bindSubmit(budgetScheduleForm,async data=>{
  const context=budgetScheduleContext;
  if(!context?.schedule||context.schedule.year!==data.year||context.owner!==workspace)return;
  const months=budgetScheduleBoxes.filter(box=>box.checked).map(box=>Number(box.value));
  if(!months.length)throw Object.assign(new Error('Marque pelo menos um mês.'),{field:'schedule_month_1'});
  const termEnd=data.duration==='forever'?'forever':data.duration==='until'?data.lastYear:data.year;
  if(context.draft){
    if(categoryDraft!==context.draft)return;
    if(MoneyInput.cents(data.amount)<=0)throw Object.assign(new Error('Informe um valor mensal positivo.'),{field:'amount'});
    context.draft.goals.set(budgetScheduleTarget.value,{target:budgetScheduleTarget.value,year:data.year,
      amount:data.amount,months,term_end:termEnd,expected_schedule:context.schedule.signature,identity:context.category,
      ...(context.kind?{kind:context.kind}:{})});
    budgetScheduleDialog.close();
    renderCategoryGoalSummary();
    return;
  }
  await saveCommand(budgetScheduleForm,'budget',{category_id:context.category,kind:context.kind,month:data.year+'-01',
    amount:data.amount,scope:'seasonal',months,term_end:termEnd,expected_schedule:context.schedule.signature});
  if(budgetScheduleContext!==context||workspace!==context.owner)return;
  budgetScheduleDialog.close();
  if(context.fromBudget)byId('budget-dialog').close();
  status('Meta salva para os meses selecionados.');
  await loadBudget();
});

function useModuleLinkInCurrentTab(event) {
  if(event.defaultPrevented||event.button!==0||event.ctrlKey||event.metaKey||
     event.shiftKey||event.altKey)return false;
  event.preventDefault();
  return true;
}

byId('show-ledger').addEventListener('click', event=>{
  if(!useModuleLinkInCurrentTab(event))return;
  showFinanceView('ledger');
  byId('ledger-title').focus();
  refresh();
});
byId('show-budget').addEventListener('click', event=>{
  if(!useModuleLinkInCurrentTab(event))return;
  showFinanceView('budget');
  byId('budget-title').focus();
  loadBudget();
});
byId('show-dashboard').addEventListener('click',event=>{
  if(!useModuleLinkInCurrentTab(event))return;
  showFinanceView('dashboard');
  window.dispatchEvent(new Event('terakron:dashboard'));
});

const cardConsultationButtons=[...byId('card-consultations').querySelectorAll('button[aria-controls]')];
let cardConsultationGeneration=0;
function showCardConsultation(panelId,{focus=false}={}) {
  ++cardConsultationGeneration;
  ++cardPurchaseActionGeneration;
  const statement=panelId==='card-statement-panel';
  for(const button of cardConsultationButtons){
    const panel=button.getAttribute('aria-controls');
    const selected=panel===panelId;
    byId(panel).hidden=!selected;
    if(selected)button.setAttribute('aria-current','true');
    else button.removeAttribute('aria-current');
  }
  const title=byId('cards-title');
  title.textContent=statement?'Lançamentos do cartão':cardConsultationButtons.find(button=>button.getAttribute('aria-controls')===panelId).textContent;
  if(focus)title.focus();
  if(panelId==='card-payment-history'&&!paymentHistory.loaded)loadPaymentHistory();
}
for(const button of cardConsultationButtons){
  button.addEventListener('click',()=>showCardConsultation(button.getAttribute('aria-controls'),{focus:true}));
}

function clearCardReport() {
  ++invoiceStatementVersion;
  currentInvoiceRequest?.abort();
  currentInvoiceRequest=null;
  resetInvoiceActions();
  futureCardReport=null;futureCardProjection=null;
  byId('card-future-list').replaceChildren();byId('card-future-note').textContent='';
  byId('card-statement').tBodies[0].replaceChildren();byId('card-statement').hidden=true;
  for(const field of document.querySelectorAll('#card-summary dd,#card-rule dd,#selected-invoice-summary [data-invoice],#invoice-metrics dd')){
    field.textContent='';
  }
  byId('selected-invoice-summary').hidden=true;byId('invoice-metrics').hidden=true;byId('card-statement-more').hidden=true;byId('card-statement-message').textContent='';
  byId('card-summary').hidden = true;
  byId('card-first-invoice').hidden = true;
  byId('card-first-invoice').textContent = '';
  byId('card-rule').hidden = true;
  byId('new-card-purchase').disabled = true;
  byId('import-card-purchases').disabled = true;
  byId('export-card-purchases').disabled = true;
  byId('card-purchases-more').hidden = true;
  byId('card-purchases-more').disabled = false;
  byId('card-purchases-more').textContent = 'Compras anteriores';
  resetPaymentHistoryRequest();
  resetPurchaseHistoryRequest();
  for (const id of ['card-invoices','card-purchases','card-payment-table']) {
    const table = byId(id);
    table.tBodies[0].replaceChildren();
    table.hidden = true;
  }
  byId('card-message').textContent = '';
  byId('card-purchase-message').textContent = '';
  byId('card-invoice-message').textContent = '';
  byId('card-payment-message').textContent = '';
  byId('card-payment-more').hidden = true;
}

function showCardError(error) {
  if (error.status === 401) {
    resetSession();
    status(error.message);
  } else byId('card-message').textContent = error.message;
}

function selectInvoiceMonth(isoMonth) {
  showCardConsultation('card-statement-panel');
  const month = byId('card-invoice-month');
  month.value = isoMonth;
  month.dispatchEvent(new Event('change', {bubbles:true}));
  month.focus();
}

function renderFirstCardInvoice(card, report) {
  const note = byId('card-first-invoice');
  const recordedDues = report.invoices.filter(invoice =>
    invoice.due && (invoice.opening_cents > 0 || invoice.purchase_cents > 0 || invoice.planned_cents > 0));
  const due = [card.first_purchase_due, ...recordedDues.map(invoice => invoice.due)].filter(Boolean).sort()[0];
  note.replaceChildren();
  note.hidden = !due;
  if (note.hidden) return;
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'description-link';
  button.textContent = due.split('-').reverse().join('/');
  button.setAttribute('aria-label', 'Abrir primeira fatura controlada, ' + button.textContent);
  button.addEventListener('click', () => selectInvoiceMonth(due.slice(0, 7)));
  note.append('Primeira fatura controlada: ', button);
}

async function loadCardDetails(selectedDue = null, consultation=cardConsultationGeneration) {
  const version = ++cardVersion;
  clearCardReport();
  const card = cardCatalog.get(byId('card-select').value);
  if (!workspace || !card) return;
  byId('card-message').textContent = 'Carregando cartão…';
  if (selectedDue) byId('card-invoice-month').value=selectedDue.slice(0,7);
  try {
    const base = `/api/workspaces/${workspace}`;
    cardMemberCatalog=[];
    const membersReady=cardMembersReady=api(`${base}/card-members/${card.id}`).then(members => {
      if (version !== cardVersion) return;
      cardMemberCatalog = members;
      byId('import-card-purchases').disabled = !card.active;
      byId('new-card-purchase').disabled = !card.active;
      byId('export-card-purchases').disabled = !card.active;
    });
    void membersReady.catch(error=>{
      if(version===cardVersion)showCardError(error);
    });
    void loadCardInvoiceStatement();
    resetPurchaseHistoryRequest(String(card.id));
    void loadMoreCardPurchases();
    if(!selectedDue&&!byId('card-payment-history').hidden)void loadPaymentHistory();
    const report=await api(`${base}/card-invoices/${card.id}`);
    if (version !== cardVersion) return;
    futureCardReport=report;
    renderFirstCardInvoice(card, report);
    renderFutureCardCommitments();
    const table = byId('card-invoices');
    let selectedInvoice = null;
    for (const invoice of report.invoices) {
      const row = table.tBodies[0].insertRow();
      if (selectedDue && invoice.due === selectedDue) selectedInvoice = row;
      const due = invoice.due ? invoice.due.split('-').reverse().join('/') : 'Sem vencimento';
      row.insertCell().textContent = due;
      for (const name of ['total_cents','planned_cents','paid_cents','remaining_cents']) {
        const cell = row.insertCell();
        cell.className = 'amount';
        signed(invoice[name], cell);
      }
      const actions = row.insertCell();
      actions.className = 'table-actions';
      if (card.active && invoice.remaining_cents > 0 && bankAccounts.length) {
        const pay = document.createElement('button');
        pay.type = 'button';
        pay.className = 'icon';
        pay.textContent = '↗';
        pay.title = 'Registrar pagamento';
        pay.setAttribute('aria-label', 'Registrar pagamento da fatura · ' + due);
        pay.addEventListener('click', () => openPayment(card, invoice, due));
        actions.append(pay);
      }
    }
    byId('card-closing-day').textContent = 'Dia ' + card.closing_day;
    byId('card-due-day').textContent = 'Dia ' + card.due_day;
    byId('card-rule').hidden = false;
    signed(report.limit_cents, byId('card-limit'));
    signed(report.balance_cents, byId('card-balance'));
    signed(report.available_limit_cents, byId('card-available'));
    byId('card-summary').hidden = false;
    table.hidden = report.invoices.length === 0;
    byId('card-invoice-message').textContent = table.hidden ? 'Nenhuma fatura registrada.' : '';
    if(byId('card-message').textContent==='Carregando cartão…')byId('card-message').textContent='';
    if (selectedInvoice&&consultation===cardConsultationGeneration&&
        !byId('cards-view').hidden&&byId('card-invoice-month').value===selectedDue.slice(0,7)) {
      showCardConsultation('card-invoice-history');
      selectedInvoice.classList.add('selected-invoice');
      selectedInvoice.tabIndex = -1;
      selectedInvoice.focus();
    }
    if(selectedDue&&!byId('card-payment-history').hidden&&!paymentHistory.loaded)void loadPaymentHistory();
  } catch (error) {
    if (version === cardVersion) showCardError(error);
  }
}

byId('export-card-purchases').addEventListener('click',()=>{
  const card=cardCatalog.get(byId('card-select').value);if(!card||!workspace||byId('export-card-purchases').disabled)return;
  const month=byId('card-invoice-month').value;
  const monthLabel=month?new Intl.DateTimeFormat('pt-BR',{timeZone:'UTC',month:'long',year:'numeric'})
    .format(new Date(`${month}-01T00:00:00Z`)).replace(' de ',' ').replace(/^./,letter=>letter.toUpperCase()):'';
  clearExportRequest();
  exportContext={kind:'card',card_id:card.id,workspace,month,monthLabel};
  exportLayout.value='spreadsheet';
  exportScope.value=month?'month':'all';
  exportScope.options[0].textContent=month?`Fatura selecionada · ${monthLabel}`:'Fatura selecionada';
  byId('export-title').textContent='Exportar compras do cartão';
  byId('export-help').textContent=card.name;
  exportBusy(false);
  refreshExportOptions();
  exportDialog.showModal();
});

function resetPaymentHistoryRequest(){
  paymentHistory.controller?.abort();
  paymentHistory={};
}
async function loadPaymentHistory(before = null) {
  const history = paymentHistory;
  const card = byId('card-select').value;
  if (!workspace || !card || history.busy) return;
  history.busy = true;
  const controller=new AbortController();
  history.controller=controller;
  const message = byId('card-payment-message');
  const more = byId('card-payment-more');
  const table = byId('card-payment-table');
  more.disabled = true;
  message.textContent = 'Carregando pagamentos…';
  try {
    const path = `/api/workspaces/${workspace}/card-payments/${card}`;
    const params = new URLSearchParams(paymentHistoryQueries);
    if(before!==null)params.set('before',before);
    const result = await api(path + (params.size ? '?' + params : ''),undefined,controller.signal);
    if (history !== paymentHistory) return;
    for (const item of result.rows) {
      const line = table.tBodies[0].insertRow();
      const date = line.insertCell();
      date.textContent = item.day.split('-').reverse().join('/');
      appendSecondary(date, 'panel-note', item.account);
      const invoice = line.insertCell();
      invoice.textContent = item.due ? item.due.split('-').reverse().join('/') : 'Saldo anterior';
      if (item.reason) appendSecondary(invoice, 'panel-note', 'Cancelado · ' + item.reason);
      const amount = line.insertCell();
      amount.className = 'amount';
      signed(item.cents, amount);
      const actions = line.insertCell();
      actions.className = 'table-actions';
      if (item.can_cancel) {
        const cancel = document.createElement('button');
        cancel.type = 'button';
        cancel.className = 'icon';
        cancel.textContent = '↶';
        cancel.title = 'Cancelar pagamento registrado';
        cancel.setAttribute('aria-label', cancel.title);
        cancel.addEventListener('click', () => openPaymentCancel(item));
        actions.append(cancel);
      }
    }
    history.loaded = true;
    const empty = table.tBodies[0].rows.length === 0;
    table.hidden = empty && !paymentHistoryQueries.size;
    message.textContent = empty ? paymentHistoryQueries.size?'Nenhum pagamento corresponde aos filtros.':'Nenhum pagamento registrado.' : '';
    more.textContent = 'Pagamentos anteriores';
    more.hidden = result.next_before === null;
    more.onclick = () => loadPaymentHistory(result.next_before);
  } catch (error) {
    if (history !== paymentHistory) return;
    if (error.status === 401) {
      resetSession();
      status(error.message);
      return;
    }
    message.textContent = error.message;
    more.textContent = 'Tentar novamente';
    more.hidden = false;
    more.onclick = () => loadPaymentHistory(before);
  } finally {
    history.busy = false;
    history.controller=null;
    if (history === paymentHistory) more.disabled = false;
  }
}

function renderCardPurchases(card, purchases) {
  const table = byId('card-purchases');
  const owner=workspace;
  const categoryLabels=new Map((classifications?.categories??[]).map(item=>[item.id,item.label]));
  for (const item of purchases.rows) {
    async function currentPurchase(button,callback,schedule=false){
      const action=++cardPurchaseActionGeneration;
      const current=()=>action===cardPurchaseActionGeneration&&workspace===owner&&byId('card-select').value===String(card.id)&&button.isConnected
        &&!byId('card-purchase-history').hidden&&!byId('cards-view').hidden;
      if(!current())return;
      button.disabled=true;
      try{
        const [purchase]=await Promise.all([
          api(`/api/workspaces/${owner}/card-purchase/${item.id}${schedule?'?schedule=1':''}`),
          schedule?null:cardMembersReady,
        ]);
        if(current()&&(schedule||await cardActionClassifications(purchase,current)))callback(purchase);
      }catch(error){
        if(current())showCardError(error);
      }finally{button.disabled=false;}
    }
    const entry = item.entry;
    const row = table.tBodies[0].insertRow();
    row.hidden=Boolean(item.credit_only);
    const day = entry.realized_day ?? entry.expected_day;
    row.insertCell().textContent = day.split('-').reverse().join('/');
    const description = row.insertCell();
    description.textContent = entry.description;
    appendSecondary(description,'panel-note',categoryLabels.get(entry.category_id)??'Sem categoria');
    if (entry.cancellation_reason) appendSecondary(description, 'panel-note', entry.cancellation_reason);
    const state=document.createElement('span');state.className='entry-state';state.dataset.state=entry.label;state.textContent=entry.label;row.insertCell().append(state);
    const repetition=item.occurrence_number?'Fixa '+item.occurrence_number+'/'+(item.occurrence_total??'∞'):
      (item.imported_part?.number??item.first_installment)+'/'+(item.imported_part?.total??item.installments);
    row.insertCell().textContent = repetition;
    row.dataset.cardPurchase='1';
    const mobile=document.createElement('small');mobile.className='card-purchase-mobile';mobile.append(' · '+repetition);description.append(mobile);
    if(window.matchMedia('(max-width:600px)').matches)mobile.prepend(state);
    const amount = row.insertCell();
    amount.className = 'amount';
    signed(-entry.cents, amount);
    const actions = row.insertCell();
    actions.className = 'table-actions';
    if (!entry.cancellation_reason) {
      const billing = document.createElement('button');
      billing.type = 'button';
      billing.className = 'icon';
      const label = 'Ver faturas e parcelas de ' + entry.description;
      setUiGlyph(billing, glyphIcons['ⓘ'], 'ⓘ');
      billing.title = label;
      billing.setAttribute('aria-label', label);
      billing.addEventListener('click',()=>currentPurchase(billing,openCardPurchaseSchedule,true));
      actions.append(billing);
    }
    if(card.active&&!entry.cancellation_reason){
      for(const [text,label,callback] of [['✎','Editar compra ',openCardPurchaseEdit],['⧉','Clonar compra ',openCardPurchaseClone]]){
        const button=document.createElement('button');button.type='button';button.className='icon';setUiGlyph(button, glyphIcons[text], text);button.title=label+entry.description;button.setAttribute('aria-label',label+entry.description);button.addEventListener('click',()=>currentPurchase(button,callback));actions.append(button);
      }
    }
    if (card.active && entry.label === 'Previsto') {
      const realize = document.createElement('button');
      realize.type = 'button';
      realize.className = 'icon';
      realize.textContent = '✓';
      realize.title = 'Realizar compra prevista';
      realize.setAttribute('aria-label', 'Realizar ' + entry.description);
      realize.addEventListener('click', () => openCardRealization(item));
      const cancel = document.createElement('button');
      cancel.type = 'button';
      cancel.className = 'icon';
      cancel.textContent = '×';
      cancel.title = 'Cancelar compra prevista';
      cancel.setAttribute('aria-label', 'Cancelar previsão de ' + entry.description);
      cancel.addEventListener('click', () => openCardPlanCancel(item));
      actions.append(realize, cancel);
    } else if (entry.realized_day && !entry.cancellation_reason) {
      const remove = document.createElement('button');
      remove.type = 'button'; remove.className = 'icon'; setUiGlyph(remove,'delete','⌫');
      remove.title = 'Excluir compra'; remove.setAttribute('aria-label', 'Excluir compra ' + entry.description);
      remove.addEventListener('click',()=>openCardDeleteReview(card.id,
        [{id:item.id,revision:entry.revision}],false,()=>remove.isConnected&&!byId('card-purchase-history').hidden));
      actions.append(remove);
    }
    for (const creditItem of item.credits ?? []) {
      const creditRow = table.tBodies[0].insertRow();
      creditRow.className = 'card-credit-row';
      creditRow.insertCell().textContent = creditItem.day.split('-').reverse().join('/');
      const creditDescription = creditRow.insertCell();
      creditDescription.textContent = '↳ Crédito: ' + entry.description;
      if (creditItem.reason) appendSecondary(creditDescription, 'panel-note', creditItem.reason);
      if (creditItem.cancellation_reason) appendSecondary(creditDescription, 'panel-note', 'Cancelado: ' + creditItem.cancellation_reason);
      creditRow.insertCell().textContent = creditItem.cancellation_reason ? 'Crédito cancelado' : 'Crédito';
      creditRow.insertCell().textContent = '—';
      const creditAmount = creditRow.insertCell(); creditAmount.className = 'amount';
      signed(creditItem.cents, creditAmount);
      creditRow.insertCell();
    }
    if (item.credits_truncated) appendSecondary(description, 'panel-note', 'Mais créditos disponíveis na ação Créditos da compra.');
  }
  table.hidden = !table.tBodies[0].rows.length && !purchaseHistoryQueries.size;
  const more = byId('card-purchases-more');
  more.textContent = 'Compras anteriores';
  more.hidden = !purchases.next_before;
  more.disabled = false;
  byId('card-purchase-message').textContent = !table.tBodies[0].rows.length
    ? purchaseHistoryQueries.size ? 'Nenhuma compra corresponde ao filtro.' : 'Nenhuma compra registrada.'
    : purchases.next_before && !purchaseHistoryQueries.size ? 'Mostrando as 50 compras mais recentes.' : '';
}

function cardPurchaseHistoryPath(cardId,before=null) {
  const params = new URLSearchParams(purchaseHistoryQueries);
  if(before!==null)params.set('before',before);
  return `/api/workspaces/${workspace}/card-purchases/${cardId}`+(params.size?'?'+params:'');
}

function resetPurchaseHistoryRequest(cardId){
  purchaseHistory.controller?.abort();
  return purchaseHistory={cardId};
}
async function loadMoreCardPurchases() {
  const history = purchaseHistory;
  const card = cardCatalog.get(byId('card-select').value);
  const more = byId('card-purchases-more');
  if (!workspace || !card || history.cardId!==String(card.id) || history.busy || history.loaded&&!history.nextBefore) return;
  history.busy = true;
  const controller=new AbortController();
  history.controller=controller;
  more.disabled = true;
  byId('card-purchase-message').textContent = history.loaded?'Carregando compras anteriores…':'Carregando compras…';
  try {
    const result = await api(cardPurchaseHistoryPath(card.id,history.nextBefore??null),undefined,controller.signal);
    if (purchaseHistory !== history || history.cardId !== String(card.id)) return;
    history.nextBefore = result.next_before;
    history.loaded = true;
    renderCardPurchases(card, result);
  } catch (error) {
    if (purchaseHistory !== history) return;
    if(error.status===401){resetSession();return;}
    byId('card-purchase-message').textContent = error.message;
    more.textContent = 'Tentar novamente';
    more.hidden = false;
  } finally {
    history.busy = false;
    history.controller=null;
    if (purchaseHistory === history) more.disabled = false;
  }
}

byId('card-purchases-more').addEventListener('click', loadMoreCardPurchases);

async function loadCards(preferred = byId('card-select').value, selectedDue = null) {
  const version = ++cardVersion;
  const consultation=cardConsultationGeneration;
  const select = byId('card-select');
  const edit = byId('edit-card-profile');
  select.disabled = true;
  edit.disabled = true;
  clearCardReport();
  byId('card-message').textContent = 'Carregando cartões…';
  try {
    const cards = await api(`/api/workspaces/${workspace}/cards`);
    if (version !== cardVersion) return;
    cardCatalog = new Map(cards.map(card => [String(card.id), card]));
    const activeCards=cards.filter(card=>card.active);
    select.replaceChildren(...activeCards.map(card=>new Option(card.name,card.id)));
    const preferredActive=activeCards.some(card=>String(card.id)===String(preferred));
    if (preferredActive) select.value=String(preferred);
    renderInstitutionSelect(select,cardCatalog.get(select.value));
    renderLeveCardCards(activeCards);
    select.disabled=!activeCards.length;
    edit.disabled=!activeCards.length;
    if (activeCards.length) await loadCardDetails(
      preferredActive&&consultation===cardConsultationGeneration?selectedDue:null,consultation);
    else byId('card-message').textContent=cards.length
      ? 'Nenhum cartão ativo. Reative um cartão em Cadastros → Cadastro de cartões.'
      : 'Cartão de crédito não cadastrado. Cadastre o cartão em Cadastros → Cadastro de cartões.';
  } catch (error) {
    if (version === cardVersion) showCardError(error);
  }
}

function syncCardOpeningDue() {
  const form = byId('card-form');
  const balance = form.elements.initial_balance.value;
  const hasDebt = /^\s*-/.test(balance) && /[1-9]/.test(balance);
  const due = form.elements.opening_due;
  due.closest('label').hidden = !hasDebt;
  if (!hasDebt) due.value = '';
}
let cardPreviewGeneration=0;
function clearCardPreview() {
  cardPreviewGeneration++;
  cardPreview = null;
  byId('card-preview-message').hidden = true;
  byId('card-form').querySelector('.primary').textContent = 'Conferir prévia';
}

byId('show-cards').addEventListener('click', event=>{
  if(!useModuleLinkInCurrentTab(event))return;
  showFinanceView('cards');
  byId('cards-title').focus();
  loadCards();
});
/* Layout Leve: cartões clicáveis e resumo da fatura no topo, espelhando os controles existentes. */
function renderLeveCardCards(cards) {
  const holder = byId('leve-card-cards');
  const select = byId('card-select');
  holder.replaceChildren();
  for (const card of cards) {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.cardId = String(card.id);
    const label = document.createElement('span');
    const name = document.createElement('span');
    name.className = 'leve-account-name';
    name.textContent = card.name;
    const detail = document.createElement('span');
    detail.className = 'leve-account-balance';
    detail.textContent = card.due_day ? 'Vence dia ' + card.due_day : 'Cartão de crédito';
    label.append(name, detail);
    button.append(accountBankIdentity(card, label));
    button.setAttribute('aria-label', 'Ver fatura do cartão ' + card.name);
    button.addEventListener('click', () => {
      if (select.value === button.dataset.cardId) return;
      select.value = button.dataset.cardId;
      select.dispatchEvent(new Event('change', {bubbles:true}));
    });
    // r72: lápis para editar o cadastro do cartão direto na página Cartões (mesmo pop-up do catálogo).
    const item = document.createElement('div');
    item.className = 'leve-card-item';
    const edit = document.createElement('button');
    edit.type = 'button';
    edit.className = 'icon leve-card-edit';
    edit.textContent = '✎';
    edit.title = 'Editar cartão';
    edit.setAttribute('aria-label', 'Editar cadastro do cartão ' + card.name);
    edit.addEventListener('click', () => openCardProfile(card));
    item.append(button, edit);
    holder.append(item);
  }
  syncLeveCardSelection();
}
function syncLeveCardSelection() {
  const selected = byId('card-select').value;
  for (const button of byId('leve-card-cards').querySelectorAll('button[data-card-id]')) button.setAttribute('aria-pressed', String(button.dataset.cardId === selected));
}
byId('invoice-compact-toggle').onclick=event=>{
  const button=event.currentTarget;
  button.setAttribute('aria-expanded',String(button.getAttribute('aria-expanded')!=='true'));
};
function updateLeveCardSummary() {
  const metrics = byId('invoice-metrics');
  for (const target of document.querySelectorAll('[data-leve-invoice]')) {
    const source = metrics.hidden ? null : metrics.querySelector('[data-metric="' + target.dataset.leveInvoice + '"]');
    target.textContent = source?.textContent || '—';
    target.classList.toggle('negative', Boolean(source?.classList.contains('negative')));
  }
  const card = byId('card-select').selectedOptions[0]?.textContent || '';
  const month = byId('card-invoice-month').value;
  const due = byId('selected-invoice-due').textContent;
  const destination=byId('invoice-compact-amount'),source=metrics.querySelector('[data-metric="remaining_cents"]');
  destination.textContent=metrics.hidden?'—':source?.textContent||'—';
  destination.classList.toggle('negative',!metrics.hidden&&Boolean(source?.classList.contains('negative')));
  byId('invoice-compact-name').textContent=[card,month&&month.split('-').reverse().join('/')].filter(Boolean).join(' · ')||'Fatura';
  byId('leve-card-scope').textContent = card && month
    ? [card, 'Fatura ' + month.split('-').reverse().join('/'), metrics.hidden ? '' : due].filter(Boolean).join(' · ')
    : '';
}
new MutationObserver(updateLeveCardSummary).observe(byId('invoice-metrics'), {subtree:true, childList:true, characterData:true, attributes:true});
new MutationObserver(updateLeveCardSummary).observe(byId('selected-invoice-due'), {childList:true, characterData:true, subtree:true});
byId('card-invoice-month').addEventListener('change', updateLeveCardSummary);
byId('card-select').addEventListener('change', event => {
  syncLeveCardSelection();
  updateLeveCardSummary();
  renderInstitutionSelect(event.target,cardCatalog.get(event.target.value));
  loadCardDetails();
});
byId('new-card').addEventListener('click', () => {
  if (!bankAccounts.length) {
    status('Cadastre primeiro uma conta ativa com saldo inicial definido no extrato.');
    return;
  }
  const form = byId('card-form');
  form.reset();
  byId('card-registration-list').replaceChildren();
  byId('card-registration-add').disabled = false;
  byId('card-registration-opening').open = false;
  form.elements.payment_account_id.replaceChildren(...bankAccounts.map(account => new Option(account.name, account.id)));
  form.querySelector('.form-error').hidden = true;
  clearCardPreview();
  syncCardOpeningDue();
  byId('card-dialog').showModal();
});
const cardDiagnosticPath = '/api/beta/diagnostico-cartao';
let cardDiagnosticQueue = [];
let cardDiagnosticFlight = null;
let cardDiagnosticClick = null;
let cardDiagnosticRetry = null;
let cardDiagnosticRetries = 0;

function resetCardDiagnosticQueue() {
  clearTimeout(cardDiagnosticRetry);
  cardDiagnosticRetries = 0;
  cardDiagnosticQueue = [];
  cardDiagnosticFlight = null;
  cardDiagnosticClick = null;
}

function flushCardDiagnostics() {
  if (cardDiagnosticFlight) return cardDiagnosticFlight;
  const queue = cardDiagnosticQueue;
  const owner = workspace;
  if (!owner || !queue.length) return Promise.resolve();
  const send = async () => {
    while (queue.length && cardDiagnosticQueue === queue && owner === workspace) {
      try {
        const response = await fetch(cardDiagnosticPath, {
          method:'POST', headers:{'Content-Type':'application/json'},
          body:JSON.stringify(queue[0]), signal:AbortSignal.timeout(5000),
        });
        if (response.status >= 500) break;
        queue.shift();
        cardDiagnosticRetries = 0;
      } catch {
        break;
      }
    }
  };
  cardDiagnosticFlight = send().finally(() => {
    if (cardDiagnosticQueue !== queue) return;
    cardDiagnosticFlight = null;
    if (queue.length && cardDiagnosticRetries < 3) {
      clearTimeout(cardDiagnosticRetry);
      cardDiagnosticRetry = setTimeout(flushCardDiagnostics, 1000 * (2 ** cardDiagnosticRetries++));
    }
  });
  return cardDiagnosticFlight;
}

window.addEventListener('online', () => {
  cardDiagnosticRetries = 0;
  void flushCardDiagnostics();
});

function queueCardDiagnostic(event) {
  if (!workspace) return;
  if (cardDiagnosticQueue.length >= 64) return;
  cardDiagnosticQueue.push(event);
  void flushCardDiagnostics();
}

function newCardDiagnosticAttempt() {
  const event = {attempt:crypto.randomUUID().replaceAll('-', ''), action:cardPreview ? 'confirm' : 'preview'};
  queueCardDiagnostic({event:'click', ...event});
  return {event, queue:cardDiagnosticQueue};
}

const cardDiagnostic = {
  begin() {
    const attempt = cardDiagnosticClick || newCardDiagnosticAttempt();
    cardDiagnosticClick = null;
    return attempt;
  },
  finish(attempt, error) {
    if (attempt.queue !== cardDiagnosticQueue) return;
    const status = Number.isInteger(error?.status) ? error.status : null;
    const outcome = !error ? 'ok' : error.network ? 'network' :
      status === 400 ? 'validation' : status ? 'service' : 'interface';
    queueCardDiagnostic({
      event:'result', ...attempt.event, outcome, status,
      reference:error?.reference ?? null,
    });
  },
};

const cardRegistrationForm = byId('card-form');
const cardRegistrationList = byId('card-registration-list');
const cardRegistrationAdd = byId('card-registration-add');
cardRegistrationAdd.addEventListener('click', () => {
  if (cardRegistrationList.children.length >= 20) return;
  const row = document.createElement('div');
  row.className = 'card-registration-member';
  row.innerHTML = `
    <input aria-label="Nome do portador" placeholder="Nome do portador" required maxlength="80">
    <select aria-label="Tipo de portador"><option value="dependent">Dependente</option><option value="virtual">Virtual</option></select>
    <button class="icon" type="button" title="Remover portador" aria-label="Remover portador">×</button>`;
  row.querySelector('button').onclick = () => {
    row.remove();
    cardRegistrationAdd.disabled = false;
    clearCardPreview();
    cardRegistrationAdd.focus();
  };
  cardRegistrationList.append(row);
  cardRegistrationAdd.disabled = cardRegistrationList.children.length >= 20;
  clearCardPreview();
  row.querySelector('input').focus();
});

cardRegistrationForm.querySelector('button.primary').addEventListener('click', () => {
  cardDiagnosticClick = newCardDiagnosticAttempt();
});
cardRegistrationForm.addEventListener('invalid', event => {
  if (event.target.closest('#card-registration-opening')) byId('card-registration-opening').open = true;
  if (!cardDiagnosticClick) return;
  queueCardDiagnostic({event:'result', ...cardDiagnosticClick.event, outcome:'validation', status:null, reference:null});
  cardDiagnosticClick = null;
}, true);
window.addEventListener('online', flushCardDiagnostics);
for(const event of ['input','change']){
  byId('card-form').addEventListener(event,()=>{syncCardOpeningDue();clearCardPreview();});
}
bindSubmit(byId('card-form'), async (data, restoreControls) => {
  const form = byId('card-form');
  const owner=workspace,session=accessGeneration,generation=++cardPreviewGeneration;
  const current=()=>workspace===owner&&accessGeneration===session&&cardPreviewGeneration===generation&&byId('card-dialog').open;
  for (const field of ['payment_account_id','closing_day','due_day']) data[field] = Number(data[field]);
  const main = byId('card-registration-main').value.trim();
  const registration = {main, dependents:[], virtuals:[]};
  for (const row of cardRegistrationList.children) {
    const name = row.querySelector('input').value.trim();
    const kind = row.querySelector('select').value;
    registration[kind === 'virtual' ? 'virtuals' : 'dependents'].push(name);
  }
  if (main || cardRegistrationList.children.length) data.registration_members = registration;
  if (!cardPreview) {
    restoreControls();
    let quote;
    try{quote=await api(`/api/workspaces/${owner}/card-preview`, {...data, request_key:crypto.randomUUID()});}
    catch(error){if(!current())return;throw error;}
    if(!current())return;
    cardPreview=quote;
    const preview = byId('card-preview-message');
    const initial = document.createElement('strong');
    signed(cardPreview.initial_cents, initial);
    preview.replaceChildren(`Limite de ${money.format(cardPreview.limit_cents / 100)}. Saldo inicial de `, initial, '.');
    const opening = cardPreview.opening;
    const firstDue = [cardPreview.first_purchase_due, ...opening.dues.map(item => item.day)].filter(Boolean).sort()[0];
    if (firstDue) {
      preview.append(' Primeira fatura controlada: ', firstDue.split('-').reverse().join('/'), '.');
    }
    for (const allocation of opening.dues) {
      const amount = document.createElement('strong');
      signed(-allocation.cents, amount);
      preview.append(' Dívida anterior de ', amount, ' incluída na fatura de ',
        allocation.day.split('-').reverse().join('/'), '.');
    }
    if (opening.credit_cents) preview.append(' Saldo anterior credor: o crédito fica disponível para compensar faturas.');
    if (opening.unallocated_cents) preview.append(' A dívida anterior sem vencimento entra no saldo do cartão, sem compor uma fatura até ser alocada.');
    if (!cardPreview.initial_cents) preview.append(' Sem saldo anterior para incluir na fatura.');
    if (data.registration_members) {
      const portions = ['Titular: ' + (main || 'Titular')];
      if (registration.dependents.length) portions.push('Dependentes: ' + registration.dependents.join(', '));
      if (registration.virtuals.length) portions.push('Virtuais: ' + registration.virtuals.join(', '));
      preview.append(document.createElement('br'), portions.join(' · '));
    }
    preview.hidden = false;
    form.querySelector('.primary').textContent = 'Confirmar cartão';
    return;
  }
  let saved;
  try {
    saved = await saveCommand(form, 'cards', {...data, expected_signature:cardPreview.signature});
  } catch (error) {
    if(!current())return;
    if (error.status === 400) clearCardPreview();
    throw error;
  }
  if(!current())return;
  byId('card-dialog').close();
  clearCardPreview();
  status('Cartão salvo.');
  await loadLists();
  await loadCards(saved.card_id);
}, cardDiagnostic);

function fillCardClassifications(form,entry=null){
  for(const [field,items,empty,label] of [
    ['category_id',classifications?.categories??[],'Sem categoria','label'],
    ['contact_id',classifications?.contacts??[],'Sem contato','name']]){
    const select=form.elements[field];if(!select)continue;const chosen=entry?entry[field]:select.value,historical=form.dataset.mode==='edit';
    const available=items.filter(row=>(field!=='category_id'||categorySupports(row,'expense'))&&((!row.archived&&!row.unavailable)||(historical&&String(row.id)===String(chosen))));
    select.replaceChildren(new Option(empty,''),...available.map(row=>new Option(row[label]??row.name,row.id)));select.value=[...select.options].some(o=>o.value===String(chosen))?String(chosen):'';
  }
}
async function cardActionClassifications(purchase,current){
  const entry=purchase.entry;
  if(missingEntryClassification(entry))await loadLists(true);
  if(!current())return false;
  if(missingEntryClassification(entry))throw new Error('Um cadastro desta compra mudou. Atualize a consulta e tente novamente.');
  return true;
}
for(const [id,kind,formId,field] of [['purchase-add-contact','contacts','purchase-form','contact_id']])byId(id).addEventListener('click',async()=>{
  const draft=kind==='contacts'?byId(id).contactPicker?.draftName()||'':'';cardCatalogContext={kind,form:byId(formId),field};entryCatalogKind=null;await openCatalog(kind);if(draft){byId('catalog-form').elements.name.value=draft;byId('catalog-form').elements.name.focus();}
});
function renderPurchaseCategories() {
  const select = byId('purchase-form').elements.category_id;
  const selected = select.value;
  select.replaceChildren(new Option('Sem categoria', ''));
  for (const category of classifications?.categories ?? []) {
    if (categorySupports(category,'expense') && !category.unavailable) select.add(new Option(category.label, category.id));
  }
  select.value = [...select.options].some(option => option.value === selected) ? selected : '';
}

function clearPurchasePreview() {
  purchasePreviewGeneration++;
  purchasePreview = null;
  byId('purchase-preview').hidden = true;
  const form=byId('purchase-form');
  if(form.dataset.mode!=='new')return;
  const repetition=form.elements.repetition.value;form.querySelector('.primary').textContent=repetition==='single'?'Salvar lançamento':repetition==='fixed'?'Conferir recorrência':'Conferir parcelas';
}

function renderInstallments(list, allocations, original = []) {
  list.replaceChildren();
  for (const [index, installment] of allocations.entries()) {
    const line = document.createElement('li');
    const due = installment.due.split('-').reverse().join('/');
    const before = original[index]?.due;
    const change = before && before !== installment.due ? `${before.split('-').reverse().join('/')} → ` : '';
    const number = installment.display_number ?? installment.number;
    if (list.tagName === 'OL') line.value = number;
    line.textContent = `${list.tagName === 'OL' ? '' : 'Parcela ' + number + ' · '}${change}${due} · ${money.format(installment.cents / 100)}`;
    list.append(line);
  }
}

let cardProfileQuote = null;
const accountArchiveDialog=byId('account-archive-dialog');
const accountArchiveForm=byId('account-archive-form');
let accountArchiveContext=null;
function openAccountArchive(account) {
  const form=accountArchiveForm;
  accountArchiveContext={owner:workspace,generation:accessGeneration};
  form.reset();
  form.elements.account_id.value = account.account_id ?? account.id;
  form.elements.active.value = String(!account.active);
  form.elements.expected_active.value = String(account.active);
  form.querySelector('.form-error').hidden = true;
  byId('account-archive-description').textContent = `${account.active ? 'Inativar' : 'Reativar'} ${account.name}? Lançamentos, saldos e histórico serão preservados. Cadastros inativos deixam de ser oferecidos para novas operações.`;
  accountArchiveDialog.showModal();
}
accountArchiveDialog.addEventListener('close',()=>{
  if(accountArchiveDialog.open)return;
  accountArchiveContext=null;
  accountArchiveForm.reset();
  byId('account-archive-description').textContent='';
});
bindSubmit(accountArchiveForm,async data=>{
  const context=accountArchiveContext;
  if(!context)return;
  const sameSession=()=>workspace===context.owner&&accessGeneration===context.generation;
  await saveCommand(accountArchiveForm,'account-archive',{account_id:Number(data.account_id),active:data.active==='true',expected_active:data.expected_active==='true'});
  if(!sameSession())return;
  if(accountArchiveContext===context)accountArchiveDialog.close();
  await loadLists(true);
  if(!sameSession())return;
  await loadCards();
  if(sameSession()&&!accountArchiveDialog.open)status('Situação do cadastro atualizada.');
});
const cardProfileForm = byId('card-profile-form');
const cardProfileDialog = byId('card-profile-dialog');
let cardProfileRequest = 0;
let cardProfileRevision = 0;
function clearCardProfileQuote() {
  cardProfileRevision++;
  cardProfileQuote = null;
  byId('card-profile-fields').hidden = false;
  byId('card-profile-preview').hidden = true;
  byId('card-profile-back').hidden = true;
  byId('archive-card-profile').hidden = false;
  cardProfileForm.querySelector('.cancel').hidden = false;
  cardProfileForm.querySelector('.primary').textContent = 'Conferir alterações';
}
function updateCardProfileDate() {
  const due = cardProfileForm.elements.due_day.valueAsNumber;
  const output = byId('card-profile-next-due');
  if (!Number.isInteger(due) || due<1 || due>31) { output.value='—'; return; }
  const [year,month,day]=currentFinanceDay().split('-').map(Number);
  const maxDay=new Date(Date.UTC(year,month,0)).getUTCDate();
  const nextMonth=day>Math.min(due,maxDay) ? month+1 : month;
  const last=new Date(Date.UTC(year,nextMonth,0)).getUTCDate();
  const next=new Date(Date.UTC(year,nextMonth-1,Math.min(due,last))).toISOString().slice(0,10);
  output.value=next.split('-').reverse().join('/');
}
function cardProfileChanged() { clearCardProfileQuote(); updateCardProfileDate(); }
cardProfileForm.addEventListener('input', cardProfileChanged);
cardProfileForm.addEventListener('change', cardProfileChanged);
byId('card-profile-back').addEventListener('click',()=>{
  clearCardProfileQuote();
  cardProfileForm.elements.name.focus();
});
async function refreshCardProfileMembers() {
  if (!cardProfileDialog.open) return;
  const request=++cardProfileRequest, owner=workspace, generation=accessGeneration;
  const cid=Number(cardProfileForm.elements.card_id.value);
  const list=byId('card-profile-members'), message=byId('card-profile-members-status');
  const current=()=>cardProfileDialog.open&&request===cardProfileRequest&&owner===workspace&&generation===accessGeneration
    &&cid===Number(cardProfileForm.elements.card_id.value);
  list.replaceChildren();
  message.textContent='Carregando portadores…';
  try {
    const members=await api(`/api/workspaces/${owner}/card-members/${cid}`);
    if (!current()) return;
    const kindLabels={main:'Titular',dependent:'Dependente',virtual:'Virtual'};
    for (const member of members) {
      const row=document.createElement('li'), name=document.createElement('span');
      const kind=document.createElement('span'), edit=document.createElement('button');
      row.className='catalog-item';
      name.textContent=member.name;
      kind.textContent=kindLabels[member.kind]+(member.active?'':' · Inativo');
      edit.type='button';
      edit.textContent='Editar';
      edit.setAttribute('aria-label','Editar portador '+member.name);
      edit.addEventListener('click',()=>{if(current())openCardMembers(cid,member,true,null,members);});
      row.append(name,kind,edit);
      list.append(row);
    }
    message.textContent=members.length?'':'Nenhum portador cadastrado.';
  } catch (error) {
    if (current()) message.textContent=error.message;
  }
}
function openCardProfile(card) {
  if (!card) { status('Selecione um cartão.'); return; }
  byId('archive-card-profile').textContent = card.active ? 'Inativar cartão' : 'Reativar cartão';
  cardProfileForm.reset(); clearCardProfileQuote();
  const fields = cardProfileForm.elements;
  for (const field of ['name','closing_day','due_day','closing_policy']) fields[field].value = card[field];
  fields.card_id.value = card.id;
  fields.limit.value = (card.limit_cents / 100).toFixed(2).replace('.', ',');
  fields.payment_account_id.replaceChildren(new Option('Sem vínculo','0'),
    ...bankAccounts.map(account => new Option(account.name,account.id)));
  fields.payment_account_id.value = card.payment_account_id ?? '0';
  cardProfileForm.querySelector('.form-error').hidden = true;
  updateCardProfileDate();
  cardProfileDialog.showModal();
  refreshCardProfileMembers();
}
cardProfileDialog.addEventListener('close',()=>{cardProfileRequest++; clearCardProfileQuote();});
byId('card-profile-add-member').addEventListener('click',()=>{
  if (cardProfileDialog.open) openCardMembers(Number(cardProfileForm.elements.card_id.value),null,true);
});
byId('edit-card-profile').addEventListener('click',()=>openCardProfile(cardCatalog.get(byId('card-select').value)));
byId('archive-card-profile').addEventListener('click', () => {
  const card=cardCatalog.get(cardProfileForm.elements.card_id.value); if (!card) return;
  byId('card-profile-dialog').close(); openAccountArchive(card);
});
bindSubmit(cardProfileForm, async (data,restoreControls) => {
  for (const key of ['card_id','payment_account_id','closing_day','due_day']) data[key] = Number(data[key]);
  if (!cardProfileQuote) {
    const owner=workspace, revision=cardProfileRevision;
    const quote = await api(`/api/workspaces/${owner}/card-edit-preview`, {...data,request_key:crypto.randomUUID()});
    if (!cardProfileDialog.open || revision!==cardProfileRevision || owner!==workspace) return;
    cardProfileQuote=quote;
    const values=byId('card-profile-review-values');
    const fields=cardProfileForm.elements;
    values.replaceChildren();
    for (const [label,text] of [
      ['Cartão',quote.fields.name], ['Limite total',money.format(quote.fields.limit_cents/100)],
      ['Fechamento','Dia '+data.closing_day], ['Vencimento','Dia '+data.due_day],
      ['Próxima fatura',byId('card-profile-next-due').value],
      ['Compra no fechamento',fields.closing_policy.selectedOptions[0]?.textContent],
      ['Conta vinculada',fields.payment_account_id.selectedOptions[0]?.textContent],
    ]) {
      const term=document.createElement('dt'), detail=document.createElement('dd');
      term.textContent=label; detail.textContent=text; values.append(term,detail);
    }
    const output = byId('card-profile-review-note');
    output.textContent = 'Limite disponível após a alteração: ';
    const value = document.createElement('strong'); signed(cardProfileQuote.available_cents,value);
    output.append(value, '. Saldo de abertura e lançamentos existentes serão preservados.');
    byId('card-profile-fields').hidden=true;
    byId('card-profile-preview').hidden=false;
    byId('archive-card-profile').hidden=true;
    cardProfileForm.querySelector('.cancel').hidden=true;
    byId('card-profile-back').hidden=false;
    cardProfileForm.querySelector('.primary').textContent = 'Confirmar alterações';
    restoreControls();
    byId('card-profile-back').focus();
    return;
  }
  try { await saveCommand(cardProfileForm,'card-edit',{...data,expected_signature:cardProfileQuote.signature}); }
  catch(error) { clearCardProfileQuote(); throw error; }
  byId('card-profile-dialog').close();
  window.dispatchEvent(new CustomEvent('terakron:catalog-changed'));
  await loadCards(data.card_id); status('Dados do cartão atualizados.');
});
function cardPurchaseAmount(amount, installments, mode) {
  if (!['total','installment'].includes(mode) || !Number.isInteger(installments) || installments<1 || installments>1200)
    throw new Error('Confira a forma do valor e o número de parcelas.');
  const match=MoneyInput.canonical(amount).match(/^(\d+)(?:[,.](\d{1,2}))?$/);
  if (!match) throw new Error('Informe um valor positivo com até duas casas decimais.');
  let cents=BigInt(match[1])*100n+BigInt((match[2]||'').padEnd(2,'0'));
  if(mode==='installment'){
    if(installments<2)throw Object.assign(
      new Error('Informe pelo menos duas parcelas para usar o valor de cada parcela.'),{field:'installments'});
    cents*=BigInt(installments);
  }
  if(cents<=0n || cents>99_999_999_999n)throw new Error('Valor total da compra fora do limite permitido.');
  return String(cents/100n)+'.'+String(cents%100n).padStart(2,'0');
}
function syncPurchaseAmountLabel() {
  const form=byId('purchase-form');
  const repetition=form.elements.repetition.value;
  byId('purchase-amount-label').textContent=form.dataset.mode!=='edit'&&repetition==='fixed'?'Valor por ocorrência (R$)':
    form.dataset.importedPart&&repetition==='single'?'Valor da parcela (R$)':
    repetition==='installment'&&form.elements.amount_mode.value==='installment'?'Valor de cada parcela (R$)':'Valor total (R$)';
}
byId('purchase-form').elements.amount_mode.addEventListener('change',()=>{syncPurchaseAmountLabel();const mode=byId('purchase-form').dataset.mode;if(mode==='edit')clearCardPurchaseEdit();if(mode==='new')clearPurchasePreview();});
function resetInvoiceActions() {
  byId('selected-invoice-payments').replaceChildren();
  byId('card-entry-type').replaceChildren(new Option('Compra', ''),new Option('Estorno','refund'));
}
function syncManualCardType(){
  const form=byId('purchase-form'),refund=form.dataset.mode==='new'&&byId('card-entry-type').value==='refund';
  byId('purchase-nature').textContent=refund?'Crédito na fatura':'Despesa';
  if(form.dataset.mode==='new')byId('purchase-title').textContent=refund?'Novo estorno no cartão':'Novo lançamento no cartão';
  if(refund&&!form.dataset.refundDraft){form.dataset.refundDraft=JSON.stringify([form.elements.repetition.value,form.elements.realize.value]);form.elements.repetition.value='single';form.elements.realize.value='confirmed';}
  if(!refund&&form.dataset.refundDraft){const [repeat,status]=JSON.parse(form.dataset.refundDraft);form.elements.repetition.value=repeat;form.elements.realize.value=status;delete form.dataset.refundDraft;}
  form.elements.repetition.closest('label').hidden=refund;
  byId('purchase-holder-slot').hidden=refund;
  form.elements.member_id.required=!refund;
  form.elements.member_id.disabled=refund;

  syncCardRepetition();
  byId('purchase-amount-label').textContent=refund?'Valor do estorno (R$)':'Valor total (R$)';
  form.elements.purchased.parentElement.firstChild.textContent=refund?'Data do estorno ':'Data da compra ';
  clearPurchasePreview();
}
byId('card-entry-type').addEventListener('change',syncManualCardType);
byId('new-card-purchase').addEventListener('click', () => {
  ++cardPurchaseActionGeneration;
  const card = cardCatalog.get(byId('card-select').value);
  if (!card?.active) return;
  const form = byId('purchase-form');
  setCardPurchaseMode('new');
  form.reset();
  form.elements.end_mode.value='endless';
  form.elements.amount_mode.value='installment';
  delete form.dataset.refundDraft;
  byId('card-entry-type').value='';
  syncManualCardType();
  form.elements.card_id.value = card.id;
  form.elements.member_id.replaceChildren(...cardMemberCatalog.filter(m=>m.active).map(m=>new Option(m.name,m.id)));
  // 11/12/2026: novo lançamento mantém o portador do último lançamento gravado neste cartão.
  {const last=lastPurchaseMember.get(workspace+':'+card.id);if(last&&[...form.elements.member_id.options].some(o=>o.value===last))form.elements.member_id.value=last;}
  syncCardRepetition();
  openCardReceiptsNew();
  form.elements.purchased.value = defaultEntryDate('card');
  renderPurchaseCategories();fillCardClassifications(form);
  byId('purchase-card-name').textContent = card.name;
  form.querySelector('.form-error').hidden = true;
  clearPurchasePreview();
  byId('purchase-dialog').showModal();
  suggestPurchaseInvoice();
});

const lastPurchaseMember=new Map();
let purchaseInvoiceManual=false;
let purchaseInvoiceRequest=null;
function cancelPurchaseInvoiceSuggestion(){
  purchaseInvoiceRequest?.abort();
  purchaseInvoiceRequest=null;
}
const purchaseInvoice=byId('purchase-form').elements.invoice_month;
const purchaseInvoiceNote=document.createElement('small');purchaseInvoiceNote.id='purchase-invoice-suggestion';purchaseInvoiceNote.setAttribute('role','status');purchaseInvoice.closest('.purchase-field').append(purchaseInvoiceNote);
const automaticInvoiceButton=document.createElement('button');automaticInvoiceButton.type='button';automaticInvoiceButton.className='description-link';automaticInvoiceButton.textContent='Usar fatura calculada';automaticInvoiceButton.hidden=true;purchaseInvoice.closest('.purchase-field').append(automaticInvoiceButton);
byId('purchase-form').addEventListener('reset',()=>{purchaseFormGeneration++;purchaseInvoiceManual=false;cancelPurchaseInvoiceSuggestion();purchaseInvoiceNote.textContent='';automaticInvoiceButton.hidden=true;});
purchaseInvoice.addEventListener('input',()=>{purchaseInvoiceManual=true;cancelPurchaseInvoiceSuggestion();if(byId('purchase-form').dataset.mode==='new'){purchaseInvoiceNote.textContent='Fatura escolhida manualmente.';automaticInvoiceButton.hidden=false;}});
byId('purchase-dialog').addEventListener('close',()=>{if(!byId('purchase-dialog').open)cancelPurchaseInvoiceSuggestion();});
automaticInvoiceButton.addEventListener('click',()=>{purchaseInvoiceManual=false;automaticInvoiceButton.hidden=true;clearPurchasePreview();suggestPurchaseInvoice();});
byId('purchase-form').elements.purchased.addEventListener('input',suggestPurchaseInvoice);
for(const name of ['first_installment','repetition'])byId('purchase-form').elements[name]?.addEventListener('change',suggestPurchaseInvoice);
let pendingInvoiceSuggestion;
function suggestPurchaseInvoice(){
  pendingInvoiceSuggestion=loadInvoiceSuggestion();
  return pendingInvoiceSuggestion;
}
async function loadInvoiceSuggestion(){
  cancelPurchaseInvoiceSuggestion();
  const f=byId('purchase-form');if(f.dataset.mode!=='new'||purchaseInvoiceManual||f.elements.repetition.value==='fixed')return;
  const day=f.elements.purchased.value,card=f.elements.card_id.value,owner=workspace;
  if(!day||!card)return;
  const controller=purchaseInvoiceRequest=new AbortController();
  const current=()=>purchaseInvoiceRequest===controller&&workspace===owner&&byId('purchase-dialog').open&&
    f.dataset.mode==='new'&&!purchaseInvoiceManual&&f.elements.card_id.value===card&&
    f.elements.purchased.value===day&&f.elements.repetition.value!=='fixed';
  purchaseInvoiceNote.textContent='Calculando fatura…';
  try{
    const result=await api(`/api/workspaces/${owner}/card-cycle/${card}?day=${encodeURIComponent(day)}`,undefined,controller.signal);
    if(!current())return;
    // 11/12/2026: parcela inicial > 1 desloca a fatura calculada (parcela 5 de 6 cai 4 faturas depois da compra).
    const shift=f.elements.repetition.value==='installment'?Math.max(0,(parseInt(f.elements.first_installment?.value,10)||1)-1):0;
    let month=result.month;if(shift&&/^\d{4}-\d{2}$/.test(month)){const [y,m]=month.split('-').map(Number),k=y*12+m-1+shift;month=String(Math.floor(k/12)).padStart(4,'0')+'-'+String(k%12+1).padStart(2,'0');}
    purchaseInvoice.value=month;clearPurchasePreview();purchaseInvoiceNote.textContent=shift?'Fatura calculada pelo calendário do cartão para a parcela '+(shift+1)+'. Você pode alterá-la.':'Fatura calculada pelo calendário do cartão. Você pode alterá-la.';
  }catch(error){if(current()){purchaseInvoice.value='';purchaseInvoiceNote.textContent='Não foi possível sugerir a fatura. Confira a data ou escolha o mês; o calendário será conferido na prévia.';}}
  finally{if(purchaseInvoiceRequest===controller)purchaseInvoiceRequest=null;}
}

byId('purchase-form').addEventListener('input',event=>{
  const mode=event.currentTarget.dataset.mode;
  if(mode==='new')clearPurchasePreview();
  if(mode==='edit'&&event.target.name!=='confirm_limit')clearCardPurchaseEdit();
});
bindSubmit(byId('purchase-form'), async (data,restore) => {
  const form = byId('purchase-form');
  if(form.dataset.mode==='edit')return saveCardPurchaseEdit(data,restore);
  if(form.dataset.mode==='import'){restore();return cardPurchaseImport?.apply();}

  const dateOwner=workspace,session=accessGeneration,formGeneration=purchaseFormGeneration;
  const sameSession=()=>dateOwner===workspace&&session===accessGeneration;
  const sameForm=()=>sameSession()&&formGeneration===purchaseFormGeneration&&byId('purchase-dialog').open&&form.dataset.mode==='new';
  if(!purchaseInvoiceManual&&data.repetition!=='fixed')await pendingInvoiceSuggestion;
  if(!sameForm())return;
  data.invoice_month=purchaseInvoice.value;
  if(byId('card-entry-type').value==='refund'){
    if(data.realize!=='confirmed')throw new Error('O estorno deve estar realizado. Confira o status.');
    const payload={card_id:Number(data.card_id),description:data.description,day:data.purchased,amount:cardPurchaseAmount(data.amount,1,'total'),category_id:data.category_id?Number(data.category_id):undefined};
    if(!purchasePreview){
      const generation=++purchasePreviewGeneration;
      restore();
      const cycle=await api(`/api/workspaces/${dateOwner}/card-purchase-preview`,{card_id:payload.card_id,description:data.description,purchased:data.purchased,amount:payload.amount,installments:1,first_installment:1,invoice_month:data.invoice_month,realize:false,request_key:crypto.randomUUID()});
      if(!sameForm()||generation!==purchasePreviewGeneration)return;
      payload.invoice_due=cycle.allocations[0].due;
      const quote=await api(`/api/workspaces/${dateOwner}/card-invoice-refund-preview`,{...payload,request_key:crypto.randomUUID()});
      if(!sameForm()||generation!==purchasePreviewGeneration)return;
      purchasePreview={...quote,refundPayload:payload};
      byId('purchase-allocations').replaceChildren();
      const before=document.createElement('strong'),after=document.createElement('strong');
      signed(quote.previous_cents,before);signed(quote.projected_cents,after);
      byId('purchase-preview-message').replaceChildren('Valor a pagar: ',before,' → ',after);
      byId('purchase-preview').hidden=false;form.querySelector('.primary').textContent='Confirmar estorno';
      byId('purchase-preview').scrollIntoView({block:'nearest'});return;
    }
    const accepted=purchasePreview;
    if(!accepted.refundPayload){clearPurchasePreview();throw new Error('Confira o estorno novamente.');}
    await saveCommand(form,'card-invoice-refund',{...accepted.refundPayload,expected_signature:accepted.signature});
    if(!sameSession())return;
    if(sameForm()){byId('purchase-dialog').close();clearPurchasePreview();}
    status('Estorno registrado na fatura.');await loadCardDetails();return;
  }
  const fixed=data.repetition==='fixed',single=data.repetition==='single',endless=fixed&&data.end_mode==='endless';delete data.repetition;delete data.end_mode;
  data.card_id = Number(data.card_id);
  data.member_id=Number(data.member_id);
  if(data.member_id)lastPurchaseMember.set(workspace+':'+data.card_id,String(data.member_id));
  data.contact_id=data.contact_id?Number(data.contact_id):null;
  data.installments = single?1:Number(data.installments);
  data.first_installment=single?1:Number(data.first_installment||1);
  if(fixed){data.installments=1;if(endless)delete data.count;else data.count=Number(data.count);data.interval=Number(data.interval);}else{delete data.count;delete data.interval;delete data.frequency;}
  if(!fixed && !single && data.first_installment>data.installments && Number.isInteger(data.first_installment) && data.first_installment<=1200){
    throw Object.assign(new Error(`A parcela inicial é ${data.first_installment}, mas o total informado é ${data.installments}. Se esta for a última, informe ${data.first_installment} nos dois campos. Para começar pela primeira, informe 1 em Parcela inicial e a quantidade da compra em Quantidade total de parcelas.`),{field:'installments'});
  }
  data.amount=cardPurchaseAmount(data.amount,data.installments,fixed||single?'total':data.amount_mode);
  delete data.amount_mode;
  data.category_id = data.category_id ? Number(data.category_id) : null;
  data.realize = data.realize === 'confirmed';
  if(fixed){delete data.installments;delete data.first_installment;delete data.invoice_month;}
  if(!fixed&&data.invoice_month&&form.dataset.acceptEarlier===data.invoice_month)data.accept_earlier_invoice=true;
  if (!purchasePreview) {
    const generation=++purchasePreviewGeneration;
    const current=()=>sameForm()&&generation===purchasePreviewGeneration;
    restore();
    let quote;
    try{
      quote=await api(`/api/workspaces/${dateOwner}/${fixed?(endless?'card-fixed-preview':'card-recurring-preview'):'card-purchase-preview'}`,{...data,request_key:crypto.randomUUID()});
    }catch(error){
      if(!current())return;
      // 11/12/2026 (P_CARTAO_FATURA_AVISO_01): fatura anterior à da compra vira aviso com confirmação, sem bloquear.
      if(!fixed&&data.invoice_month&&!data.accept_earlier_invoice&&/anterior à fatura da data da compra/.test(error.message||'')){
        if(await confirmEarlierInvoice(error.message)){form.dataset.acceptEarlier=data.invoice_month;form.requestSubmit();}
        return;
      }
      throw error;
    }
    if(!current())return;
    purchasePreview=quote;
    renderInstallments(byId('purchase-allocations'), fixed?purchasePreview.rows:purchasePreview.allocations);
    byId('purchase-preview-message').textContent = purchasePreview.exceeds_limit ? 'O valor supera o limite disponível.' :
      data.realize ? 'A compra realizada compromete o limite do cartão.' : 'Prevista na fatura, sem afetar o limite atual.';
    byId('purchase-preview-message').textContent+=fixed?' Valor por ocorrência: '+money.format(Number(data.amount))+(endless?'. Série sem término. Mostradas as próximas 12 ocorrências; a projeção é calculada por período.':'. '+data.count+' ocorrências, somente a primeira pode estar realizada.'):' Total: '+money.format(Number(data.amount))+'.'+(data.first_installment>1?' A partir da '+data.first_installment+'ª parcela.':'');
    byId('purchase-preview').hidden = false;
    form.querySelector('.primary').textContent = data.realize ? 'Confirmar compra realizada' : 'Salvar previsão';
    byId('purchase-preview').scrollIntoView({block:'nearest'});
    // 11/12/2026: compra à vista e única grava direto; parcelada, fixa ou acima do limite continua com a conferência.
    if(!single||purchasePreview.exceeds_limit)return;
  }
  const accepted=purchasePreview;
  if (data.realize && accepted.exceeds_limit) throw new Error('A compra realizada supera o limite disponível.');
  try {
    var savedCardPurchase=await saveCommand(form, fixed?(endless?'card-fixed':'card-recurring'):'card-purchases', {...data, expected_signature:accepted.signature});
  } catch (error) {
    if(!sameForm())return;
    if (error.status === 400) clearPurchasePreview();
    throw error;
  }
  if(!sameSession())return;
  const receiptNote=await uploadPendingCardReceipts(savedCardPurchase,data);
  rememberEntryDate(dateOwner,'card',data.purchased);
  if(sameForm()){
    byId('card-invoice-month').value=(fixed?accepted.rows:accepted.allocations)[0].due.slice(0,7);
    byId('purchase-dialog').close();
    clearPurchasePreview();
  }

  status((data.realize ? 'Compra registrada.' : 'Previsão registrada.')+(receiptNote?' '+receiptNote:''));
  await loadCardDetails();
});

function clearCardRealizationPreview() {
  cardRealizationPreview = null;
  byId('card-realization-preview').hidden = true;
  byId('card-realization-form').querySelector('.primary').textContent = 'Conferir realização';
}

function openCardRealization(item) {
  const form = byId('card-realization-form');
  form.elements.purchase_id.value = item.id;
  form.elements.expected_revision.value = item.entry.revision;
  form.elements.realized_day.value = item.entry.expected_day || item.purchased || currentFinanceDay();
  form.elements.realized_day.max = currentFinanceDay();
  byId('card-realization-description').textContent = item.entry.description;
  form.querySelector('.form-error').hidden = true;
  clearCardRealizationPreview();
  cardRealizationContext={owner:workspace,session:accessGeneration,card:byId('card-select').value};
  byId('card-realization-dialog').showModal();
}

byId('card-realization-form').addEventListener('input', clearCardRealizationPreview);
byId('card-realization-dialog').addEventListener('close',()=>{
  cardRealizationContext=null;
  clearCardRealizationPreview();
});
bindSubmit(byId('card-realization-form'), async (data,restoreControls) => {
  const context=cardRealizationContext;
  if(!context)return;
  const dialog=byId('card-realization-dialog');
  const sameCard=()=>workspace===context.owner&&accessGeneration===context.session&&byId('card-select').value===context.card;
  const current=()=>dialog.open&&cardRealizationContext===context&&sameCard();
  const form = byId('card-realization-form');
  data.purchase_id = Number(data.purchase_id);
  data.expected_revision = Number(data.expected_revision);
  if (!cardRealizationPreview) {
    const preview=await readDialogPreview(dialog,current,restoreControls,signal=>
      api(`/api/workspaces/${context.owner}/card-realization-preview`,{...data,request_key:crypto.randomUUID()},signal));
    if(!preview)return;
    cardRealizationPreview = preview;
    renderInstallments(byId('card-realization-allocations'), preview.allocations, preview.original_allocations);
    byId('card-realization-message').textContent = preview.exceeds_limit ? 'O valor supera o limite disponível.' :
      preview.calendar_changed ? 'A data efetiva altera o calendário. Confira os novos vencimentos.' : 'Os vencimentos das parcelas foram preservados.';
    byId('card-realization-preview').hidden = false;
    form.querySelector('.primary').textContent = preview.calendar_changed ? 'Confirmar compra e calendário' : 'Confirmar realização';
    return;
  }
  const quote=cardRealizationPreview;
  if (quote.exceeds_limit) throw new Error('A compra realizada supera o limite disponível.');
  try {
    await saveCommand(form, 'card-realizations', {...data, expected_signature:quote.signature});
  } catch (error) {
    if(!current())return;
    if (error.status === 400) clearCardRealizationPreview();
    throw error;
  }
  if(!sameCard())return;
  if(current()){
    byId('card-invoice-month').value=quote.allocations[0].due.slice(0,7);
    dialog.close();
  }
  status('Compra confirmada.');
  await loadCardDetails();
});

const cardPlanCancelForm = byId('card-plan-cancel-form');
const cardDeleteDialog=byId('card-delete-dialog');
const cardDeleteForm=byId('card-delete-form');
let cardDeleteReview=null,cardDeleteGeneration=0;

async function openCardDeleteReview(cardId,items,bulk,contextCurrent,occurrence=null){
  if(cardDeleteDialog.open)return;
  const owner=workspace,session=accessGeneration,generation=++cardDeleteGeneration;
  const sameSession=()=>owner===workspace&&session===accessGeneration;
  const current=()=>sameSession()&&generation===cardDeleteGeneration&&
    String(cardId)===byId('card-select').value&&!byId('cards-view').hidden&&contextCurrent();
  if(!owner||!current())return;
  const action=occurrence?'card-fixed-delete':'card-bulk-delete';
  const payload=occurrence?{series_id:occurrence.id,number:occurrence.number}:{card_id:cardId,items};
  const quoteFor=()=>api(`/api/workspaces/${owner}/${action}-preview`,{...payload,request_key:crypto.randomUUID()});
  try{
    const quote=await quoteFor();
    if(!current()||cardDeleteDialog.open)return;
    cardDeleteReview={sameSession,current,action,occurrence,quoteFor,payload:{...payload,expected_signature:quote.signature}};
    cardDeleteForm.querySelector('.form-error').hidden=true;
    cardDeleteDialog.classList.toggle('fixed-delete-compact',Boolean(occurrence));
    byId('card-delete-title').textContent=occurrence?'Você tem certeza da exclusão?':'Você realmente quer excluir?';
    byId('card-delete-note').hidden=!bulk;
    byId('card-delete-items').hidden=Boolean(occurrence);
    byId('card-delete-items').replaceChildren(...(quote.rows||[]).map(row=>{
      const item=document.createElement('li');
      item.textContent=row.description+' · compra em '+row.installments+(row.installments===1?' parcela':' parcelas');
      return item;
    }));
    cardDeleteDialog.showModal();
  }catch(error){if(current())showCardError(error);}
}
cardDeleteDialog.addEventListener('close',()=>{
  if(!cardDeleteDialog.open)cardDeleteReview=null;
});
bindSubmit(cardDeleteForm,async()=>{
  const review=cardDeleteReview;
  if(!review?.current())throw new Error('A seleção mudou. Abra novamente a confirmação.');
  let result;
  try{result=await saveCommand(cardDeleteForm,review.action,review.payload);}
  catch(error){
    if(cardDeleteReview!==review||!cardDeleteDialog.open||!review.sameSession())return;
    if(review.occurrence&&review.current()&&(error.status===400||error.status===409)){
      const quote=await review.quoteFor();
      if(review.current())review.payload.expected_signature=quote.signature;
    }
    throw error;
  }
  if(!review.sameSession())return;
  if(cardDeleteReview===review)cardDeleteDialog.close();
  await loadCardDetails();
  if(!review.sameSession()||cardDeleteDialog.open)return;
  status(review.occurrence?'Ocorrência prevista excluída. Série preservada.':
    result.count===1?'Compra excluída. Fatura e limite atualizados.':result.count+' compras excluídas. Fatura e limite atualizados.');
});

const cardPlanCancelDialog=byId('card-plan-cancel-dialog');
let cardPlanCancelContext=null;
function clearCardPlanCancelPreview() {
  cardPlanCancelPreview = null;
  byId('card-plan-cancel-preview').hidden = true;
  cardPlanCancelForm.querySelector('.primary').textContent = 'Conferir cancelamento';
}

function openCardPlanCancel(item) {
  cardPlanCancelContext={owner:workspace,session:accessGeneration};
  cardPlanCancelForm.reset();
  cardPlanCancelForm.elements.purchase_id.value = item.id;
  cardPlanCancelForm.elements.expected_revision.value = item.entry.revision;
  byId('card-plan-cancel-description').textContent = item.entry.description;
  cardPlanCancelForm.querySelector('.form-error').hidden = true;
  clearCardPlanCancelPreview();
  cardPlanCancelDialog.showModal();
}

cardPlanCancelForm.elements.reason.addEventListener('input', clearCardPlanCancelPreview);
cardPlanCancelDialog.addEventListener('close',()=>{
  if(!cardPlanCancelDialog.open)cardPlanCancelContext=null;
});
bindSubmit(cardPlanCancelForm, async (data,restoreControls) => {
  const context=cardPlanCancelContext;
  if(!context)return;
  const sameSession=()=>workspace===context.owner&&accessGeneration===context.session;
  const current=()=>cardPlanCancelDialog.open&&cardPlanCancelContext===context&&sameSession();
  const payload = {purchase_id:Number(data.purchase_id), expected_revision:Number(data.expected_revision),
    reason:data.reason.trim()};
  if (!payload.reason) throw new Error('Informe o motivo do cancelamento.');
  if (!cardPlanCancelPreview) {
    const quote=await readDialogPreview(cardPlanCancelDialog,current,restoreControls,signal=>
      api(`/api/workspaces/${context.owner}/card-plan-cancel-preview`,{
        ...payload,request_key:crypto.randomUUID(),
      },signal));
    if(!quote)return;
    cardPlanCancelPreview=quote;
    renderInstallments(byId('card-plan-cancel-allocations'), cardPlanCancelPreview.allocations);
    byId('card-plan-cancel-preview').hidden = false;
    cardPlanCancelForm.querySelector('.primary').textContent = 'Confirmar cancelamento';
    return;
  }
  try {
    await saveCommand(cardPlanCancelForm, 'card-plan-cancel', {
      ...payload, expected_signature:cardPlanCancelPreview.signature,
    });
  } catch (error) {
    if(!current())return;
    if (error.status === 400) clearCardPlanCancelPreview();
    throw error;
  }
  if(!sameSession())return;
  if(current()){
    cardPlanCancelDialog.close();
    clearCardPlanCancelPreview();
  }
  await loadCardDetails();
  if(sameSession())status('Compra prevista cancelada.');
});

const cardRefundForm = byId('card-refund-form');
function clearCardRefundPreview() {
  cardRefundPreview = null;
  byId('card-refund-preview').hidden = true;
  cardRefundForm.querySelector('.primary').textContent = 'Conferir crédito';
}

function renderCardRefundScope() {
  const fields = cardRefundForm.elements;
  const active = !fields.credit_scope.disabled;
  const installments = fields.credit_scope.value === 'installments';
  byId('card-refund-invoice-field').hidden = installments;
  byId('card-refund-installment-field').hidden = !installments;
  fields.invoice_due.disabled = !active || installments;
  fields.invoice_due.required = active && !installments;
  fields.installment_lines.disabled = !active || !installments;
  fields.installment_lines.required = active && installments;
}

function refundAllocations(lines) {
  return lines.trim().split(/\r?\n/).map(line => {
    const item = /^\s*([1-9]\d{0,3})\s*;\s*(\d+)(?:[,.](\d{1,2}))?\s*$/.exec(line);
    if (!item) throw new Error('Use uma parcela por linha no formato número; valor. Exemplo: 2;4,00.');
    const cents = Number(item[2]) * 100 + Number((item[3] ?? '').padEnd(2, '0'));
    if (!Number.isSafeInteger(cents) || cents <= 0) throw new Error('Informe um valor válido para cada parcela.');
    return {number:Number(item[1]), cents};
  });
}

function openCardRefund(card, item) {
  const dialog = byId('card-refund-dialog');
  const message = byId('card-refund-message');
  const rows = byId('card-refund-rows');
  const more = byId('card-refund-more');
  const version = ++cardRefundVersion;
  const fields = cardRefundForm.elements;
  cardRefundForm.reset();
  fields.purchase_id.value = item.id;
  fields.day.value = currentFinanceDay();
  fields.day.min = item.entry.realized_day;
  fields.day.max = currentFinanceDay();
  byId('card-refund-description').textContent = item.entry.description;
  cardRefundForm.querySelector('.form-error').hidden = true;
  clearCardRefundPreview();
  rows.replaceChildren();
  more.hidden = true;
  byId('card-refund-history').open = false;
  dialog.showModal();

  async function history(before = null) {
    message.textContent = 'Carregando histórico…';
    more.disabled = true;
    try {
      const path = `/api/workspaces/${workspace}/card-purchase-credits/${item.id}`;
      const result = await api(path + (before === null ? '' : '?before=' + before));
      if (!dialog.open || version !== cardRefundVersion) return;
      if (!fields.invoice_due.value && result.first_due) fields.invoice_due.value = result.first_due;
      for (const credit of result.rows) {
        const row = document.createElement('li');
        const day = credit.day.split('-').reverse().join('/');
        row.className = 'row';
        const description = document.createElement('span');
        description.textContent = `${day} · ${money.format(credit.cents / 100)}`;
        if (credit.reason) appendSecondary(description, 'panel-note', credit.reason);
        row.append(description);
        if (credit.cancellation_reason) {
          appendSecondary(description, 'panel-note', 'Cancelado · ' + credit.cancellation_reason);
        } else {
          const cancel = document.createElement('button');
          cancel.type = 'button';
          cancel.className = 'icon';
          cancel.textContent = '×';
          cancel.title = 'Cancelar crédito';
          cancel.setAttribute('aria-label', 'Cancelar crédito de ' + day);
          cancel.addEventListener('click', () => {
            dialog.close();
            openCardRefundCancel(item, credit);
          });
          row.append(cancel);
        }
        rows.append(row);
      }
      message.textContent = rows.children.length ? '' : 'Nenhum crédito registrado.';
      more.textContent = 'Créditos anteriores';
      more.hidden = result.next_before === null;
      more.onclick = () => history(result.next_before);
    } catch (error) {
      if (!dialog.open || version !== cardRefundVersion) return;
      if (error.status === 401) {
        resetSession();
        status(error.message);
        return;
      }
      message.textContent = error.message;
      more.textContent = 'Tentar novamente';
      more.hidden = false;
      more.onclick = () => history(before);
    } finally {
      if (version === cardRefundVersion) more.disabled = false;
    }
  }

  cardRefundForm.querySelector('.primary').hidden = !card.active;
  for (const field of [fields.amount, fields.day, fields.credit_scope, fields.reason]) field.disabled = !card.active;
  renderCardRefundScope();
  if (!card.active) byId('card-refund-history').open = true;
  history();
}

cardRefundForm.addEventListener('input', clearCardRefundPreview);
cardRefundForm.elements.credit_scope.addEventListener('change', renderCardRefundScope);
bindSubmit(cardRefundForm, async (data,restoreControls) => {
  const dialog=byId('card-refund-dialog'),version=cardRefundVersion;
  const owner=workspace,session=accessGeneration;
  const sameSession=()=>workspace===owner&&accessGeneration===session;
  const current=()=>dialog.open&&version===cardRefundVersion&&sameSession();
  data.purchase_id = Number(data.purchase_id);
  const installments = data.credit_scope === 'installments';
  if (installments) data.allocations = refundAllocations(data.installment_lines);
  delete data.credit_scope;
  delete data.installment_lines;
  const previewRoute = installments ? 'card-refund-installments-preview' : 'card-refund-preview';
  const saveRoute = installments ? 'card-refund-installments' : 'card-refunds';
  if (!cardRefundPreview) {
    const quote=await readDialogPreview(dialog,current,restoreControls,signal=>
      api(`/api/workspaces/${owner}/${previewRoute}`,{...data,request_key:crypto.randomUUID()},signal));
    if(!quote)return;
    cardRefundPreview=quote;
    renderInstallments(byId('card-refund-allocations'), cardRefundPreview.allocations);
    byId('card-refund-preview').hidden = false;
    cardRefundForm.querySelector('.primary').textContent = 'Confirmar crédito';
    return;
  }
  try {
    await saveCommand(cardRefundForm, saveRoute, {...data, expected_signature:cardRefundPreview.signature});
  } catch (error) {
    if(!current())return;
    if (error.status === 400) clearCardRefundPreview();
    throw error;
  }
  if(!sameSession())return;
  if(current()){
    dialog.close();
    clearCardRefundPreview();
  }
  await loadCardDetails();
  if(sameSession())status('Crédito registrado na fatura.');
});

const refundCancelForm = byId('card-refund-cancel-form');
const refundCancelDialog = byId('card-refund-cancel-dialog');
let refundCancelContext=null;
function clearCardRefundCancelPreview() {
  cardRefundCancelPreview = null;
  byId('card-refund-cancel-preview').hidden = true;
  byId('card-refund-cancel-limit').hidden = true;
  refundCancelForm.elements.confirm_limit.checked = false;
  refundCancelForm.querySelector('.primary').textContent = 'Conferir cancelamento';
}

function openCardRefundCancel(item, credit) {
  refundCancelContext={owner:workspace,session:accessGeneration};
  refundCancelForm.reset();
  refundCancelForm.elements.reversal_id.value = credit.reversal_id;
  byId('card-refund-cancel-description').textContent = `${item.entry.description} · ${money.format(credit.cents / 100)}`;
  refundCancelForm.querySelector('.form-error').hidden = true;
  clearCardRefundCancelPreview();
  refundCancelDialog.showModal();
}

refundCancelForm.elements.reason.addEventListener('input', clearCardRefundCancelPreview);
refundCancelDialog.addEventListener('close',()=>{
  if(!refundCancelDialog.open)refundCancelContext=null;
});
bindSubmit(refundCancelForm, async (data,restoreControls) => {
  const context=refundCancelContext;
  if(!context)return;
  const sameSession=()=>workspace===context.owner&&accessGeneration===context.session;
  const current=()=>refundCancelDialog.open&&refundCancelContext===context&&sameSession();
  const reversalId = Number(data.reversal_id);
  const reason = data.reason.trim();
  if (!reason) throw new Error('Informe o motivo do cancelamento.');
  if (!cardRefundCancelPreview) {
    const quote=await readDialogPreview(refundCancelDialog,current,restoreControls,signal=>
      api(`/api/workspaces/${context.owner}/card-refund-cancel-preview`,{
        reversal_id:reversalId,request_key:crypto.randomUUID(),
      },signal));
    if(!quote)return;
    cardRefundCancelPreview=quote;
    renderInstallments(byId('card-refund-cancel-allocations'), cardRefundCancelPreview.current.allocations);
    byId('card-refund-cancel-preview').hidden = false;
    byId('card-refund-cancel-limit').hidden = !cardRefundCancelPreview.exceeds_limit;
    refundCancelForm.querySelector('.primary').textContent = 'Confirmar cancelamento';
    return;
  }
  if (cardRefundCancelPreview.exceeds_limit && !data.confirm_limit) {
    throw new Error('Confirme que o cartão ficará acima do limite.');
  }
  try {
    await saveCommand(refundCancelForm, 'card-refund-cancel', {
      reversal_id:reversalId, reason, expected_signature:cardRefundCancelPreview.signature,
      confirm_limit_exceeded:Boolean(data.confirm_limit),
    });
  } catch (error) {
    if(!current())return;
    if (error.status === 400) clearCardRefundCancelPreview();
    throw error;
  }
  if(!sameSession())return;
  if(current()){
    refundCancelDialog.close();
    clearCardRefundCancelPreview();
  }
  await loadCardDetails();
  if(sameSession())status('Crédito cancelado. O valor voltou à fatura.');
});

function clearPaymentPreview() {
  paymentPreview = null;
  byId('payment-preview').textContent = '';
  byId('payment-preview').hidden = true;
  byId('payment-form').querySelector('.primary').textContent = 'Conferir pagamento';
}

let paymentContext = null;
function openPayment(card, invoice, due) {
  const form = byId('payment-form');
  const plan = invoice.payment_plan;
  paymentContext={owner:workspace,session:accessGeneration,card:byId('card-select').value,planId:plan?.id??null};
  form.reset();
  form.elements.card_id.value = card.id;
  form.elements.invoice_due.value = invoice.due ?? '';
  form.elements.source_id.replaceChildren(new Option('Selecione a conta',''),
    ...bankAccounts.map(account => new Option(account.name, account.id)));
  const source = plan?.source_id ?? card.payment_account_id;
  if (bankAccounts.some(account => account.id === source)) {
    form.elements.source_id.value = String(source);
  }
  form.elements.day.value = currentFinanceDay();
  const cents = plan ? Math.min(invoice.remaining_cents, plan.cents) : invoice.remaining_cents;
  form.elements.amount.value = (cents / 100).toFixed(2).replace('.', ',');
  byId('payment-invoice').textContent = `${card.name} · ${due}`;
  form.querySelector('.form-error').hidden = true;
  clearPaymentPreview();
  byId('payment-dialog').showModal();
}

byId('payment-form').addEventListener('input', clearPaymentPreview);
function resetPaymentDialog(){
  paymentContext=null;
  clearPaymentPreview();
  const form=byId('payment-form');
  form.reset();
  form.elements.source_id.replaceChildren();
  byId('payment-invoice').textContent='';
}
byId('payment-dialog').addEventListener('close',()=>{
  if(!byId('payment-dialog').open)resetPaymentDialog();
});
bindSubmit(byId('payment-form'), async (data,restoreControls) => {
  const context=paymentContext;
  if(!context)return;
  const dialog=byId('payment-dialog');
  const sameCard=()=>workspace===context.owner&&accessGeneration===context.session&&byId('card-select').value===context.card;
  const current=()=>dialog.open&&paymentContext===context&&sameCard();
  const form = byId('payment-form');
  data.card_id = Number(data.card_id);
  data.source_id = Number(data.source_id);
  if (context.planId !== null) data.plan_id = context.planId;
  if (!paymentPreview) {
    const preview=await readDialogPreview(dialog,current,restoreControls,signal=>
      api(`/api/workspaces/${context.owner}/card-payment-preview`,{...data,request_key:crypto.randomUUID()},signal));
    if(!preview)return;
    if (preview.bank_negative || preview.overpayment) {
      throw new Error(preview.bank_negative ? 'O pagamento deixaria a conta com saldo negativo.' :
        'Informe um valor até o restante da fatura e da dívida do cartão.');
    }
    paymentPreview = preview;
    const projected = document.createElement('strong');
    signed(preview.projected_card_balance_cents, projected);
    const notice = byId('payment-preview');
    const invoiceRemaining = document.createElement('strong');
    signed(preview.projected_invoice_remaining_cents, invoiceRemaining);
    notice.replaceChildren('Restante desta fatura após o pagamento: ', invoiceRemaining,
      '. Saldo total do cartão após o pagamento: ', projected, '.');
    notice.hidden = false;
    form.querySelector('.primary').textContent = 'Confirmar pagamento realizado';
    return;
  }
  try {
    await saveCommand(form, 'card-payments', {...data, expected_signature:paymentPreview.signature});
  } catch (error) {
    if(!current())return;
    if (error.status === 400) clearPaymentPreview();
    throw error;
  }
  if(!sameCard())return;
  if(current())dialog.close();
  status('Pagamento registrado como transferência.');
  await loadLists();
  if(sameCard())await loadCardDetails();
});

const paymentCancelForm = byId('payment-cancel-form');
const paymentCancelDialog = byId('payment-cancel-dialog');
let paymentCancelContext = null;
function clearPaymentCancelPreview() {
  paymentCancelPreview = null;
  byId('payment-cancel-preview').textContent = '';
  byId('payment-cancel-preview').hidden = true;
  byId('payment-cancel-limit').hidden = true;
  paymentCancelForm.elements.confirm_limit.checked = false;
  paymentCancelForm.querySelector('.primary').textContent = 'Conferir cancelamento';
}

const ledgerReversalForm = byId('ledger-reversal-form');
const ledgerReversalDialog = byId('ledger-reversal-dialog');
let ledgerReversal = null;
async function openLedgerReversal(item, button) {
  const owner=workspace,session=accessGeneration,request=++ledgerActionGeneration;
  const current=()=>workspace===owner&&accessGeneration===session&&request===ledgerActionGeneration&&button.isConnected;
  button.disabled = true;
  try {
    const form = ledgerReversalForm;
    const cancel = Boolean(item.reversal_id);
    const quote = cancel ? null : await api(`/api/workspaces/${owner}/ledger-reversal-preview`,
      {reference:item.reversal_reference,request_key:crypto.randomUUID()});
    const cancellation = cancel ? await api(`/api/workspaces/${owner}/ledger-reversal-cancel-preview`,
      {reversal_id:item.reversal_id,request_key:crypto.randomUUID()}) : null;
    if(!current()||ledgerReversalDialog.open)return;
    if (cancellation?.canceled) throw new Error('Este estorno já foi cancelado. Atualize o extrato.');
    ledgerReversal = {item,quote,owner,session};
    form.reset();
    clearBalanceConfirmation(form);
    const fields = byId('ledger-reversal-fields');
    fields.hidden = fields.disabled = cancel || !quote.remaining_cents;
    form.elements.reason.required = cancel;
    form.elements.reason.parentElement.hidden = !cancel && !quote.remaining_cents;
    form.querySelector('.primary').hidden = !cancel && !quote.remaining_cents;
    form.querySelector('.primary').textContent = cancel ? 'Confirmar cancelamento' : 'Registrar estorno';
    form.querySelector('.form-error').hidden = true;
    byId('ledger-reversal-title').textContent = cancel ? 'Cancelar estorno' : 'Estornos do lançamento';
    const summary = byId('ledger-reversal-summary');
    if (cancel) {
      const {description,day} = cancellation.original;
      summary.textContent = `${item.description} · Lançamento original preservado: ${description} · ${day.split('-').reverse().join('/')}`;
    } else {
      summary.textContent = item.description + ' · Disponível para estornar: ' + money.format(quote.remaining_cents/100);
    }
    const history = byId('ledger-reversal-history');
    history.replaceChildren();
    for (const row of quote?.reversals ?? []) {
      const line = document.createElement('li');
      line.textContent = row.day.split('-').reverse().join('/') + ' · ' + money.format(row.cents/100) +
        (row.canceled ? ' · Cancelado: ' + row.cancellation.reason : ' · Registrado');
      history.append(line);
    }
    history.hidden = !history.childElementCount;
    if(quote) {
      form.elements.day.value = currentFinanceDay();
      form.elements.day.min = quote.original.day;
      form.elements.day.max = currentFinanceDay();
      form.elements.amount.value = (quote.remaining_cents/100).toFixed(2).replace('.',',');
      form.elements.description.value = ('Estorno: ' + item.description).slice(0,160);
    }
    // P_ESTORNO_EDICAO_01 (11/12/2026): editar o estorno troca a contrapartida numa única transação.
    let editButton=byId('ledger-reversal-edit');
    if(!editButton){editButton=document.createElement('button');editButton.type='button';editButton.id='ledger-reversal-edit';editButton.className='secondary';editButton.textContent='Editar estorno';form.querySelector('.actions')?.prepend(editButton)}
    editButton.hidden=!cancel;
    editButton.onclick=()=>{
      ledgerReversal.mode='edit';editButton.hidden=true;fields.hidden=fields.disabled=false;
      form.elements.reason.required=false;
      form.elements.day.min=cancellation.original.day;form.elements.day.max=currentFinanceDay();
      form.elements.day.value=item.day;form.elements.amount.value=(Math.abs(item.cents)/100).toFixed(2).replace('.',',');
      form.elements.description.value=item.description.slice(0,160);
      form.querySelector('.primary').textContent='Salvar edição';byId('ledger-reversal-title').textContent='Editar estorno';
      form.elements.amount.focus();
    };
    ledgerReversalDialog.showModal();
  } catch(error) {
    if(current())status(error.message,true);
  } finally {
    button.disabled = false;
  }
}
function resetLedgerReversalDialog(){
  ledgerReversal=null;
  ledgerReversalForm.reset();
  clearBalanceConfirmation(ledgerReversalForm);
  byId('ledger-reversal-summary').replaceChildren();
  byId('ledger-reversal-history').replaceChildren();
}
ledgerReversalDialog.addEventListener('close',()=>{
  if(!ledgerReversalDialog.open)resetLedgerReversalDialog();
});
bindSubmit(ledgerReversalForm,async data=>{
  const context=ledgerReversal;
  if(!context)return;
  const {item,quote,owner,session}=context;
  const sameSession=()=>workspace===owner&&accessGeneration===session;
  const current=()=>ledgerReversalDialog.open&&ledgerReversal===context&&sameSession();
  try{
    if(item.reversal_id&&context.mode==='edit'){
      await saveCommand(ledgerReversalForm,'ledger-reversal-edit',{reversal_id:item.reversal_id,amount:data.amount,day:data.day,description:data.description,reason:data.reason||''});
    }else if(item.reversal_id){
      await saveCommand(ledgerReversalForm,'ledger-reversal-cancel',{reversal_id:item.reversal_id,reason:data.reason});
    }else{
      await saveCommand(ledgerReversalForm,'ledger-reversal',{...data,reference:item.reversal_reference,signature:quote.signature});
    }
  }catch(error){
    if(current())throw error;
    return;
  }
  if(!sameSession())return;
  if(current())ledgerReversalDialog.close();
  await loadLists();
  if(!sameSession())return;
  await refresh();
  if(sameSession())status(context.mode==='edit'?'Estorno editado.':item.reversal_id?'Estorno cancelado.':'Estorno registrado.');
});

function openPaymentCancel(item) {
  paymentCancelContext={owner:workspace,session:accessGeneration};
  paymentCancelForm.reset();
  paymentCancelForm.elements.payment_id.value = item.card_payment_id;
  const day = item.day.split('-').reverse().join('/');
  byId('payment-cancel-description').textContent = `${money.format(Math.abs(item.cents) / 100)} · ${day} · ${item.account}`;
  paymentCancelForm.querySelector('.form-error').hidden = true;
  clearPaymentCancelPreview();
  paymentCancelDialog.showModal();
}

paymentCancelForm.elements.reason.addEventListener('input', clearPaymentCancelPreview);
function resetPaymentCancelDialog(){
  paymentCancelContext=null;
  clearPaymentCancelPreview();
  paymentCancelForm.reset();
  byId('payment-cancel-description').textContent='';
}
paymentCancelDialog.addEventListener('close',()=>{
  if(!paymentCancelDialog.open)resetPaymentCancelDialog();
});
bindSubmit(paymentCancelForm, async (data,restoreControls) => {
  const context=paymentCancelContext;
  if(!context)return;
  const sameSession=()=>workspace===context.owner&&accessGeneration===context.session;
  const current=()=>paymentCancelDialog.open&&paymentCancelContext===context&&sameSession();
  const paymentId = Number(data.payment_id);
  const reason = data.reason.trim();
  if (!reason) throw new Error('Informe o motivo do cancelamento.');
  if (!paymentCancelPreview) {
    const quote=await readDialogPreview(paymentCancelDialog,current,restoreControls,signal=>
      api(`/api/workspaces/${context.owner}/card-payment-cancel-preview`,{payment_id:paymentId,request_key:crypto.randomUUID()},signal));
    if(!quote)return;
    paymentCancelPreview=quote;
    const preview = byId('payment-cancel-preview');
    preview.textContent = 'Valor a pagar após o cancelamento: ';
    const amount = document.createElement('strong');
    signed(paymentCancelPreview.projected_invoice_remaining_cents, amount);
    preview.append(amount, '.');
    preview.hidden = false;
    byId('payment-cancel-limit').hidden = !paymentCancelPreview.exceeds_limit;
    paymentCancelForm.querySelector('.primary').textContent = 'Confirmar cancelamento';
    return;
  }
  if (paymentCancelPreview.exceeds_limit && !data.confirm_limit) {
    throw new Error('Confirme que o cartão ficará acima do limite.');
  }
  try {
    await saveCommand(paymentCancelForm, 'card-payment-cancel', {
      payment_id:paymentId, reason, expected_signature:paymentCancelPreview.signature,
      confirm_limit_exceeded:Boolean(data.confirm_limit),
    });
  } catch (error) {
    if(!current())return;
    if (error.status === 400) clearPaymentCancelPreview();
    throw error;
  }
  if(!sameSession())return;
  if(current())paymentCancelDialog.close();
  await loadLists();
  if(!sameSession())return;
  if (byId('cards-view').hidden) await refresh();
  else await loadCardDetails();
  if(sameSession())status('Pagamento cancelado. O valor voltou à fatura.');
});

byId('budget-month').addEventListener('change', loadBudget);
byId('budget-kind').addEventListener('change', () => {
  if (loadedBudget) renderBudget(loadedBudget);
});
bindSubmit(byId('budget-form'), async (data,restoreControls) => {
  const form = byId('budget-form');
  const draft=budgetTargetDraft;
  if(!draft)return;
  const dialog=byId('budget-dialog');
  const sameSession=()=>workspace===draft.owner&&accessGeneration===draft.session;
  const current=()=>dialog.open&&budgetTargetDraft===draft&&sameSession();
  data.category_id = Number(data.category_id);
  data.kind=draft.kind;
  if(data.scope==='month')data.expected_monthly=draft.expectedMonthly;
  if(data.scope==='forward'){
    if(draft.expectedTerm)data.expected_term=draft.expectedTerm;
    else data.expected_default=draft.expectedDefault;
  }
  dialog.addEventListener('close',restoreControls,{once:true});
  try{
    await saveCommand(form,'budget',data);
  }catch(error){
    if(current())throw error;
    return;
  }finally{
    dialog.removeEventListener('close',restoreControls);
  }
  if(!sameSession())return;
  if(current()){
    dialog.close();
    status('Meta salva.');
  }
  await loadBudget();
});

const categoryForm=byId('category-form');
let categoryDraft=null;
function categoryFields(){
  const {name,kind,subcategory_name:subcategory}=categoryForm.elements;
  const key=value=>value.trim().normalize('NFC').toLocaleLowerCase('pt-BR');
  const active=(classifications?.categories??[]).filter(item=>!item.unavailable);
  const roots=active.filter(item=>item.parent_id===null);
  const matches=roots.filter(item=>key(item.name)===key(name.value));
  const root=categoryDraft?.newRoot ? undefined :
    matches.length===1?matches[0]:matches.find(item=>item.kind===kind.value);
  const children=root?active.filter(item=>item.parent_id===root.id):[];
  const child=children.find(item=>key(item.name)===key(subcategory.value));
  return {roots,children,root,child,name:root?.name??name.value.trim(),
    subcategory:child?.name??subcategory.value.trim(),kind:root?.scope??root?.kind??kind.value};
}
function renderCategoryGoalSummary(){
  const {name,subcategory}=categoryFields(),summary=byId('category-goal-summary');
  summary.replaceChildren();
  for(const [target,goal] of categoryDraft?.goals??[]){
    const text=document.createElement('p');text.className='panel-note';
    text.textContent=(target==='category'?name:subcategory)+' · R$ '+MoneyInput.format(MoneyInput.cents(goal.amount))+
      ' por mês · '+goal.months.length+' mês(es) de '+goal.year;
    summary.append(text);
  }
}
function updateCategoryFields(event){
  const fields=categoryFields(),{kind}=categoryForm.elements;
  if(event?.target===kind&&!fields.root)categoryDraft.lastKind=kind.value;
  kind.value=fields.root?.scope??fields.root?.kind??categoryDraft.lastKind;
  kind.disabled=Boolean(fields.root);
  byId('category-type-note').hidden=!fields.root;
  const goalKind=fields.root?.kind??(kind.value==='both'?'expense':kind.value);
  byId('category-set-goal').textContent=goalKind==='income'?'Definir meta de receitas':'Definir meta de despesas';
  for(const [id,items] of [['category-root-options',fields.roots],['category-child-options',fields.children]]){
    byId(id).replaceChildren(...[...new Set(items.map(item=>item.name))].map(name=>new Option(name,name)));
  }
  renderCategoryGoalSummary();
}
function loadCategoryGoalDraft(context){
  const key=budgetScheduleTarget.value;
  context.editingTarget=key;
  const target=context.targets[key];
  const previous=context.draftValues.get(key)??context.draft.goals.get(key);
  const fields=budgetScheduleForm.elements;
  context.category=target.id;
  fields.year.value=previous?.year??(byId('budget-month').value||currentFinanceDay()).slice(0,4);
  fields.amount.value=previous?.amount??'';
  fields.duration.value=previous?.duration??(previous?.term_end==='forever'?'forever':previous?.term_end&&previous.term_end!==fields.year.value?'until':'year');
  fields.lastYear.value=previous?.lastYear??(fields.duration.value==='until'?previous.term_end:'');
  updateBudgetTermEnd();
  context.initialAmount=fields.amount.value;
  context.enteredAmount=previous?.enteredAmount??Boolean(previous);
  context.enteredMonths=previous?.enteredMonths??Boolean(previous);
  for(const box of budgetScheduleBoxes)box.checked=previous?.months.includes(Number(box.value))??false;
  updateBudgetScheduleSelection();
  void readBudgetSchedule(context);
}
byId('category-set-goal').addEventListener('click',()=>{
  if(!categoryDraft||!categoryForm.elements.name.reportValidity()||budgetScheduleDialog.open)return;
  budgetScheduleContext?.controller?.abort();
  const fields=categoryFields(),targets={category:{id:fields.root?.id??null,name:fields.name}};
  if(fields.subcategory)targets.subcategory={id:fields.child?.id??null,name:fields.name+' / '+fields.subcategory};
  budgetScheduleForm.reset();
  budgetScheduleForm.querySelector('.form-error').hidden=true;
  budgetScheduleForm.querySelector('.cancel').textContent='Voltar';budgetScheduleForm.querySelector('.cancel').dataset.confirmBack='';
  budgetScheduleSubmit.textContent='Aplicar meta';
  byId('budget-schedule-category').hidden=true;
  byId('budget-schedule-target-field').hidden=false;
  budgetScheduleTarget.replaceChildren(...Object.entries(targets).map(([key,value])=>new Option(value.name,key)));
  budgetScheduleTarget.value=fields.subcategory?'subcategory':'category';
  const context=budgetScheduleContext={owner:workspace,draft:categoryDraft,targets,draftValues:new Map(),schedule:null};
  budgetScheduleDialog.showModal();
  loadCategoryGoalDraft(context);
});
function openNewCategory({name='',kind='expense',parentId='',rootName='',onSaved}={}) {
  const dialog = byId('category-dialog');
  if (dialog.open) return;
  categoryForm.reset();
  categoryForm.querySelector('.form-error').hidden = true;
  const parent=classifications?.categories.find(item=>String(item.id)===String(parentId));
  categoryDraft={owner:workspace,onSaved,goals:new Map(),lastKind:kind,newRoot:false};
  categoryForm.elements.name.value=parent?.name??(rootName||name);
  categoryForm.elements.subcategory_name.value=parent||rootName?name:'';
  categoryForm.elements.kind.value=kind;
  updateCategoryFields();
  dialog.showModal();
}
byId('new-category').addEventListener('click', () => openNewCategory());
byId('category-dialog').addEventListener('close', () => { if(!byId('category-dialog').open)categoryDraft=null; });
window.addEventListener('terakron:new-category', event => openNewCategory(event.detail));
categoryForm.addEventListener('input',event=>{if(categoryDraft)updateCategoryFields(event);});
for(const button of categoryForm.querySelectorAll('[data-category-focus]'))button.addEventListener('click',()=>{
  const key=button.dataset.categoryFocus,field=categoryForm.elements[key];
  if(key==='name'&&categoryFields().root){
    categoryDraft.newRoot=true;
    updateCategoryFields();
  }
  field.focus();field.select();
});
bindSubmit(categoryForm, async () => {
  const draft=categoryDraft;
  if(!draft||draft.owner!==workspace)return;
  const {root,child,name,subcategory,kind}=categoryFields();
  const goals=[...draft.goals.values()].map(({identity,...goal})=>{
    const target=goal.target==='category'?root:child;
    if((target?.id??null)!==identity||goal.target==='subcategory'&&!subcategory){
      throw new Error('A categoria ou subcategoria da meta mudou. Confira a meta antes de salvar.');
    }
    return goal;
  });
  const data={name,kind,subcategory_name:subcategory,goals,category_id:root?.id??null,subcategory_id:child?.id??null};
  const saved=await saveCommand(categoryForm,'category-tree',data);
  if(workspace!==draft.owner||categoryDraft!==draft)return;
  try{
    await loadLists(true);
    if(workspace!==draft.owner||categoryDraft!==draft)return;
    await draft.onSaved?.(saved);
    status('Categoria salva.');
  }catch(error){
    if(workspace===draft.owner)status('Categoria salva. '+error.message);
  }finally{
    if(categoryDraft===draft)byId('category-dialog').close();
  }
  if(workspace===draft.owner)await loadBudget();
});
bindSubmit(byId('budget-defaults'), async () => {
  await saveCommand(byId('budget-defaults'), 'category-defaults', {});
  await loadLists(true);
  await loadBudget();
});

byId('agree').addEventListener('click', () => {
  accessGeneration++;
  setMode('login');
  byId('invite-consent').checked = true;
  show('access');
});
byId('decline').addEventListener('click', () => {accessGeneration++;show('thanks');});
byId('access-mode').addEventListener('click', () => {
  accessGeneration++;status();
  setMode(accessMode === 'login' ? 'register' : 'login');
});
byId('access-recovery').addEventListener('click', () => {
  accessGeneration++;
  status();setMode('recovery-email-request');byId('alias').focus();
});
byId('access-operator-recovery').addEventListener('click',()=>byId('access-help-dialog').showModal());
byId('access-help-close').addEventListener('click',()=>byId('access-help-dialog').close());
byId('access-about').addEventListener('click',()=>{accessGeneration++;byId('access-help-dialog').close();show('notice');});
byId('support-recovery').addEventListener('click',()=>{accessGeneration++;byId('access-help-dialog').close();recoveryStrong=false;status();setMode('recovery-code');byId('alias').focus();});
function setPasswordEye(show,id='access-show-password',subject='senha'){
  const button=byId(id),label=(show?'Ocultar ':'Mostrar ')+subject;
  button.setAttribute('aria-label',label);button.title=label;button.setAttribute('aria-pressed',String(show));
}
byId('access-show-password').addEventListener('click',()=>{const input=byId('password'),show=input.type==='password';input.type=show?'text':'password';setPasswordEye(show);});
byId('access-show-confirmation').addEventListener('click',()=>{const input=byId('access-confirmation'),show=input.type==='password';input.type=show?'text':'password';setPasswordEye(show,'access-show-confirmation','confirmação da senha');});
byId('signup-correct-email').addEventListener('click',()=>{accessGeneration++;signupContext=null;status();setMode('register');byId('registration-email').focus();});
byId('signup-resend').addEventListener('click',async()=>{
  const button=byId('signup-resend');
  if(!signupDraft)return;
  button.disabled=true;
  const generation=++accessGeneration;
  try{
    const result=await api('/api/beta/signup-request',signupDraft);
    if(generation!==accessGeneration)return;
    signupContext=result;setMode('register-code');status(result.result);
  }catch(error){if(generation===accessGeneration)status(error.message);}
  finally{button.disabled=false;}
});
bindSubmit(byId('access-form'), async data => {
  accessGeneration++;
  const generation=accessGeneration;
  const loginName=data.alias.trim().toLowerCase();
  const credentials = {email:loginName.includes('@')?loginName:loginName+'@example.invalid', password: data.password};
  if(accessMode==='register'){
    if(!data.notice_consent)throw new Error('Confirme os dados para continuar.');
    const draft={email:credentials.email,contact_email:data.contact_email.trim(),...(data.invite?.trim()?{invite:data.invite.trim()}:{}),accepted_notice:document.body.dataset.notice};
    const result=await api('/api/beta/signup-request',draft);if(generation!==accessGeneration)return;
    signupDraft=draft;signupContext=result;setMode('register-code');status(result.result);byId('signup-code').focus();return;
  }
  if(accessMode==='register-code'){
    if(!signupContext)throw new Error('Comece o cadastro novamente.');
    const result=await api('/api/beta/signup-verify',{flow:signupContext.flow,code:data.signup_code});if(generation!==accessGeneration)return;
    signupContext={...signupContext,grant:result.grant};setMode('register-password');status(result.result);byId('password').focus();return;
  }
  if(accessMode==='register-password'){
    if(!signupContext?.grant)throw new Error('Confirme seu e-mail novamente.');
    if(!passwordStrength(data.password).valid)throw new Error(passwordRule);
    if(data.password!==data.confirmation)throw new Error('A nova senha e a confirmação devem ser iguais.');
    const result=await api('/api/beta/signup-finish',{flow:signupContext.flow,grant:signupContext.grant,password:data.password,confirmation:data.confirmation});if(generation!==accessGeneration)return;
    setMode('login');byId('alias').value=result.email;status(result.result);byId('password').focus();return;
  }
  if(accessMode==='recovery-email-request'){
    const result=await api('/api/beta/recovery-email-request',{email:loginName});if(generation!==accessGeneration)return;
    setMode('recovery-email-verify');status(result.result);return;
  }
  if(accessMode==='recovery-email-verify'){
    const result=await api('/api/beta/recovery-email-verify',{email:loginName,temporary_password:data.password});if(generation!==accessGeneration)return;
    emailRecoveryContext={email:loginName,grant:result.grant};byId('password').value='';byId('recovery-password-form').reset();byId('recovery-password-form').querySelector('.form-error').hidden=true;byId('recovery-password-email').textContent=loginName;byId('recovery-password-dialog').showModal();return;
  }
  if (accessMode === 'recovery-code') {
    const result = await api('/api/beta/recovery-code', {email:credentials.email, code:data.password});
    if(generation!==accessGeneration)return;
    recoveryGrant = result.grant;
    recoveryStrong=result.password_policy==='strong';
    setMode('recovery-password');
    return;
  }
  if (accessMode === 'recovery-password') {
    if(!passwordStrength(data.password).valid)throw new Error(passwordRule);
    if(data.password!==data.confirmation)throw new Error('A nova senha e a confirmação devem ser iguais.');
    await api('/api/beta/recovery-password', {...credentials, grant:recoveryGrant,confirmation:data.confirmation});
    if(generation!==accessGeneration)return;
    setMode('login');
    status('Senha alterada. Entre com sua nova senha.');
    return;
  }
  const result = await api('/api/beta/login', credentials);
  if(generation!==accessGeneration)return;
  if(result.second_factor){openSecondFactorLogin(result,generation);return;}
  await enterWorkspace(result);
});
let releaseEmailRecoveryForm=null;
bindSubmit(byId('recovery-password-form'),async (data,restoreControls)=>{
  const context=emailRecoveryContext;if(!context)throw new Error('Solicite uma nova recuperação.');
  if(!passwordStrength(data.password).valid)throw new Error(passwordRule);
  if(data.password!==data.confirmation)throw new Error('A nova senha e a confirmação devem ser iguais.');
  const dialog=byId('recovery-password-dialog');
  const isCurrent=()=>dialog.open&&emailRecoveryContext===context;
  releaseEmailRecoveryForm=restoreControls;
  try{
    const result=await api('/api/beta/recovery-email-reset',{...context,...data});
    if(!isCurrent())return;
    emailRecoveryContext=null;setMode('login');dialog.close();status(result.result);
  }catch(error){
    if(isCurrent())throw error;
  }finally{
    if(releaseEmailRecoveryForm===restoreControls)releaseEmailRecoveryForm=null;
  }
});
byId('recovery-password-dialog').addEventListener('close',event=>{
  if(event.target.open)return;
  releaseEmailRecoveryForm?.();
  releaseEmailRecoveryForm=null;
  emailRecoveryContext=null;
  byId('recovery-password-form').reset();
  byId('recovery-password-email').textContent='';
  if(accessMode==='recovery-email-verify')setMode('recovery-email-request');
});
const dailyCourse = [
  ['conta','Como criar uma conta bancária','Abra Cadastros → Contas → Nova conta. Informe nome, tipo, data e saldo inicial. Salve e confira no extrato.'],
  ['receita','Registrar uma entrada','No Extrato, abra Novo lançamento, escolha Receita e informe a conta, o valor e a data.'],
  ['despesa','Registrar uma saída','Escolha Despesa no novo lançamento. Preencha valor e data, salve e confira o saldo.'],
  ['transferencia','Transferir entre contas','Escolha Transferência, indique a origem e o destino e confira as duas contas após salvar.'],
  ['previsao','Planejar um pagamento','Crie o lançamento como Previsto. Quando pagar, confira a data e o valor antes de confirmar.'],
  ['fluxo','Consultar o saldo projetado','Escolha conta e mês no extrato. Ative Incluir previstos do mês e confira o saldo projetado.'],
  ['conciliar','Conferir seu extrato','Compare com o banco, selecione os lançamentos correspondentes e confira a prévia da conciliação.'],
  ['patrimonio','Acompanhar seu patrimônio','Abra Evolução patrimonial, escolha o período e compare os saldos mensais.'],
  ['colunas-fatura','Encontrar uma compra na fatura','Use as lupas de Categoria ou Contato para buscar na fatura inteira.'],
  ['importar','Revisar uma planilha antes de importar','Gere a prévia, corrija os campos marcados e confira a conta ou o cartão antes de confirmar.'],
  ['buscar','Filtrar lançamentos por valor','Abra a busca no Extrato, expanda Mais filtros e informe o valor mínimo ou máximo.'],
  ['aparencia','Mudar o tema e o layout','Abra Menu → Aparência e escolha Layout Leve e Tema Névoa. No Extrato, clique em um cartão de conta para filtrar e clique de novo para ver todas; o mês fica no cabeçalho do Extrato.']
];
const appearanceTipIndex = dailyCourse.length - 1;
const dailyProgress = new Map();
let lastDailyTip = null;
function showDailyTip(owner) {
  if(!owner)return;
  const date = new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Sao_Paulo'}).format(new Date());
  if(lastDailyTip?.owner===owner&&lastDailyTip.date===date)return;
  const key = 'terakron:curso:'+owner;
  let previous = dailyProgress.get(owner);
  try { previous = JSON.parse(localStorage.getItem(key)) ?? previous; } catch {}
  const valid = previous && /^\d{4}-\d{2}-\d{2}$/.test(previous.date)
    && Number.isInteger(previous.index) && previous.index >= 0 && previous.index < dailyCourse.length;
  // Present the new tip for one day to readers who already started the course.
  const appearanceDay = valid ? (previous.appearanceDay === undefined ? date : previous.appearanceDay) : null;
  const spotlight = appearanceDay === date;
  let index = valid ? (previous.index + Number(previous.date < date)) % dailyCourse.length : 0;
  const progress = spotlight ? { date:previous.date, index:previous.index, appearanceDay } : { date, index, appearanceDay };
  dailyProgress.set(owner,progress);
  try { localStorage.setItem(key,JSON.stringify(progress)); } catch {}
  if(spotlight)index=appearanceTipIndex;
  lastDailyTip={owner,date};
  const [topic,title,steps] = dailyCourse[index];
  byId('daily-topic').textContent = title;
  byId('daily-steps').textContent = steps;
  byId('daily-guide').href = '/tutorial#'+topic;
}
function refreshDailyTip(){
  if(!document.hidden)showDailyTip(workspace);
}
document.addEventListener('visibilitychange',refreshDailyTip);
setInterval(refreshDailyTip,60_000);
byId('daily-guide').addEventListener('click',()=>{byId('daily-tip').open=false;});

async function showReleaseNotice(){
  const dialog=byId('release-notice');
  if(!dialog.querySelector('li'))return;
  const owner=workspace;
  if(!owner||dialog.open)return;
  try{
    const result=await api('/api/beta/release-notice',{});
    if(workspace===owner&&result.show&&!dialog.open)dialog.showModal();
  }catch{
    // An optional notice must never interrupt entry to the app.
  }
}

async function awaitLoginApproval(ticket){
  const generation=accessGeneration;
  byId('password').value='';
  status('Autorize o novo acesso no navegador onde sua conta já está aberta.');
  for(let attempt=0;attempt<60;attempt++){
    await new Promise(resolve=>setTimeout(resolve,3000));
    if(generation!==accessGeneration)return;
    const result=await api('/api/beta/login-exchange',{ticket});
    if(generation!==accessGeneration)return;
    if(result.workspace)return enterWorkspace(result);
  }
  throw Error('O pedido de acesso expirou. Entre novamente.');
}
let checkingLoginRequest=false;
async function reviewLoginRequest(){
  if(!workspace||document.hidden||checkingLoginRequest)return;
  checkingLoginRequest=true;
  const owner=workspace;
  try{
    const result=await api('/api/beta/login-review',{});
    if(workspace!==owner||!result.request)return;
    const dialog=byId('login-approval-dialog');
    if(dialog.open)return;
    const decision=new Promise(resolve=>dialog.addEventListener('close',()=>resolve(dialog.returnValue),{once:true}));
    dialog.returnValue='deny';dialog.showModal();
    const answer=await decision;
    if(workspace===owner)await api('/api/beta/login-decision',{request:result.request,decision:answer==='allow'?'allow':'deny'});
  }catch(error){if(workspace===owner&&error.status!==401)console.debug('Consulta de acesso indisponível.');}
  finally{checkingLoginRequest=false;}
}
setInterval(reviewLoginRequest,15000);
document.addEventListener('visibilitychange',reviewLoginRequest);

async function retryWorkspaceRead(read, generation) {
  const delays = [0, 350, 1000, 2200, 4000];
  for (const delay of delays) {
    if (delay) await new Promise(resolve => setTimeout(resolve, delay));
    if (generation !== accessGeneration) return;
    try {
      return await read();
    } catch (error) {
      const temporary = error.network || [502, 503, 504].includes(error.status);
      if (!temporary || delay === delays.at(-1)) throw error;
      status('Reconectando ao TeraKron…');
    }
  }
}

// Importação carregada sob demanda (r77): import-ui.js só vem ao abrir a importação,
// ao passar o mouse no botão ou alguns segundos depois da entrada, em segundo plano.
window.terakronWorkspace=()=>workspace;
let importUiLoading=null;
function loadImportUi(){
  if(window.TeraKronImportRules)return Promise.resolve();
  return importUiLoading??=new Promise((resolve,reject)=>{
    const script=document.createElement('script');script.src='/import-ui.js';script.defer=true;
    script.onload=()=>resolve();
    script.onerror=()=>{importUiLoading=null;script.remove();reject(new Error('Não foi possível abrir a importação. Confira a conexão e tente novamente.'));};
    document.head.append(script);
  });
}
document.addEventListener('click',event=>{
  const button=event.target.closest?.('#import-statement');
  if(!button||window.TeraKronImportRules)return;
  event.preventDefault();event.stopImmediatePropagation();
  loadImportUi().then(()=>button.click(),error=>status(error.message));
},true);
for(const kind of ['pointerenter','focusin'])document.addEventListener(kind,event=>{if(event.target.closest?.('#import-statement'))void loadImportUi().catch(()=>{});},true);
window.addEventListener('terakron:workspace',()=>{setTimeout(()=>{(window.requestIdleCallback||setTimeout)(()=>void loadImportUi().catch(()=>{}));},4000);},{once:true});

async function enterWorkspace(result,{resume=false}={}){
  if(result.approval_ticket)return awaitLoginApproval(result.approval_ticket);
  renderHeaderProfile();
  workspace = result.workspace;
  showDailyTip(workspace);
  const owner=workspace;
  const saved=resume?readFinanceLocation(owner):null;
  const destination=location.hash==='#importacao'?'import':menuLinks.get(location.hash);
  const requestedView=financeViews.has(destination)?destination
    : (!destination||destination==='import')&&saved?saved.view:'ledger';
  const view=requestedView==='investments'&&byId('invest-open').hidden?'ledger':requestedView;
  const dashboardFilters=view==='dashboard'&&saved?.view===view?saved.values:null;
  window.dispatchEvent(new CustomEvent('terakron:workspace', {detail:{workspace,dashboardFilters}}));
  byId('password').value = '';
  byId('logout').hidden = false;byId('app-help-open').hidden=false;
  byId('month').value = currentFinanceDay().slice(0, 7);
  byId('budget-month').value = byId('month').value;
  byId('card-invoice-month').value = byId('month').value;
  if(saved?.view===view)restoreFinanceValues(saved.values,['month','budget-month','budget-kind',
    'card-invoice-month','card-statement-state','card-statement-order','card-statement-flow']);
  if(saved?.view===view&&view==='ledger')restoreFinanceQueries(saved.values?.columnQueries,statementColumnQueries,statementColumnFields);
  if(saved?.view===view&&view==='budget'){
    const {openCategories,openEntries}=saved.values??{};
    if(Array.isArray(openCategories))for(const id of openCategories){
      if(typeof id==='string'&&/^[1-9][0-9]*:(income|expense)$/.test(id))expandedBudgetCategories.add(id);
      else if(Number.isSafeInteger(id)&&id>0)expandedBudgetCategories.add(id);
    }
    expandedBudgetEntryMonth=byId('budget-month').value;
    if(Array.isArray(openEntries))for(const key of openEntries){
      if(typeof key==='string'&&/^(?:[1-9][0-9]{0,18}(?:-direct)?|expense|income)$/.test(key))expandedBudgetEntries.add(key);
    }
  }
  if(saved?.view===view&&view==='cards'){
    restoreFinanceQueries(saved.values?.columnQueries,invoiceColumnQueries,invoiceColumnFields);
    restoreFinanceQueries(saved.values?.purchaseQueries,purchaseHistoryQueries,purchaseHistoryFields);
    restoreFinanceQueries(saved.values?.paymentQueries,paymentHistoryQueries,paymentHistoryFields);
    const search=byId('card-statement-search');
    if(typeof saved.values?.search==='string')search.value=saved.values.search.slice(0,search.maxLength);
  }
  const consultation=saved?.view==='cards'?saved.values?.consultation:null;
  if(view==='cards'&&cardConsultationButtons.some(button=>button.getAttribute('aria-controls')===consultation)){
    showCardConsultation(consultation);
  }
  showFinanceView(view);
  show('workspace');
  const generation=accessGeneration;
  // Extrato: os lançamentos vão para o servidor antes das listas auxiliares (categorias, contatos,
  // formas), para a lista aparecer primeiro. Com filtro salvo de conta/categoria, espera as listas.
  let earlyStatement=null;
  if(view==='ledger'){
    const kept=saved?.view===view?saved.values:null;
    if(!kept?.['filter-account']&&!kept?.['filter-category']){
      if(kept)restoreFinanceValues(kept,['statement-order','cashflow-mode']);
      earlyStatement=refresh().then(()=>true,()=>false);
    }
  }
  try{
    await retryWorkspaceRead(()=>loadLists(true),generation);
  }catch(error){
    if(generation!==accessGeneration||workspace!==owner)return;
    if(error.status===401)throw error;
    status('Não foi possível carregar os dados agora. Atualize a página para tentar novamente.');
    return;
  }
  if(generation!==accessGeneration||workspace!==owner)return;
  status();
  if(view==='ledger'){
    if(saved?.view===view)restoreFinanceValues(saved.values,['filter-account','statement-order','filter-category','cashflow-mode']);
    syncStatementInstitution();
    if(!(earlyStatement&&await earlyStatement))await refresh();
  }else if(view==='cards'){
    await loadCards(saved?.view===view?saved.values?.['card-select']:undefined);
  }else if(view==='budget'){
    await loadBudget();
  }else if(view==='dashboard'){
    window.dispatchEvent(new Event('terakron:dashboard'));
  }else {
    await openMenuDestination('investments');
  }
  if(workspace!==owner||generation!==accessGeneration)return;
  if(destination){
    if(location.hash!=='#importacao')history.replaceState(history.state,'',location.pathname+location.search);
    try{
      if(destination==='import'&&view==='cards'&&byId('card-select').value)byId('import-card-purchases').click();
      else if(!financeViews.has(destination))await openMenuDestination(destination);
    }catch(error){if(workspace===owner)status(error.message);}
  }
  try{await loadProfile();}catch{if(workspace===owner)status('Não foi possível consultar seu cadastro agora. Você pode continuar usando a conta.');}
  if(workspace===owner)showReleaseNotice();
}

let profileLoadGeneration=0, profileDialogGeneration=0;
function renderHeaderProfile(profile){
  const field=byId('header-profile-name');
  const name=profile?.name?.trim()||profile?.username||'';
  field.textContent=name;field.title=name;field.hidden=!name;
  const firstName = name.split(/\s+/)[0];
  const avatar = byId('leve-avatar');
  avatar.textContent = Array.from(firstName)[0]?.toLocaleUpperCase('pt-BR') || '?';
  avatar.title = name || 'Meu cadastro';
  const hour = Number(new Intl.DateTimeFormat('en-GB', {
    timeZone:'America/Sao_Paulo', hour:'numeric', hourCycle:'h23'
  }).format(new Date()));
  const greeting = hour < 12 ? 'Bom dia' : hour < 18 ? 'Boa tarde' : 'Boa noite';
  byId('leve-greeting').textContent = firstName ? greeting + ', ' + firstName : 'Olá!';
}
async function loadProfile(){
  const owner=workspace;if(!owner)return null;
  const request=++profileLoadGeneration,session=accessGeneration;
  let profile;
  try{profile=await api('/api/beta/profile',{});}
  catch(error){if(workspace!==owner||request!==profileLoadGeneration||session!==accessGeneration)return null;throw error;}
  if(workspace!==owner||request!==profileLoadGeneration||session!==accessGeneration)return null;
  renderHeaderProfile(profile);
  byId('email-completion-banner').hidden=!profile.needs_email;
  byId('profile-code-form').hidden=!profile.needs_email||!profile.code_expires_at;
  window.dispatchEvent(new Event('resize'));return profile;
}
async function openProfile(){
  if(byId('profile-dialog').open)return;
  const profile=await loadProfile();if(!profile)return;
  byId('closure-details').hidden=!profile.closure_available;
  byId('closure-details').open=false;
  const f=byId('profile-email-form');f.reset();f.elements.email.value=profile.email;
  byId('profile-email-details').open=profile.needs_email;
  byId('profile-code-form').reset();byId('profile-password-form').reset();byId('profile-password-details').open=false;byId('profile-details').open=false;
  const details=byId('profile-details-form');details.elements.name.value=profile.name||'';details.elements.address.value=profile.address||'';details.elements.expected_revision.value=profile.profile_revision;byId('profile-details-result').textContent='';byId('profile-dialog').querySelectorAll('.form-error').forEach(e=>e.hidden=true);
  byId('profile-email-status').textContent=profile.email_verified?'E-mail confirmado: '+profile.email:profile.email?'E-mail ainda não confirmado. Digite o código recebido ou solicite outro.':'Informe seu e-mail para completar o cadastro.';
  if(!profile.mail_available)byId('profile-email-status').textContent+=' O envio está temporariamente indisponível; seu acesso está preservado.';
  ++profileDialogGeneration;
  byId('profile-dialog').showModal();
  loadSecondFactorStatus();
}
function startTemporaryOwnerEntry() {
  if (!location.hash.startsWith('#acesso-temporario=')) return false;
  history.replaceState(null,'',location.pathname+location.search);
  status('O acesso por link temporário foi retirado. Entre com seu e-mail ou apelido e senha.');
  return false;
}
byId('complete-email').addEventListener('click',()=>openProfile().catch(e=>status(e.message)));
bindSubmit(byId('closure-request'),async(data,restoreControls)=>{
  const result=await profileDialogRequest('/api/beta/closure-code',{},restoreControls);
  if(!result)return;
  byId('closure-form').reset();
  byId('closure-dialog').showModal();
  byId('closure-form').elements.code.focus();
});
bindSubmit(byId('closure-form'),async data=>{
  const result=await api('/api/beta/closure-confirm',{code:data.code,accepted:byId('closure-form').elements.accepted.checked});
  accessGeneration++;
  resetSession();
  status(result.result);
});
bindSubmit(byId('profile-email-form'),async (data,restoreControls)=>{
  const opening=profileDialogGeneration;
  const result=await profileDialogRequest('/api/beta/email-code',data,restoreControls);
  if(!result)return;
  byId('profile-email-form').elements.password.value='';
  byId('profile-code-form').reset();
  byId('profile-email-status').textContent=result.result;
  const profile=await loadProfile();
  if(profile&&!result.already_verified&&byId('profile-dialog').open&&opening===profileDialogGeneration)
    byId('profile-code-form').elements.code.focus();
});
bindSubmit(byId('profile-code-form'),async (data,restoreControls)=>{
  const profile=await profileDialogRequest('/api/beta/email-confirm',data,restoreControls);
  if(!profile)return;
  byId('profile-code-form').reset();
  byId('profile-email-status').textContent='E-mail confirmado: '+profile.email+(profile.notification_sent===false?'. Não foi possível enviar o aviso de alteração.':'');
  await loadProfile();
});
bindSubmit(byId('profile-password-form'),async data=>{
  if(!passwordStrength(data.new_password).valid)throw new Error(passwordRule);
  if(data.new_password!==data.confirmation)throw new Error('A nova senha e a confirmação devem ser iguais.');
  const owner=workspace,session=accessGeneration;
  const result=await api('/api/beta/password-change',data);
  if(workspace!==owner||session!==accessGeneration)return;
  accessGeneration++;resetSession();status(result.result);
});
async function profileDialogRequest(path,data,restoreControls){
  const owner=workspace,session=accessGeneration,opening=profileDialogGeneration;
  const dialog=byId('profile-dialog');
  const current=()=>dialog.open&&workspace===owner&&session===accessGeneration&&opening===profileDialogGeneration;
  dialog.addEventListener('close',restoreControls,{once:true});
  try{
    const result=await api(path,data);
    return current()?result:null;
  }catch(error){
    if(current())throw error;
    return null;
  }finally{
    dialog.removeEventListener('close',restoreControls);
  }
}
bindSubmit(byId('profile-details-form'),async (data,restoreControls)=>{
  const profile=await profileDialogRequest('/api/beta/profile-save',{...data,expected_revision:Number(data.expected_revision)},restoreControls);
  if(!profile)return;
  ++profileLoadGeneration;renderHeaderProfile(profile);
  const f=byId('profile-details-form');f.elements.expected_revision.value=profile.profile_revision;f.elements.name.value=profile.name;f.elements.address.value=profile.address;byId('profile-details-result').textContent=profile.result;
});
byId('profile-dialog').addEventListener('close',()=>{byId('profile-email-form').elements.password.value='';byId('profile-code-form').reset();byId('profile-password-form').reset();});

byId('logout').addEventListener('click', async () => {
  accessGeneration++;
  byId('logout').disabled = true;
  try {
    await api('/api/beta/logout', {});
    resetSession();
    status('Sessão encerrada.');
  } catch (error) {
    status(error.message);
  } finally {
    byId('logout').disabled = false;
  }
});
window.addEventListener('terakron:refresh',async()=>{
  const owner=workspace,generation=accessGeneration;
  if(!owner)return;
  const current=()=>workspace===owner&&accessGeneration===generation;
  try{
    await loadLists(true);
    if(!current())return;
    await refresh();
    if(current()&&!byId('cards-view').hidden)await loadCards();
    if(current()&&!byId('budget-view').hidden)await loadBudget();
  }catch(error){
    if(!current())return;
    if(error.status===401)resetSession();
    status(error.message);
  }
});
for (const id of ['month', 'filter-account', 'filter-category', 'statement-order', 'cashflow-mode']) {
  byId(id).addEventListener('change', refresh);
}
function syncStatementInstitution(){
  const select=byId('filter-account');
  renderInstitutionSelect(select,select.value?statementAccounts.get(select.selectedOptions[0]?.textContent):null);
  syncLeveAccountSelection();
}
byId('filter-account').addEventListener('change',syncStatementInstitution);
byId('leve-manage-accounts').addEventListener('click', openAccountCatalog);
function setExtraFilters(open) {
  byId('extra-filters').hidden = !open;
  byId('toggle-filters').setAttribute('aria-expanded', String(open));
}
byId('toggle-filters').addEventListener('click', () => setExtraFilters(byId('extra-filters').hidden));
for (const button of document.querySelectorAll('[data-month][data-offset]')) {
  button.addEventListener('click', () => {
    const input = byId(button.dataset.month);
    const [year, month] = (input.value || currentFinanceDay()).split('-').map(Number);
    const shifted = year * 12 + month - 1 + Number(button.dataset.offset);
    const nextYear = Math.floor(shifted / 12);
    if (nextYear < 1900 || nextYear > 9998) return;
    input.value = `${nextYear}-${String(shifted % 12 + 1).padStart(2, '0')}`;
    if (input.id === 'purchase-invoice-month') input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change'));
  });
}
byId('new-account').addEventListener('click', () => openAccount());
let accountDialogGeneration=0;
byId('account-form').elements.account_type.addEventListener('change',event=>{
  const select=event.target;
  for(const option of select.querySelectorAll('option[data-unavailable]:not(:checked)'))option.remove();
});
function openAccount(account = null) {
  const form = byId('account-form');
  ledgerEditorSubmissions.get(form)?.();
  const fields = form.elements;
  const generation=++accountDialogGeneration;
  clearBalanceConfirmation(form);
  form.reset();
  form.querySelector('.form-error').hidden = true;
  byId('account-title').textContent = account ? 'Editar conta' : 'Nova conta';
  fields.account_id.disabled = !account;
  fields.expected_account.disabled = !account;
  fields.account_id.value = account?.id ?? '';
  fields.expected_account.value = account?.account_stamp ?? '';
  fields.name.value = account?.name ?? '';
  fields.account_type.querySelector('option[data-unavailable]')?.remove();
  fields.account_type.value = account?.account_type ?? 'unclassified';
  fields.amount.value = ((account?.initial_cents ?? 0) / 100).toFixed(2).replace('.', ',');
  fields.initial_day.value = account?.initial_day ?? (account ? '' : currentFinanceDay());
  const institution=fields.institution_code;
  const code=account?.institution_code || '';
  institution.replaceChildren(new Option('Identificar pelo nome',''));
  if(code)institution.add(new Option(account.institution_name || code,code));
  institution.value=code;
  institution.disabled=true;
  renderAccountBank();
  const dialog=byId('account-dialog');
  const archiveLink=byId('account-archive-from-edit');
  if(archiveLink){
    archiveLink.hidden=!account||account.active===false;
    archiveLink.onclick=()=>{dialog.close();openAccountArchive(account);};
  }
  dialog.showModal();
  loadInstitutionDirectory().then(directory=>{
    if(generation!==accountDialogGeneration||!dialog.open)return;
    institution.replaceChildren(new Option('Identificar pelo nome',''),
      ...directory.map(({id,name})=>new Option(name,id)));
    if(code&&![...institution.options].some(option=>option.value===code))institution.add(new Option(account.institution_name || code,code));
    institution.value=code;
    institution.disabled=false;
    renderAccountBank();
  }).catch(()=>{});
}
byId('new-entry').addEventListener('click', () => openEntry());
let entryTransferDraft = null;
byId('entry-form').elements.kind.addEventListener('change',event=>{
  const kind=event.target, form=kind.form, previous=kind.dataset.classifiedKind;
  const next=kind.value;
  if(previous&&previous!==next){
    const {category_id,contact_id,payment_method_id}=form.elements;
    const category=classifications?.categories.find(item=>String(item.id)===category_id.value);
    const method=classifications?.methods.find(item=>String(item.id)===payment_method_id.value);
    const nextLabel=kind.selectedOptions[0].textContent;
    // r72: trocar a natureza nunca é bloqueado. O que não serve para a nova natureza é limpo e avisado.
    const cleared=[];
    const clearField=field=>{
      field.value='';field.dispatchEvent(new Event('change',{bubbles:true}));
      const editor=field.closest('label')?.querySelector('input:not([type="hidden"])');
      if(editor&&editor!==field){editor.value='';editor.dispatchEvent(new Event('input',{bubbles:true}));}
      return editor&&editor!==field?editor:field;
    };
    let focusField=null;
    if(category&&!categorySupports(category,next)){focusField=clearField(category_id);cleared.push(`a categoria “${category.label}”`);}
    if(next==='transfer'&&contact_id.value){const name=contact_id.selectedOptions[0]?.textContent||'';const f=clearField(contact_id);focusField=focusField||f;cleared.push(`o contato “${name}”`);}
    if(method&&!method.kinds.includes(next)){const f=clearField(payment_method_id);focusField=focusField||f;cleared.push(`o meio de pagamento “${method.name}”`);}
    if(cleared.length)showDraftConflict(form,`Natureza alterada para ${nextLabel}. Removi ${cleared.join(', ')}, que não se aplica a ${nextLabel}. Escolha outro, se quiser.`,focusField);
    if (editableStandaloneEntry() && !editingEntry.is_transfer) {
      const {account_id, destination_id} = form.elements;
      if (next === 'transfer') {
        const account = account_id.value;
        const draft = entryTransferDraft ?? (editingEntry.cents > 0
          ? {source:'', destination:account} : {source:account, destination:''});
        entryTransferDraft = {...draft, account};
        account_id.value = draft.source;
        if (draft.destination) selectEntryAccount(destination_id, draft.destination);
        else destination_id.value = '';
      } else if (previous === 'transfer' && entryTransferDraft) {
        entryTransferDraft.source = account_id.value;
        entryTransferDraft.destination = destination_id.value;
        account_id.value = entryTransferDraft.account;
      }
    }
  }
  renderClassifications();
});
byId('entry-form').elements.status.addEventListener('change', event => {
  renderRecurrence();
  if (editableStandaloneEntry() || (editingEntry?.occurrence && !editingEntry.realized)) {
    const {day, status, realize} = event.target.form.elements;
    if (editingEntry?.occurrence) realize.checked = status.value === 'movements';
    day.value = day.value || editingEntry.expected_day || editingEntry.day || '';
    renderOccurrenceAction();
  }
});
byId('entry-form').elements.repeat.addEventListener('change', renderRecurrence);
byId('entry-form').elements.kind.addEventListener('change', renderRecurrence);
for (const name of ['day','frequency','interval','count']) {
  byId('entry-form').elements[name].addEventListener('input',renderRecurrenceDates);
}
byId('entry-form').elements.realize.addEventListener('change', event => {
  const form = event.target.form;
  const realized = event.target.checked;
  form.elements.status.value = realized ? 'movements' : 'planned';
  renderOccurrenceAction();
  form.elements.day.value = form.elements.day.value || editingEntry.expected_day || editingEntry.day || '';
});

function isLedgerPlan(item) {
  return ['A definir','Previsto','Confirmado · previsto'].includes(item?.state);
}

function editableStandalonePlan() {
  return isLedgerPlan(editingEntry) && !editingEntry?.occurrence;
}

function editableStandaloneEntry() {
  return Boolean(editingEntry?.entry_id && !editingEntry.occurrence &&
    (isLedgerPlan(editingEntry) || editingEntry.state === 'Confirmado'));
}

function renderOccurrenceAction() {
  const form = byId('entry-form');
  const {realize, day, status} = form.elements;
  realize.disabled = !editingEntry?.occurrence || editingEntry.realized;
  byId('realize-field').hidden = realize.disabled;
  const confirming = (!realize.disabled && realize.checked) ||
    (editableStandalonePlan() && status.value === 'movements');
  const realized = confirming || (editingEntry && !isLedgerPlan(editingEntry) &&
    (!editableStandaloneEntry() || status.value === 'movements'));
  day.required = realized || editingEntry?.state !== 'A definir' || status.value === 'movements';
  day.max = realized ? currentFinanceDay() : '';
  byId('entry-day-label').textContent = realized ? 'Data efetiva' : editingEntry ? 'Data prevista' : 'Data';
  form.querySelector('button.primary').textContent = confirming ? 'Confirmar realização' : 'Salvar lançamento';
}

function renderRecurrence() {
  const fields = byId('entry-form').elements;
  const allowed = !editingEntry;
  byId('repeat-field').hidden = !allowed;
  fields.repeat.disabled = !allowed;
  if (!allowed) fields.repeat.checked = false;
  const enabled = allowed && fields.repeat.checked;
  byId('repeat-options').hidden = !enabled;
  for (const name of ['frequency', 'interval', 'count']) fields[name].disabled = !enabled;
  // 1.0088 r37: destino da série e valor variável (somente receitas e despesas).
  const seriesOptions = enabled && fields.kind?.value !== 'transfer';
  const seriesBox = byId('repeat-series-options');
  if (seriesBox) seriesBox.hidden = !seriesOptions;
  for (const name of ['series_budget_only', 'series_variable']) { if (!fields[name]) continue; fields[name].disabled = !seriesOptions; if (!seriesOptions) fields[name].checked = false; }
  renderRecurrenceDates();
}

function renderRecurrenceDates() {
  const fields = byId('entry-form').elements;
  const output = byId('repeat-preview');
  output.textContent = '';
  if (fields.frequency.disabled || !fields.day.value || !fields.interval.validity.valid || !fields.count.validity.valid) return;
  const [year,month,day] = fields.day.value.split('-').map(Number);
  if (year < 1900 || year > 9999) return;
  const interval = Number(fields.interval.value);
  if(!Number.isInteger(interval)||interval<1||interval>120)return;
  const frequency = fields.frequency.value;
  const count=Number(fields.count.value);
  function occurrence(index){
    const offset = index*interval;
    if (frequency==='day'||frequency==='week') {
      return new Date(Date.UTC(year,month-1,day+offset*(frequency==='week'?7:1)));
    }
    const target = month-1+offset*(frequency==='year'?12:1);
    const last = new Date(Date.UTC(year,target+1,0)).getUTCDate();
    return new Date(Date.UTC(year,target,Math.min(day,last)));
  }
  const finalYear=occurrence((count||2)-1).getUTCFullYear();
  if(!Number.isInteger(finalYear)||finalYear>9999){
    output.textContent='A recorrência ultrapassa as datas suportadas.';
    return;
  }
  const format = new Intl.DateTimeFormat('pt-BR',{timeZone:'UTC'});
  const dates = [];
  for(let index=0;index<Math.min(5,count||5);index++){
    const date=occurrence(index);
    if(date.getUTCFullYear()>9999)break;
    dates.push(format.format(date));
  }
  if (dates.length) output.textContent = 'Datas da série: ' + dates.join(' · ');
}

function renderClassifications(entry = null) {
  const fields = byId('entry-form').elements;
  const kind = fields.kind.value;
  fields.kind.dataset.classifiedKind=kind;
  const transfer = kind === 'transfer';
  byId('destination-field').hidden = !transfer;
  fields.destination_id.disabled = !transfer;
  fields.destination_id.required = transfer;
  byId('entry-category-field').hidden = transfer;
  byId('entry-contact-field').hidden = transfer;
  fields.category_id.disabled = transfer;
  fields.contact_id.disabled = transfer;
  const historical = editingEntry ?? {};
  const {categories, contacts, methods} = classifications ?? {categories: [], contacts: [], methods: []};
  const options = [
    ['category_id', 'Sem categoria', categories.filter(row => categorySupports(row,kind) &&
      (!row.unavailable || row.id === historical.category_id)), 'label'],
    ['contact_id', 'Sem contato', contacts.filter(row => !row.archived || row.id === historical.contact_id), 'name'],
    ['payment_method_id', 'Não informado', methods.filter(row => (!row.archived && row.kinds.includes(kind)) ||
      (row.id === historical.payment_method_id && kind === (historical.cents < 0 ? 'expense' : 'income'))), 'name'],
  ];
  for (const [name, placeholder, rows, label] of options) {
    const select = fields[name];
    const selected = entry ? String(entry[name] ?? '') : select.value;
    select.replaceChildren(new Option(placeholder, ''));
    for (const row of rows) select.add(new Option(row[label], row.id));
    select.value = rows.some(row => String(row.id) === selected) ? selected : '';
  }
}

let entryCatalogRefreshTimer;
window.addEventListener('storage',event=>{
  const dialog=byId('entry-dialog'),form=byId('entry-form');
  const owner=workspace,session=accessGeneration,generation=entryFormGeneration;
  const current=()=>workspace===owner&&accessGeneration===session&&generation===entryFormGeneration&&
    dialog.open&&!entryImportReview&&!ledgerEditorSubmissions.has(form);
  if(!owner||event.key!==catalogTabKey+owner||!event.newValue||!current())return;
  clearTimeout(entryCatalogRefreshTimer);
  entryCatalogRefreshTimer=setTimeout(async()=>{
    if(!current())return;
    try{
      await loadLists(true);
      if(!current())return;
      const {kind,category_id,contact_id,payment_method_id}=form.elements;
      const active=[
        [category_id,classifications.categories,item=>categorySupports(item,kind.value)&&!item.unavailable],
        [contact_id,classifications.contacts,item=>!item.archived],
        [payment_method_id,classifications.methods,item=>!item.archived&&item.kinds.includes(kind.value)],
      ];
      // A atualização de opções não troca um vínculo que ficou incompatível.
      if(active.every(([field,items,eligible])=>!field.value||
          String(editingEntry?.[field.name]??'')===field.value||
          items.some(item=>String(item.id)===field.value&&eligible(item))))renderClassifications();
    }catch(error){if(current())status(error.message);}
  },150);
});

byId('purchase-to-bank').onclick=()=>{
 const f=byId('purchase-form').elements;

 byId('purchase-dialog').close();openEntry(null);const t=byId('entry-form').elements;
 t.description.value=f.description.value;t.day.value=f.purchased.value;t.amount.value=f.amount.value;
 t.status.value=f.realize.value==='confirmed'?'movements':'planned';t.kind.value='expense';
 renderClassifications();t.category_id.value=f.category_id.value;t.contact_id.value=f.contact_id.value;
};
let entryImportReview=null;
const receiptFile=byId('entry-receipt-file');
const receiptDelete=byId('entry-receipt-delete');
const maxReceiptBytes=2*1024*1024;
let entryReceiptDraft=null;
let removeReceipt=null;

function entryReceiptMessage(text='') {
  const message=byId('entry-receipt-message');
  message.textContent=text;
  message.hidden=!text;
}

function renderEntryReceipts(draft) {
  const list=byId('entry-receipt-list');
  list.replaceChildren();
  const records=[...draft.existing.filter(receipt=>!draft.removed.has(receipt.id)),...draft.files];
  for(const receipt of records){
    const row=document.createElement('li');
    const name=document.createElement('span');
    name.textContent=receipt.id?receipt.name:receipt.name+' · a anexar';
    row.append(name);
    if(receipt.id){
      const link=document.createElement('a');
      link.href=`/api/workspaces/${draft.owner}/attachments/${receipt.id}`;
      link.download='';
      link.textContent='Consultar';
      link.setAttribute('aria-label','Consultar '+receipt.name);
      row.append(link);
    }
    const remove=document.createElement('button');
    remove.type='button';
    remove.textContent='Excluir';
    remove.setAttribute('aria-label','Excluir '+receipt.name);
    remove.onclick=()=>{
      removeReceipt={draft,receipt};
      receiptDelete.returnValue='';
      receiptDelete.showModal();
    };
    row.append(remove);list.append(row);
  }
}

function openEntryReceipts(item,review) {
  const root=byId('entry-receipts');
  const eligible=!review&&(!item||(item.entry_id&&!item.occurrence&&!isLedgerPlan(item)));
  entryReceiptDraft?.controller?.abort();
  entryReceiptDraft=null;
  root.hidden=!eligible;
  if(!eligible)return;
  const draft={owner:workspace,id:item?.entry_id,existing:[],files:[],removed:new Set(),ready:!item?.entry_id};
  entryReceiptDraft=draft;
  renderEntryReceipts(draft);
  entryReceiptMessage();
  if(draft.id)void loadEntryReceipts(draft);
}

async function loadEntryReceipts(draft) {
  const controller=draft.controller=new AbortController();
  const current=()=>entryReceiptDraft===draft&&workspace===draft.owner&&byId('entry-dialog').open&&!controller.signal.aborted;
  draft.readError=false;
  try {
    const result=await api(`/api/workspaces/${draft.owner}/entry-attachments/${draft.id}`,undefined,controller.signal);
    if(!current())return;
    draft.existing=result.rows.filter(receipt=>!receipt.deleted);
    draft.ready=true;
    entryReceiptMessage();
    renderEntryReceipts(draft);
  } catch(error) {
    if(!current())return;
    draft.readError=true;
    entryReceiptMessage(error.message);
  } finally {
    if(draft.controller===controller)draft.controller=null;
  }
}

byId('entry-receipt-add').onclick=()=>{
  const draft=entryReceiptDraft;
  if(draft?.ready)receiptFile.click();
  else if(draft){
    entryReceiptMessage('Aguarde a consulta dos comprovantes deste lançamento.');
    if(draft.readError)void loadEntryReceipts(draft);
  }
};
receiptFile.onchange=()=>{
  const draft=entryReceiptDraft,file=receiptFile.files[0];
  receiptFile.value='';
  if(!draft?.ready||!file)return;
  if(!/\.(pdf|jpe?g)$/i.test(file.name)||file.size===0||file.size>maxReceiptBytes){
    entryReceiptMessage('Escolha um PDF ou JPEG com conteúdo e até 2 MB.');
    return;
  }
  const files=draft.id?[...draft.files,file]:[file];
  if(draft.existing.length-draft.removed.size+files.length>5||files.reduce((sum,value)=>sum+value.size,0)>maxReceiptBytes){
    entryReceiptMessage('Salve até cinco comprovantes por lançamento e envie até 2 MB por vez.');
    return;
  }
  draft.files=files;
  entryReceiptMessage();
  renderEntryReceipts(draft);
};
receiptDelete.addEventListener('close',()=>{
  const selected=removeReceipt;
  removeReceipt=null;
  if(receiptDelete.returnValue!=='confirm'||!selected||selected.draft!==entryReceiptDraft)return;
  const {draft,receipt}=selected;
  if(receipt.id)draft.removed.add(receipt.id);
  else draft.files=draft.files.filter(file=>file!==receipt);
  renderEntryReceipts(draft);
  entryReceiptMessage(receipt.id?'A exclusão será aplicada ao salvar o lançamento.':'');
});

function encodeReceipt(file) {
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve({name:file.name,content:String(reader.result).split(',',2)[1]});
    reader.onerror=()=>reject(new Error('Não foi possível ler o comprovante selecionado.'));
    reader.readAsDataURL(file);
  });
}

let entryFormGeneration=0;
function openEntry(item = null, review = null) {
  ++entryFormGeneration;
  ++ledgerActionGeneration;
  const form = byId('entry-form');
  const fields = form.elements;
  ledgerEditorSubmissions.get(form)?.();
  entryImportReview=review;
  byId('entry-import-details').hidden=!review;
  byId('entry-import-details').open=false;
  clearBalanceConfirmation(form);
  form.reset();
  form.querySelector('.form-error').hidden = true;
  for (const select of [fields.account_id, fields.destination_id]) {
    select.querySelector('[data-edit-only]')?.remove();
  }
  editingEntry = item;
  // 08/12/2026: Editar lançamento oferece Excluir lançamento quando a linha do Extrato permite excluir.
  entryDeleteTarget = item && !review ? entryDeleteSource?.querySelector('button[title="Excluir lançamento"]') ?? null : null;
  // r69: Conciliar direto do Editar lançamento, pelo mesmo fluxo da conciliação do Extrato (um clique).
  const conferenceCheck = item && !review ? entryDeleteSource?.querySelector('.bulk-conference-check') ?? null : null;
  let reconcileButton = byId('entry-reconcile');
  if (!reconcileButton && typeof document !== 'undefined') {
    reconcileButton = document.createElement('button');
    reconcileButton.type = 'button'; reconcileButton.id = 'entry-reconcile'; reconcileButton.className = 'entry-reconcile';
    reconcileButton.textContent = '◇ Conciliar';
    reconcileButton.title = 'Concilia este lançamento como está gravado (alterações não salvas são descartadas).';
    const deleteButton = byId('entry-delete');
    if (deleteButton) { reconcileButton.className = deleteButton.className + ' entry-reconcile'; deleteButton.before(reconcileButton); } else fields.status.closest('label').after(reconcileButton);
    reconcileButton.addEventListener('click', () => {
      const check = reconcileButton.conferenceCheck;
      const table = check?.closest('table');
      const bar = table?.closest('.table-wrap')?.previousElementSibling;
      const submit = bar && [...bar.querySelectorAll('button')].find(button => button.dataset.reconciled === 'true');
      if (!submit) return;
      for (const other of table.querySelectorAll('.bulk-conference-check:checked')) other.checked = false;
      check.checked = true;
      check.dispatchEvent(new Event('change', {bubbles: true}));
      form.closest('dialog')?.close();
      submit.disabled = false;
      submit.click();
    });
  }
  if (reconcileButton) { reconcileButton.conferenceCheck = conferenceCheck;
  reconcileButton.hidden = !(conferenceCheck && item.state !== 'Conciliado');
  reconcileButton.style.marginLeft = 'auto'; if (byId('entry-delete')) byId('entry-delete').style.marginLeft = reconcileButton.hidden ? '' : '14px'; }
  entryDeleteSource = null;
  const entryDelete = byId('entry-delete');
  if (entryDelete) entryDelete.hidden = !entryDeleteTarget;
  byId('entry-title').textContent = review ? 'Revisar lançamento importado em conta corrente' : item ? 'Editar lançamento' : 'Novo lançamento';
  const occurrenceIndex=item?.recurrence_index??(item?.occurrence?.count!=null?{number:item.occurrence.number,total:item.occurrence.count}:null);
  byId('entry-occurrence-index').hidden=!occurrenceIndex;
  byId('entry-occurrence-index').textContent=occurrenceIndex?'Ocorrência '+occurrenceIndex.number+'/'+occurrenceIndex.total:'';
  entryTransferDraft = null;
  fields.status.disabled = Boolean(item) && !(editableStandaloneEntry() || (item.occurrence && !item.realized));
  const transfer = Boolean(item?.is_transfer);
  fields.kind.disabled = transfer;
  fields.kind.querySelector('[value=transfer]').disabled = Boolean(item) && !transfer && !editableStandaloneEntry();
  fields.day.value = defaultEntryDate('ledger');
  if (!item && byId('filter-account').value) {
    fields.account_id.value = byId('filter-account').value;
  }
  if (item) {
    selectEntryAccount(fields.account_id, transfer ? item.source_id : item.account_id);
    if (transfer) selectEntryAccount(fields.destination_id, item.destination_id);
    fields.status.value = isLedgerPlan(item) ? 'planned' : 'movements';
    fields.kind.value = transfer ? 'transfer' : item.cents < 0 ? 'expense' : 'income';
    fields.description.value = item.description;
    fields.amount.value = (Math.abs(item.cents) / 100).toFixed(2).replace('.', ',');
    fields.day.value = item.day ?? '';
  }
  renderClassifications(item ?? {});
  renderRecurrence();
  renderOccurrenceAction();
  openEntryReceipts(item,review);
  if(review){
    review.fill(form);
    form.querySelector('.primary').textContent='Aplicar e conferir';
  }
  byId('entry-dialog').showModal();
}
window.addEventListener('terakron:review-entry-import',event=>{
  if(!byId('entry-dialog').open)openEntry(null,event.detail);
});
byId('entry-import-reset').addEventListener('click',()=>entryImportReview?.reset());
byId('entry-dialog').addEventListener('close',()=>{
  if(byId('entry-dialog').open)return;
  const review=entryImportReview;
  entryImportReview=null;
  entryReceiptDraft?.controller?.abort();
  entryReceiptDraft=null;
  removeReceipt=null;
  receiptDelete.close();
  review?.closed();
});

function selectEntryAccount(select, id, name) {
  select.value = String(id);
  if (!select.value) {
    const option = new Option(name ?? accountNames.get(id) ?? 'Conta ' + id, id, false, true);
    option.dataset.editOnly = '';
    select.add(option);
  }
}

async function readStatementOccurrence(item,button){
  const owner=workspace,session=accessGeneration,generation=++ledgerActionGeneration;
  const current=()=>workspace===owner&&accessGeneration===session&&generation===ledgerActionGeneration&&
    button.isConnected&&!byId('entry-dialog').open;
  const {kind, id, number} = item.occurrence;
  button.disabled = true;
  try {
    const detail=await api(`/api/workspaces/${owner}/occurrence/${kind}/${id}/${number}`);
    return current()?detail:null;
  } catch (error) {
    if(current()){
      if(error.status===401)resetSession();
      status(error.message);
    }
    return null;
  } finally {
    button.disabled = false;
  }
}

function missingEntryClassification(item){
  return [['categories',item.category_id],['contacts',item.contact_id],['methods',item.payment_method_id]]
    .some(([catalog,id])=>id!=null&&!classifications?.[catalog].some(record=>record.id===id));
}

async function refreshEntryClassification(item,button){
  const owner=workspace,session=accessGeneration,generation=++ledgerActionGeneration;
  const current=()=>workspace===owner&&accessGeneration===session&&generation===ledgerActionGeneration&&
    button.isConnected&&!byId('entry-dialog').open;
  try{
    await loadLists(true);
    if(!current())return false;
    if(missingEntryClassification(item))throw new Error('Um cadastro deste lançamento mudou. Atualize a consulta e tente novamente.');
    return true;
  }catch(error){
    if(current())status(error.message);
    return false;
  }
}

let entryDeleteSource = null, entryDeleteTarget = null;
addUiIcon(byId('entry-delete'),'delete');
byId('entry-delete').addEventListener('click',()=>{
  const target=entryDeleteTarget;
  if(!target?.isConnected)return;
  byId('entry-dialog').close();
  target.click();
});
async function openStatementEntry(item, button) {
  const detail=item.occurrence?await readStatementOccurrence(item,button):item;
  if(!detail)return;
  if(missingEntryClassification(detail)&&!await refreshEntryClassification(detail,button))return;
  entryDeleteSource=button.closest('tr');
  if(!item.occurrence){openEntry(item);return;}
  openEntry({...detail, account: item.account, source_id: detail.account_id, day: detail.realized_day ?? detail.expected_day,
    cents: detail.kind === 'expense' ? -detail.cents : detail.cents,
    state: !detail.realized && detail.state === 2 ? 'Confirmado · previsto' : detail.label,
    is_transfer: detail.kind === 'transfer'});
}

async function copyStatementEntry(item, button) {
  const source=item.occurrence?await readStatementOccurrence(item,button):item;
  if(!source)return;
  if(missingEntryClassification(source)&&!await refreshEntryClassification(source,button))return;
  openEntry();
  const fields = byId('entry-form').elements;
  const transfer = item.is_transfer;
  fields.account_id.value = String(transfer ? (source.source_id ?? source.account_id) : source.account_id);
  fields.kind.value = transfer ? 'transfer' : source.kind ?? (source.cents < 0 ? 'expense' : 'income');
  fields.description.value = source.description;
  fields.amount.value = (Math.abs(source.cents) / 100).toFixed(2).replace('.', ',');
  renderClassifications(source);
  if (transfer) fields.destination_id.value = String(source.destination_id ?? '');
  renderRecurrence();
  renderOccurrenceAction();
}
for (const dialog of document.querySelectorAll('dialog')) {
  for (const close of dialog.querySelectorAll('.cancel, .close-dialog')) {
    close.addEventListener('click', () => dialog.close());
  }
  dialog.addEventListener('cancel', event => {
    if (dialog.querySelector('button.primary')?.disabled) event.preventDefault();
  });
}
for (const dialog of document.querySelectorAll('#account-dialog, #entry-dialog')) {
  const form = dialog.querySelector('form');
  const day = form.querySelector('input[type=date]');
  day.value = currentFinanceDay();
  form.addEventListener('input', () => {
    if (!balanceConfirmations.has(form)) return;
    clearBalanceConfirmation(form);
    form.querySelector('.form-error').hidden = true;
  });
  bindSubmit(form, async (data,restoreControls) => {
    if(form.id==='entry-form'&&entryImportReview){
      restoreControls();
      await entryImportReview.apply(data);
      return;
    }
    const dateOwner=workspace,session=accessGeneration,isEntry=form.id==='entry-form';
    const generation=isEntry?entryFormGeneration:accountDialogGeneration;
    const previousSearch=isEntry&&searchDialog.open?searchGeneration:null;
    const sameSession=()=>workspace===dateOwner&&accessGeneration===session;
    const current=()=>sameSession()&&dialog.open&&
      generation===(isEntry?entryFormGeneration:accountDialogGeneration);
    async function refreshAfterSave(){
      await loadLists();
      if(!sameSession())return;
      await refresh({preserveSelection:true});
      if(isEntry&&sameSession()&&!byId('budget-view').hidden)await loadBudget();
      if(previousSearch!==null&&sameSession())await refreshMovementSearch(previousSearch);
    }
    const rememberNewDate=isEntry&&!editingEntry;
    const unavailableType=isEntry?null:form.elements.account_type.selectedOptions[0];
    if(unavailableType?.hasAttribute('data-unavailable')){
      throw Object.assign(new Error(`O tipo de conta “${unavailableType.textContent}” deixou de estar disponível. Escolha um tipo ativo.`),
        {field:'account_type'});
    }
    let route = 'accounts';
    const amount = String(data.amount || '').trim();
    if (!/^[+-]?\d+(?:[,.]\d{1,2})?$/.test(amount)) {
      throw new Error('Informe um valor com até duas casas decimais, por exemplo 5505,14.');
    }
    if (form.id === 'entry-form') {
      if (editingEntry?.occurrence) route = data.realize ? 'realize-occurrence' : 'edit-occurrence';
      else if (editingEntry) route = editableStandalonePlan() && data.status === 'movements' ? 'realize-entry' : 'edit-entry';
      else route = data.repeat ? 'recurring' : data.status;
      if (route === 'recurring') data.first_paid = data.status === 'movements';
      if (route === 'edit-entry' && !isLedgerPlan(editingEntry) && data.status === 'planned') {
        data.return_to_plan = true;
      }
      delete data.status;
      delete data.repeat;
      delete data.realize;
      const budgetOnly = data.series_budget_only === 'on', variableAmount = data.series_variable === 'on';
      delete data.series_budget_only;
      delete data.series_variable;
      if (route === 'recurring' && data.kind !== 'transfer' && (budgetOnly || variableAmount)) {
        data.show_in_statement = !budgetOnly;
        data.variable_amount = variableAmount;
      }
      if (editingEntry?.is_transfer) data.kind = 'transfer';
      data.account_id = Number(data.account_id);
      if (data.kind === 'transfer') data.destination_id = Number(data.destination_id);
      for (const name of ['category_id', 'contact_id', 'payment_method_id']) {
        data[name] = data[name] ? Number(data[name]) : null;
      }
      if (editingEntry) {
        data.expected_revision = editingEntry.revision;
        if (editingEntry.occurrence) {
          const {recurrence_id, number, kind} = editingEntry.occurrence;
          Object.assign(data, {recurrence_id, number, occurrence_kind:kind,
            occurrence_signature:editingEntry.occurrence_signature});
        } else {
          data.entry_id = editingEntry.entry_id;
        }
      } else if (route === 'planned') {
        data.expected_day = data.day;
        delete data.day;
      } else if (route === 'recurring') {
        data.interval = Number(data.interval);
        data.count = data.count ? Number(data.count) : null;
      }
    } else if (data.account_id) {
      route = 'account-edit';
      data.account_id = Number(data.account_id);
    } else {
      data.account_type = data.account_type || 'unclassified';
    }
    const receiptDraft=form.id==='entry-form'?entryReceiptDraft:null;
    if(receiptDraft&&(receiptDraft.files.length||receiptDraft.removed.size)){
      if(!['movements','edit-entry'].includes(route)||data.return_to_plan){
        throw new Error('Para salvar as alterações de comprovantes, mantenha o lançamento como realizado e sem repetição neste formulário.');
      }
      const files=await Promise.all(receiptDraft.files.map(encodeReceipt));
      if(!current()||receiptDraft!==entryReceiptDraft)return;
      if(route==='movements'){
        route='movement-with-attachment';
        data.attachment=files[0];
      } else {
        route='edit-entry-with-attachments';
        data.receipt_changes={add:files,remove:[...receiptDraft.removed]};
      }
    }
    if (['realize-entry','realize-occurrence'].includes(route)) {
      const confirmed=await confirmRealizationDate(data.day || editingEntry?.expected_day || editingEntry?.day, data.amount);
      if (!confirmed||!current()) return;
      data.day=confirmed.day;data.amount=confirmed.amount;
      form.elements.day.value=confirmed.day;form.elements.amount.value=confirmed.amount.replace('.',',');
    }
    if(['edit-occurrence','realize-occurrence'].includes(route)&&editingEntry&&!editingEntry.realized){
      const reference=editingEntry.occurrence;
      const changed=Math.round(Number(data.amount.replace(',','.'))*100)!==Math.abs(editingEntry.cents)||['description','account_id','destination_id','category_id','contact_id','payment_method_id'].some(name=>String(data[name]??'')!==String(editingEntry[name]??''));
      const dateChanged=route==='edit-occurrence'&&data.day!==editingEntry.expected_day;
      if((changed||dateChanged)&&(reference.count==null||reference.number<reference.count)){
        const scope=await chooseOccurrenceScope(dateChanged);if(scope===null)return;data.apply_next=scope;
      }else data.apply_next=false;
    }
    if(!current())return;
    try {
      await saveCommand(form, route, data);
    } catch(error) {
      if(current())throw error;
      return;
    }
    if(!sameSession())return;
    if(route==='account-edit')window.dispatchEvent(new CustomEvent('terakron:catalog-changed'));
    if(!current()){
      await refreshAfterSave();
      return;
    }
    if(rememberNewDate)rememberEntryDate(dateOwner,'ledger',data.day||data.expected_day);
    dialog.close();
    form.reset();
    day.value = currentFinanceDay();
    if (route === 'realize-entry' || route === 'realize-occurrence') byId('month').value = data.day.slice(0, 7);
    status(route === 'realize-occurrence' ? 'Ocorrência confirmada.' :
      route === 'realize-entry' ? 'Lançamento realizado.' :
      route === 'account-edit' ? 'Conta atualizada.' : '');
    await refreshAfterSave();
  });
}

let cardCatalogRequest=null;
byId('card-catalog-dialog').addEventListener('close',event=>{
  if(!event.currentTarget.open)cardCatalogRequest?.abort();
});
async function openCardCatalog() {
  const dialog=byId('card-catalog-dialog'),list=byId('card-catalog-items'),error=byId('card-catalog-error'),owner=workspace;
  cardCatalogRequest?.abort();
  const request=cardCatalogRequest=new AbortController();
  const current=()=>workspace===owner&&dialog.open&&cardCatalogRequest===request&&!request.signal.aborted;
  list.textContent='Carregando cartões…';error.hidden=true;dialog.showModal();
  try {
    const cards=await api(`/api/workspaces/${owner}/cards`,undefined,request.signal);
    if(!current())return;
    cardCatalog=new Map(cards.map(card=>[String(card.id),card]));list.replaceChildren();
    for(const card of cards){
      const row=document.createElement('li');row.className='catalog-item';
      const label=document.createElement('span');label.textContent=card.name+(card.active?'':' · Inativo');
      const edit=document.createElement('button');edit.type='button';edit.className='icon';edit.textContent='✎';edit.title='Editar cartão';edit.setAttribute('aria-label','Editar cadastro do cartão '+card.name);
      edit.addEventListener('click',()=>{dialog.close();openCardProfile(card);});row.append(accountBankIdentity(card,label),edit);const members=document.createElement('button');members.type='button';members.className='icon';members.textContent='♙';members.title='Gerenciar portadores';members.setAttribute('aria-label','Portadores do cartão '+card.name);members.addEventListener('click',()=>{dialog.close();openCardMembers(card.id);});row.append(members);list.append(row);
    }
    if(!cards.length)list.textContent='Nenhum cartão cadastrado.';
  }catch(failure){if(current()){list.replaceChildren();error.textContent=failure.message;error.hidden=false;}}
  finally{if(cardCatalogRequest===request)cardCatalogRequest=null;}
}
byId('card-catalog-new').addEventListener('click',()=>{byId('card-catalog-dialog').close();byId('new-card').click();});

function confirmRealizationDate(day, amount) {
  const value=byId('realization-amount');value.value=String(amount).replace('.',',');value.setCustomValidity('');
  const dialog=byId('realization-date-dialog'),input=byId('realization-date'),button=byId('realization-date-confirm');
  input.value=day||currentFinanceDay();input.max=currentFinanceDay();dialog.returnValue='';let result=null;
  return new Promise(resolve=>{
    const validate=()=>{try{value.setCustomValidity('');const normalized=cardPurchaseAmount(value.value,1,'total');value.classList.toggle('negative',false);return normalized;}catch(error){value.setCustomValidity(error.message);return null;}};
    const change=()=>value.setCustomValidity('');
    const confirm=()=>{const normalized=validate();if(input.reportValidity()&&value.reportValidity()&&normalized){result={day:input.value,amount:normalized};dialog.close('confirmed');}};
    const close=()=>{button.removeEventListener('click',confirm);value.removeEventListener('input',change);resolve(dialog.returnValue==='confirmed'?result:null);};
    value.addEventListener('input',change);button.addEventListener('click',confirm);dialog.addEventListener('close',close,{once:true});dialog.showModal();input.focus();
  });
}

function chooseOccurrenceScope(dateChanged){
  const dialog=byId('occurrence-scope-dialog');dialog.returnValue='';
  dialog.querySelector('.panel-note').textContent=dateChanged
    ?'Ao escolher os próximos previstos, o vencimento regular seguirá a nova data. Lançamentos já realizados e datas ajustadas individualmente serão preservados.'
    :'Os já realizados e as datas próprias das próximas ocorrências serão preservados. Previsões futuras editadas anteriormente receberão os novos dados.';
  return new Promise(resolve=>{dialog.addEventListener('close',()=>resolve(dialog.returnValue==='future'?true:dialog.returnValue==='single'?false:null),{once:true});dialog.showModal();});
}

window.matchMedia('(max-width:600px)').addEventListener('change',event=>{
  for(const row of byId('card-purchases').querySelectorAll('tr[data-card-purchase]')){
    const state=row.querySelector('.entry-state'),mobile=row.querySelector('.card-purchase-mobile');
    if(state&&mobile)(event.matches?mobile:row.cells[2]).prepend(state);
  }
});

byId('card-invoice-month').value=currentFinanceDay().slice(0,7);
byId('card-invoice-month').addEventListener('change',()=>loadCardInvoiceStatement());
async function loadCardInvoiceStatement(offset=0) {
  const version=++invoiceStatementVersion,owner=workspace,card=byId('card-select').value,month=byId('card-invoice-month').value;
  const membersReady=cardMembersReady;
  currentInvoiceRequest?.abort();
  currentInvoiceRequest=null;
  const table=byId('card-statement'),message=byId('card-statement-message'),more=byId('card-statement-more');
  if(!offset){resetInvoiceActions();table.tBodies[0].replaceChildren();updateBulkConference(table);table.hidden=true;byId('selected-invoice-summary').hidden=true;byId('invoice-metrics').hidden=true;more.hidden=true;}
  if(!owner||!card||!month)return;
  if(!offset)void renderFutureCardCommitments();
  const request=currentInvoiceRequest=new AbortController();
  message.textContent='Carregando fatura…';more.disabled=true;
  try {
    const filters=new URLSearchParams({month,offset:String(offset),q:byId('card-statement-search').value,state:invoiceFilterValue('card-statement-state'),order:invoiceFilterValue('card-statement-order'),include_planned:invoiceFilterValue('card-statement-flow')});
    for(const [name,query] of invoiceColumnQueries) filters.set(name,query);
    const result=await api(`/api/workspaces/${owner}/card-statement/${card}?${filters}`,undefined,request.signal);
    if(version!==invoiceStatementVersion||workspace!==owner||byId('card-select').value!==card)return;
    const categories = new Map((classifications?.categories ?? []).map(item => [item.id, item]));
    const contacts = new Map((classifications?.contacts ?? []).map(item => [item.id, item.name]));
    let group=offset?table.tBodies[0].lastElementChild?.dataset.memberGroup:null;
    let leveDay=offset?table.tBodies[0].lastElementChild?.dataset.leveDay??null:null;
    const groupTotals=new Map((result.member_totals??[]).map(g=>[String(g.id),g]));
    for(const item of result.rows){
      const member=String(item.member_id??0);
      if(result.grouped!==false&&member!==group){
        const groupRow=table.tBodies[0].insertRow();groupRow.className='card-member-group';const title=groupRow.insertCell();title.colSpan=table.tHead.rows[0].cells.length;const total=groupTotals.get(member);title.append(total?.name??'Fatura');if(total){title.append(' · Subtotal do grupo: ');const value=document.createElement('strong');signed(total.cents,value);title.append(value);}group=member;leveDay=null;
      }
      const dayText=item.day?item.day.split('-').reverse().join('/'):'Sem data';
      if(dayText!==leveDay){const heading=table.tBodies[0].insertRow();heading.className='leve-day-heading';heading.dataset.memberGroup=member;heading.dataset.leveDay=dayText;const cell=document.createElement('th');cell.scope='rowgroup';cell.colSpan=100;cell.textContent=dayText;heading.append(cell);}
      const row=table.tBodies[0].insertRow();row.dataset.memberGroup=member;row.dataset.leveDay=dayText;row.classList.add(dayText!==leveDay?'leve-day-start':'leve-day-repeat');leveDay=dayText;row.insertCell().textContent=dayText;
      const description = row.insertCell();
      description.textContent = item.description;
      const dueCell=row.insertCell();dueCell.hidden=true;dueCell.textContent=item.due.split('-').reverse().join('/');
      const badge=document.createElement('span');badge.className='entry-state';badge.dataset.state=item.state;badge.textContent=item.state;row.insertCell().append(badge);
      row.insertCell().textContent=item.installment_label;
      row.dataset.invoiceRow='1';const mobile=document.createElement('small');mobile.className='invoice-mobile';mobile.textContent=item.occurrence_number?'Fixa '+item.occurrence_number+'/'+(item.occurrence_total??'∞'):item.kind==='purchase'?'Parcela '+item.number+'/'+item.total:'';description.append(mobile);
      const value=row.insertCell();value.className='amount';signed(item.cents,value);
      const balance=row.insertCell();balance.className='amount';if(item.balance_cents===null){balance.textContent='—';}else{signed(item.balance_cents,balance);const small=document.createElement('span');small.className='invoice-mobile-balance';small.append('Saldo acumulado da fatura inteira: ');const amount=document.createElement('strong');signed(item.balance_cents,amount);small.append(amount);description.append(small);}
      const actionCell=row.insertCell();const actions=document.createElement('div');actions.className='invoice-actions toolbar';actionCell.append(actions);
      const selectedCard=cardCatalog.get(card);
      const activeRow=()=>row.isConnected&&workspace===owner&&byId('card-select').value===card&&byId('card-invoice-month').value===month
        &&!byId('card-statement-panel').hidden&&!byId('cards-view').hidden;
      async function purchaseAction(callback,button,{schedule=false,needsCatalog=true}={}){
        const action=++cardPurchaseActionGeneration;
        const current=()=>action===cardPurchaseActionGeneration&&activeRow();
        button.disabled=true;
        const query=schedule?'?schedule=1':'';
        try{const [purchase]=await Promise.all([api(`/api/workspaces/${owner}/card-purchase/${item.purchase_id}${query}`),needsCatalog?membersReady:null]);
          if(current()&&purchase.card_id===Number(card)&&
              (!needsCatalog||await cardActionClassifications(purchase,current)))callback(purchase);
        }catch(error){if(current())message.textContent=error.message;}finally{button.disabled=false;}
      }
      function action(text,label,callback){const button=document.createElement('button');button.type='button';button.className='icon';setUiGlyph(button, glyphIcons[text], text);button.title=label;button.setAttribute('aria-label',label);if(text==='✎')button.dataset.invoiceQuickEdit='true';button.addEventListener('click',()=>callback(button));actions.append(button);return button;}
      if(item.kind==='recurring'&&selectedCard?.active){
        async function fixedPurchase(callback){
          const action=++cardPurchaseActionGeneration;
          const current=()=>action===cardPurchaseActionGeneration&&activeRow();
          try{
            const [entry]=await Promise.all([api(`/api/workspaces/${owner}/card-fixed-entry/${item.id}/${item.number}`),membersReady]);
            if(current()&&await cardActionClassifications(entry,current))callback(entry);
          }catch(error){if(current())showCardError(error);}
        }
        action('✎','Editar compra '+item.description,()=>fixedPurchase(openCardPurchaseEdit));
        action('⧉','Clonar compra '+item.description,()=>fixedPurchase(openCardPurchaseClone));
        action('⌫','Excluir compra '+item.description,()=>openCardDeleteReview(Number(card),null,false,activeRow,item));
        action('✓','Confirmar compra '+item.description,()=>fixedPurchase(p=>{openCardPurchaseEdit(p);cardPurchaseEditForm.elements.realize.value='confirmed';}));
        const link=document.createElement('button');link.type='button';link.className='description-link';link.textContent=item.description;link.setAttribute('aria-label','Editar compra pela descrição '+item.description);link.addEventListener('click',()=>fixedPurchase(openCardPurchaseEdit));description.firstChild.replaceWith(link);
      }else if(item.kind==='purchase'&&selectedCard?.active){

        if (item.total > 1) action('ⓘ','Ver parcelas de '+item.description,button=>purchaseAction(openCardPurchaseSchedule,button,{schedule:true,needsCatalog:false}));
        if(item.state!=='Previsto')action('↶','Conferir estornos: '+item.description,button=>purchaseAction(p=>openCardRefund(selectedCard,p),button));
        action('✎','Editar compra '+item.description,button=>purchaseAction(openCardPurchaseEdit,button));
        if(item.can_review_refund)action('↺','Corrigir débito importado como estorno',()=>openInvoiceRefundRepair(selectedCard,item));
        action('⧉','Clonar compra '+item.description,button=>purchaseAction(openCardPurchaseClone,button));
        action('⌫','Excluir compra '+item.description,()=>openCardDeleteReview(Number(card),
          [{id:item.purchase_id,revision:item.revision}],false,activeRow));
        if(item.state!=='Previsto')action(item.state==='Conciliado'?'↶':'◇',item.state==='Conciliado'?'Desfazer conciliação '+item.description:'Conciliar compra '+item.description,button=>purchaseAction(openCardConference,button,{needsCatalog:false}));
        if(item.state==='Previsto')action('✓','Confirmar compra '+item.description,button=>purchaseAction(openCardRealization,button,{needsCatalog:false}));
        if(item.state==='Confirmado')action('↶','Voltar compra a previsto: '+item.description,button=>purchaseAction(p=>{
          openCardPurchaseEdit(p);
          cardPurchaseEditForm.elements.realize.value='planned';
          cardPurchaseEditForm.elements.purchased.value=p.entry.expected_day||p.entry.realized_day;
          cardPurchaseEditForm.elements.realize.focus();
        },button));
        const link=document.createElement('button');link.type='button';link.className='description-link';link.textContent=item.description;link.setAttribute('aria-label','Editar compra pela descrição '+item.description);link.addEventListener('click',()=>purchaseAction(openCardPurchaseEdit,link));description.firstChild.replaceWith(link);
      }else if(item.kind==='payment'&&selectedCard?.active){
        action('↶','Cancelar pagamento desta fatura',()=>openPaymentCancel({card_payment_id:item.payment_id,day:item.day,cents:item.cents,account:selectedCard.name}));
      }else if(item.kind==='credit'&&selectedCard?.active){
        action('ⓘ','Consultar crédito de '+item.description,button=>purchaseAction(p=>openCardRefund(selectedCard,p),button));
        const origin=document.createElement('button');
        origin.type='button';
        origin.className='description-link';
        origin.textContent='Ver compra de origem';
        origin.setAttribute('aria-label','Ver compra de origem de '+item.description);
        origin.addEventListener('click',()=>purchaseAction(openCardPurchaseEdit,origin));
        description.append(origin);
      }
      for(const value of [item.kind_label,selectedCard?.name||'']){
        const extra=row.insertCell();extra.className='invoice-extra';extra.textContent=value;
      }
      const category = categories.get(item.category_id);
      const parent = categories.get(category?.parent_id);
      const categoryCell = row.insertCell();
      categoryCell.className = 'invoice-category';
      categoryCell.textContent = parent?.label ?? (category?.label || (item.category_id ? 'Categoria não disponível' : '—'));
      if (parent) appendSecondary(categoryCell, 'invoice-subcategory', category.name || category.label);
      const contactCell = row.insertCell();
      contactCell.className = 'invoice-contact';
      contactCell.textContent = contacts.get(item.contact_id) || (item.contact_id ? 'Contato não disponível' : '—');
      {const payment=item.kind==='payment'&&selectedCard?.active&&item.entry_id!=null;const check=appendBulkConference(row,item,payment?item.entry_id:item.kind==='purchase'&&selectedCard?.active&&!item.fixed_series_id?item.purchase_id:null);if(payment)check.dataset.ledger='1';}
    }
    updateBulkConference(table);
    for(const field of byId('selected-invoice-summary').querySelectorAll('[data-invoice]'))signed(result.summary[field.dataset.invoice],field);
    const projected = result.summary.remaining_cents + result.summary.planned_cents;
    signed(projected,byId('selected-invoice-projected'));
    if (result.invoices.length || result.rows.length) {
      renderWorkspaceMetrics('invoice-metrics', {...result.summary, projected});
    }
    byId('selected-invoice-due').textContent=result.invoices.length?'Vencimento: '+result.invoices.map(item=>item.due.split('-').reverse().join('/')).join(', '):'Nenhuma fatura neste mês.';
    const unallocated=byId('invoice-unallocated');unallocated.replaceChildren();unallocated.hidden=!result.unallocated_opening_cents;
    if(result.unallocated_opening_cents){unallocated.append('Dívida inicial sem vencimento: ');const amount=document.createElement('span');signed(-result.unallocated_opening_cents,amount);unallocated.append(amount,' — ainda não pertence a uma fatura.');}
    resetInvoiceActions();
    const selectedCard = cardCatalog.get(card);
    for (const invoice of result.invoices) {
      const due = invoice.due.split('-').reverse().join('/');
      const closingStatus = invoice.closed ? (invoice.requires_review ? 'Fechada · revisar' : 'Fechada') : 'Aberta';
      const settlement = { paid:'Paga', settled_by_credit:'Quitada por crédito' }[invoice.payment_status];
      const status = settlement
        ? settlement + (invoice.requires_review ? ' · revisar fechamento' : '')
        : closingStatus + (invoice.payment_status === 'partial' ? ' · Parcialmente paga' : '');
      const group = document.createElement('section');
      const note = document.createElement('p');
      note.className = 'panel-note';
      note.textContent = (result.invoices.length > 1 ? 'Fatura de ' + due : 'Fatura') + ' · ' + status;
      group.append(note);
      byId('selected-invoice-payments').append(group);
      if (!selectedCard?.active) continue;
      const options = byId('card-entry-type');
      // O seletor Compra/Estorno permanece disponível mesmo sem fatura carregada.
      const actions = document.createElement('div');
      actions.className = 'toolbar';
      const closing = document.createElement('button');
      closing.type = 'button';
      closing.textContent = invoice.closed ? 'Reabrir fatura' : 'Fechar fatura';
      closing.setAttribute('aria-label', closing.textContent + ' ' + due);
      closing.addEventListener('click', () => openCardClosing(selectedCard, invoice));
      const pay = document.createElement('button');
      pay.type = 'button';
      pay.textContent = 'Pagar fatura';
      pay.disabled = invoice.remaining_cents <= 0 || !bankAccounts.length;
      if (pay.disabled) pay.title = invoice.remaining_cents <= 0 ? 'Sem saldo a pagar' : 'Cadastre uma conta para o pagamento';
      pay.addEventListener('click', () => openPayment(selectedCard, invoice, due));
      actions.append(closing, pay);
      group.append(actions);
      if (invoice.payment_plan) {
        const plan = invoice.payment_plan;
        const bank = bankAccounts.find(account => account.id === plan.source_id);
        const info = document.createElement('small');
        info.textContent = 'Pagamento previsto em ' + plan.day.split('-').reverse().join('/') +
          ' · ' + money.format(plan.cents / 100) + (bank ? ' · ' + bank.name : '');
        group.append(info);
      }
    }
    const filtered=Boolean(filters.get('q')||filters.get('state')||invoiceColumnQueries.size);
    const hasRows=Boolean(table.tBodies[0].rows.length);
    byId('selected-invoice-summary').hidden=false;table.hidden=!hasRows&&!filtered;
    message.textContent=hasRows?'':filtered?'Nenhum lançamento corresponde aos filtros.':'Nenhum lançamento nesta fatura.';
    if(filtered)message.append(' O resumo mostra a fatura inteira.');
    message.append(result.include_planned?' Saldo cronológico da fatura com previsões.':' Saldo cronológico da fatura somente com realizados.');message.append(' O saldo considera todos os portadores e lançamentos da fatura, inclusive os ocultos por filtros e paginação.');
    more.hidden=result.next_offset===null;more.onclick=()=>loadCardInvoiceStatement(result.next_offset);
  }catch(error){if(version===invoiceStatementVersion)message.textContent=error.message;}
  finally{
    if(currentInvoiceRequest===request)currentInvoiceRequest=null;
    if(version===invoiceStatementVersion)more.disabled=false;
  }
}

window.matchMedia('(max-width:600px)').addEventListener('change',event=>{
  for(const row of byId('card-statement').querySelectorAll('tr[data-invoice-row]')){
    const badge=row.querySelector('.entry-state'),mobile=row.querySelector('.invoice-mobile');
    if(badge&&mobile)(event.matches?mobile:row.cells[3]).prepend(badge);
    const actions=row.querySelector('.invoice-actions');if(actions)(event.matches?row.cells[1]:row.cells[7]).append(actions);
  }
});
let cardPurchaseEditQuote=null,cardPurchaseEditVersion=0;
const cardPurchaseEditForm=byId('purchase-form');
let cardPurchaseImport;
const cardPurchaseDialog=byId('purchase-dialog');
function setCardPurchaseMode(mode){
  const form=cardPurchaseEditForm,f=form.elements;
  byId('card-entry-type').value='';
  if(form.dataset.refundDraft)syncManualCardType();
  form.dataset.mode=mode;
  byId('purchase-nature').textContent='Despesa';
  delete form.dataset.importedPart;
  const fresh=mode==='new',editing=mode==='edit',importing=mode==='import';
  byId('purchase-title').textContent=fresh?'Novo lançamento no cartão':editing?'Editar lançamento no cartão':'Revisar lançamento importado no cartão';
  byId('purchase-holder-label').htmlFor=importing?'correction-cartao':'purchase-holder';
  byId('purchase-add-member').disabled=importing;
  byId('card-entry-type').disabled=!fresh;
  byId('purchase-to-bank').hidden=!fresh;
  byId('purchase-import-fields').hidden=!importing;
  byId('purchase-import-details').hidden=!importing;
  byId('purchase-import-details').open=false;
  for(const name of ['purchase_id','expected_revision','fixed_series_id','fixed_number','scope','confirm_limit'])f[name].disabled=!editing;
  for(const id of ['card-edit-scope-field','card-purchase-edit-credits','card-purchase-edit-limit','card-purchase-edit-preview','purchase-preview'])byId(id).hidden=true;
  const model=f.remember_template;
  model.disabled=importing;
  model.closest('label').hidden=importing;
  f.repetition.disabled=false;
  f.repetition.options[2].disabled=editing;
  cancelPurchaseInvoiceSuggestion();
}
byId('purchase-import-reset').addEventListener('click',()=>cardPurchaseImport?.reset());
byId('purchase-add-member').addEventListener('click',()=>{
  const form=cardPurchaseEditForm, generation=purchaseFormGeneration;
  if(!cardPurchaseDialog.open)return;
  if(form.dataset.mode==='import'){
    const review=cardPurchaseImport,choice=review?.memberChoice();
    if(choice)openCardMembers(choice.cardId,null,false,(member,members)=>{
      if(cardPurchaseDialog.open&&purchaseFormGeneration===generation&&cardPurchaseImport===review)choice.apply(member,members);
    });
    return;
  }
  const cid=Number(form.elements.card_id.value);
  if(!cardCatalog.get(String(cid))?.active)return;
  openCardMembers(cid,null,false,(member,members)=>{
    if(!cardPurchaseDialog.open||generation!==purchaseFormGeneration||Number(form.elements.card_id.value)!==cid)return;
    if(Number(byId('card-select').value)===cid)cardMemberCatalog=members;
    const field=form.elements.member_id;
    field.replaceChildren(...members.filter(item=>item.active).map(item=>new Option(item.name,item.id)));
    field.value=String(member.id);
    field.dispatchEvent(new Event('input',{bubbles:true}));
    field.dispatchEvent(new Event('change',{bubbles:true}));
  });
});
cardPurchaseDialog.addEventListener('close',()=>{
  if(cardPurchaseEditForm.dataset.mode==='import'){
    const active=cardPurchaseImport;cardPurchaseImport=null;active?.closed();
  }
});
window.addEventListener('terakron:review-card-import',event=>{
  if(cardPurchaseDialog.open)return;
  setCardPurchaseMode('import');
  const f=cardPurchaseEditForm;
  f.reset();
  f.querySelector('.form-error').hidden=true;
  cardPurchaseImport=event.detail;
  cardPurchaseImport.fill(f);
  syncCardRepetition();
  f.querySelector('.primary').textContent='Aplicar e conferir';
  cardPurchaseDialog.showModal();
});
function clearCardPurchaseEdit(){cardPurchaseEditVersion++;cardPurchaseEditQuote=null;byId('card-purchase-edit-preview').hidden=true;byId('card-purchase-edit-limit').hidden=true;cardPurchaseEditForm.elements.confirm_limit.checked=false;if(cardPurchaseEditForm.dataset.mode==='edit')cardPurchaseEditForm.querySelector('.primary').textContent='Conferir alterações';}
function openCardPurchaseSchedule(purchase) {
  const dialog = byId('card-purchase-schedule-dialog');
  const rows = byId('card-purchase-schedule-rows');
  const month = byId('card-invoice-month').value;
  const schedule = purchase.imported_schedule ?? purchase.allocations;
  const remaining = schedule.filter(item => item.due.slice(0, 7) >= month);
  signed(-remaining.reduce((total, item) => total + item.cents, 0), byId('card-purchase-schedule-total'));
  byId('card-purchase-schedule-description').textContent = purchase.entry.description;
  rows.replaceChildren();
  for (const installment of schedule) {
    const row = rows.insertRow();
    row.insertCell().textContent = (installment.display_number ?? installment.number) + '/' +
      (installment.total ?? purchase.installments);

    const invoiceMonth = installment.due.slice(0, 7);
    const label = invoiceMonth.split('-').reverse().join('/');
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'description-link';
    button.textContent = label;
    button.setAttribute('aria-label', 'Abrir fatura de ' + label);
    button.addEventListener('click', () => {
      dialog.close();
      selectInvoiceMonth(invoiceMonth);
    });
    row.insertCell().append(button);

    const due = document.createElement('time');
    due.dateTime = installment.due;
    due.textContent = installment.due.split('-').reverse().join('/');
    row.insertCell().append(due);
    const amount = row.insertCell();
    amount.className = 'amount';
    signed(-installment.cents, amount);
  }
  dialog.showModal();
}

function openCardPurchaseEdit(purchase){
  const card = cardCatalog.get(String(purchase.card_id));
  setCardPurchaseMode('edit');
  byId('purchase-card-name').textContent=card?.name??'Cartão selecionado';
  const f=cardPurchaseEditForm;f.reset();f.elements.card_id.value=purchase.card_id;clearCardPurchaseEdit();const e=purchase.entry;fillCardClassifications(f,e);
  const credits = byId('card-purchase-edit-credits');
  credits.hidden = !card?.active || !purchase.id || !e.realized_day || Boolean(e.cancellation_reason);
  credits.onclick = credits.hidden ? null : () => {
    byId('purchase-dialog').close();
    openCardRefund(card,purchase);
  };
  f.elements.fixed_series_id.value=purchase.fixed_series_id||'';f.elements.fixed_number.value=purchase.occurrence_number||'';
  f.elements.purchase_id.value=purchase.id;f.elements.expected_revision.value=e.revision;f.elements.description.value=e.description;
  byId('card-edit-scope-field').hidden=!(purchase.recurrence_id||purchase.fixed_series_id);f.elements.scope.value='individual';
  const fixed=Boolean(purchase.fixed_series_id);
  if(purchase.imported_part)f.dataset.importedPart='true';
  f.elements.repetition.value=fixed?'fixed':purchase.installments>1?'installment':'single';
  f.elements.repetition.disabled=fixed;
  syncCardRepetition();
  f.elements.first_installment.value=purchase.first_installment||1;f.elements.amount.value=((purchase.original_cents??e.cents)/100).toFixed(2).replace('.',',');f.elements.installments.value=purchase.installments;
  f.elements.member_id.replaceChildren(...cardMemberCatalog.filter(m=>m.active||m.id===purchase.member_id).map(m=>new Option(m.name,m.id)));f.elements.member_id.value=purchase.member_id??'';
  f.elements.invoice_month.value=purchase.allocations[0].due.slice(0,7);
  f.elements.realize.value=e.realized?'confirmed':'planned';f.elements.purchased.value=e.realized_day||e.expected_day;
  f.querySelector('.form-error').hidden=true;
  // 11/12/2026: Editar compra oferece Excluir lançamento, como o Editar da conta (mesma confirmação da lixeira da linha).
  cardEditDeleteTarget=cardEditDeleteSource?.isConnected?cardEditDeleteSource.querySelector('button[aria-label^="Excluir compra"]'):null;cardEditDeleteSource=null;
  cardEditDeleteButton.hidden=!cardEditDeleteTarget;
  openCardReceipts(e.realized_day&&!e.deleted?e.id:null);
  byId('purchase-dialog').showModal();
}
// 11/12/2026 (P_CARTAO_ANEXO_01): comprovantes na compra do cartão realizada, no mesmo padrão do lançamento da conta.
const cardReceipts=document.createElement('section');cardReceipts.id='card-receipts';cardReceipts.setAttribute('aria-label','Comprovantes');cardReceipts.hidden=true;
cardReceipts.innerHTML='<div class="row"><span>Comprovantes</span><button type="button" class="icon" id="card-receipt-add" aria-label="Anexar comprovante" title="Anexar comprovante">📎</button></div><input type="file" id="card-receipt-file" accept=".pdf,.jpg,.jpeg" hidden><p class="panel-note" id="card-receipt-message" role="status" hidden></p><ul id="card-receipt-list"></ul>';
byId('purchase-form').querySelector(':scope > .actions')?.before(cardReceipts);
let cardReceiptEntry=null,cardReceiptRows=[],cardReceiptVersion=0;
function cardReceiptMessage(text=''){const m=byId('card-receipt-message');m.textContent=text;m.hidden=!text;}
function renderCardReceipts(){
  const list=byId('card-receipt-list');list.replaceChildren();
  for(const file of cardReceiptPending||[]){
    const row=document.createElement('li'),name=document.createElement('span');name.textContent=file.name+' · a anexar';
    const remove=document.createElement('button');remove.type='button';remove.textContent='Excluir';remove.setAttribute('aria-label','Excluir '+file.name);
    remove.onclick=()=>{cardReceiptPending=cardReceiptPending.filter(x=>x!==file);renderCardReceipts();syncNewCardReceipts();};
    row.append(name,remove);list.append(row);
  }
  for(const receipt of cardReceiptRows){
    const row=document.createElement('li'),name=document.createElement('span');name.textContent=receipt.name;row.append(name);
    const link=document.createElement('a');link.href=`/api/workspaces/${workspace}/attachments/${receipt.id}`;link.download='';link.textContent='Consultar';link.setAttribute('aria-label','Consultar '+receipt.name);row.append(link);
    const remove=document.createElement('button');remove.type='button';remove.textContent='Excluir';remove.setAttribute('aria-label','Excluir '+receipt.name);
    remove.onclick=()=>{
      removeReceipt=null;receiptDelete.returnValue='';
      receiptDelete.addEventListener('close',async()=>{
        if(receiptDelete.returnValue!=='confirm'||cardReceiptEntry==null)return;
        try{await api('/api/workspaces/'+workspace+'/attachment-remove',{entry_id:cardReceiptEntry,attachment_id:receipt.id,request_key:crypto.randomUUID()});cardReceiptMessage('Comprovante excluído.');await loadCardReceipts();}
        catch(error){cardReceiptMessage(error.message);}
      },{once:true});
      receiptDelete.showModal();
    };
    row.append(remove);list.append(row);
  }
}
async function loadCardReceipts(){
  const entry=cardReceiptEntry,version=++cardReceiptVersion;
  try{const result=await api(`/api/workspaces/${workspace}/entry-attachments/${entry}`);if(version!==cardReceiptVersion)return;cardReceiptRows=result.rows.filter(r=>!r.deleted);renderCardReceipts();}
  catch(error){if(version===cardReceiptVersion)cardReceiptMessage(error.message);}
}
// Compra nova: os comprovantes escolhidos ficam pendentes e são anexados logo após gravar a compra realizada.
let cardReceiptPending=null;
function syncNewCardReceipts(){
  const f=cardPurchaseEditForm;if(f.dataset.mode!=='new'||cardReceiptPending==null)return;
  const ok=f.elements.realize.value==='confirmed'&&f.elements.repetition.value!=='fixed'&&!byId('card-entry-type').value;
  cardReceipts.hidden=!ok&&!cardReceiptPending.length;
  cardReceiptMessage(!ok&&cardReceiptPending.length?'Comprovantes só são anexados a compra realizada. Mude o Status para Realizado ou exclua os arquivos.':'');
}
function openCardReceiptsNew(){
  cardReceiptEntry=null;cardReceiptRows=[];cardReceiptVersion++;cardReceiptPending=[];
  cardReceiptMessage();renderCardReceipts();syncNewCardReceipts();
}
for(const name of ['realize','repetition'])cardPurchaseEditForm.elements[name]?.addEventListener('change',syncNewCardReceipts);
byId('card-entry-type').addEventListener('change',syncNewCardReceipts);
function confirmEarlierInvoice(text){
  let dialog=byId('card-earlier-invoice-dialog');
  if(!dialog){
    dialog=document.createElement('dialog');dialog.id='card-earlier-invoice-dialog';dialog.setAttribute('aria-labelledby','card-earlier-invoice-title');
    dialog.innerHTML='<form method="dialog"><div class="row statement-header"><h2 id="card-earlier-invoice-title">Conferir fatura</h2><button value="cancel" class="icon" aria-label="Fechar" title="Fechar">×</button></div><p id="card-earlier-invoice-text"></p><div class="actions"><button value="cancel" class="cancel">Escolher outra fatura</button><button value="confirm" class="primary">Lançar nesta fatura</button></div></form>';
    document.body.append(dialog);
  }
  byId('card-earlier-invoice-text').textContent=text.replace(/^\d+ - /,'').replace(' Escolha outra fatura ou use a fatura calculada.',' Deseja lançar nesta fatura mesmo assim?');
  dialog.returnValue='';dialog.showModal();
  return new Promise(resolve=>dialog.addEventListener('close',()=>{
    if(dialog.returnValue!=='confirm')byId('purchase-invoice-month')?.focus();
    resolve(dialog.returnValue==='confirm');
  },{once:true}));
}
async function uploadPendingCardReceipts(saved,data){
  const files=cardReceiptPending||[];cardReceiptPending=null;
  if(!files.length)return '';
  if(!data.realize||!saved?.purchase_id)return 'Os comprovantes não foram anexados porque a compra não foi gravada como realizada.';
  try{
    const purchase=await api(`/api/workspaces/${workspace}/card-purchase/${saved.purchase_id}`);
    for(const file of files)await api('/api/workspaces/'+workspace+'/attachment-upload',{entry_id:purchase.entry.id,...(await encodeReceipt(file)),request_key:crypto.randomUUID()});
    return files.length===1?'Comprovante anexado.':files.length+' comprovantes anexados.';
  }catch(error){return 'A compra foi gravada, mas o comprovante não foi anexado: '+error.message+' Anexe pelo Editar.';}
}
function openCardReceipts(entryId){
  cardReceiptPending=null;
  cardReceiptEntry=entryId??null;cardReceiptRows=[];cardReceiptVersion++;
  cardReceipts.hidden=cardReceiptEntry==null;cardReceiptMessage();renderCardReceipts();
  if(cardReceiptEntry!=null)void loadCardReceipts();
}
byId('purchase-form').addEventListener('reset',()=>{cardReceipts.hidden=true;cardReceiptEntry=null;cardReceiptPending=null;delete byId('purchase-form').dataset.acceptEarlier;});
byId('card-receipt-add').onclick=()=>{if(cardReceiptEntry!=null||cardReceiptPending)byId('card-receipt-file').click();};
byId('card-receipt-file').onchange=async()=>{
  const input=byId('card-receipt-file'),file=input.files[0];input.value='';
  if(!file||(cardReceiptEntry==null&&!cardReceiptPending))return;
  if(!/\.(pdf|jpe?g)$/i.test(file.name)||file.size===0||file.size>maxReceiptBytes){cardReceiptMessage('Escolha um PDF ou JPEG com conteúdo e até 2 MB.');return;}
  if(cardReceiptPending){
    if(cardReceiptPending.length>=5||cardReceiptPending.reduce((n,x)=>n+x.size,file.size)>maxReceiptBytes){cardReceiptMessage('Salve até cinco comprovantes por lançamento e envie até 2 MB por vez.');return;}
    cardReceiptPending=[...cardReceiptPending,file];cardReceiptMessage();renderCardReceipts();return;
  }
  if(cardReceiptRows.length>=5){cardReceiptMessage('Salve até cinco comprovantes por lançamento.');return;}
  try{cardReceiptMessage('Anexando…');const encoded=await encodeReceipt(file);await api('/api/workspaces/'+workspace+'/attachment-upload',{entry_id:cardReceiptEntry,...encoded,request_key:crypto.randomUUID()});cardReceiptMessage('Comprovante anexado.');await loadCardReceipts();}
  catch(error){cardReceiptMessage(error.message);}
};
let cardEditDeleteSource=null,cardEditDeleteTarget=null;
byId('card-statement')?.addEventListener('click',event=>{const tr=event.target.closest?.('tr');if(tr)cardEditDeleteSource=tr;},true);
const cardEditDeleteButton=document.createElement('button');cardEditDeleteButton.type='button';cardEditDeleteButton.className='entry-delete-action';cardEditDeleteButton.textContent='Excluir lançamento';cardEditDeleteButton.hidden=true;if(typeof addUiIcon==='function')addUiIcon(cardEditDeleteButton,'delete');
byId('purchase-form').querySelector(':scope > .actions')?.append(cardEditDeleteButton);
byId('purchase-form').addEventListener('reset',()=>{cardEditDeleteButton.hidden=true;});
cardEditDeleteButton.addEventListener('click',()=>{const target=cardEditDeleteTarget;cardEditDeleteTarget=null;byId('purchase-dialog').close();if(target?.isConnected)target.click();});
async function saveCardPurchaseEdit(data,restoreControls){
  const owner=workspace,session=accessGeneration,opening=purchaseFormGeneration,version=cardPurchaseEditVersion;
  const current=()=>owner===workspace&&session===accessGeneration&&opening===purchaseFormGeneration&&
    version===cardPurchaseEditVersion&&cardPurchaseDialog.open&&cardPurchaseEditForm.dataset.mode==='edit';
  data.contact_id=data.contact_id?Number(data.contact_id):null;
  data.state=data.realize;
  data.day=data.purchased;
  const parcelled=data.repetition==='installment';
  data.installments=parcelled?Number(data.installments):1;
  data.first_installment=parcelled?Number(data.first_installment):1;
  let payload={purchase_id:Number(data.purchase_id),expected_revision:Number(data.expected_revision),description:data.description,amount:data.amount,installments:Number(data.installments),first_installment:Number(data.first_installment),invoice_month:data.invoice_month,state:data.state,day:data.day,scope:data.scope||'individual',category_id:data.category_id?Number(data.category_id):null,member_id:Number(data.member_id)};
  if(data.remember_template)payload.remember_template=true;
  if(parcelled)payload.amount_mode=data.amount_mode;
  payload.contact_id=data.contact_id;
  const fixed=Number(data.fixed_series_id),virtual=fixed&&!Number(data.purchase_id),future=fixed&&data.scope==='future';
  if((virtual||future)&&(Number(data.installments)!==1||Number(data.first_installment)!==1))throw new Error('A ocorrência fixa precisa ter uma parcela. Para parcelar, registre uma compra própria.');
  if(virtual||future){payload={series_id:fixed,number:Number(data.fixed_number),description:data.description,amount:data.amount,day:data.day,state:data.state,category_id:payload.category_id,member_id:payload.member_id,invoice_month:data.invoice_month,contact_id:data.contact_id};if(future)payload.expected_revision=Number(data.expected_revision);}
  const editRoute=future?'card-fixed-series-edit':virtual?'card-fixed-save':'card-purchase-edit';
  if(!cardPurchaseEditQuote){
    const quote=await readDialogPreview(cardPurchaseDialog,current,restoreControls,signal=>
      api(`/api/workspaces/${owner}/${editRoute}-preview`,{...payload,request_key:crypto.randomUUID()},signal));
    if(!quote)return;
    cardPurchaseEditQuote=quote;
    renderInstallments(byId('card-purchase-edit-allocations'),cardPurchaseEditQuote.allocations,cardPurchaseEditQuote.original_allocations);
    const impact=byId('card-purchase-edit-impact');impact.replaceChildren('Saldo do cartão após a revisão: ');const value=document.createElement('strong');signed(cardPurchaseEditQuote.projected_balance_cents,value);impact.append(value);if(cardPurchaseEditQuote.open_ended_scope)impact.append(' · Esta e todas as próximas previstas serão atualizadas. Realizadas posteriores permanecem intactas. A projeção exibida cobre '+cardPurchaseEditQuote.projection_start+' até '+cardPurchaseEditQuote.projection_end+'.');else if(cardPurchaseEditQuote.changed_count)impact.append(' · '+cardPurchaseEditQuote.changed_count+' ocorrência(s) serão alteradas. '+cardPurchaseEditQuote.skipped_count+' realizada(s) ou excluída(s) posteriores serão preservadas.');
    if(payload.state==='planned'&&cardPurchaseEditQuote.entry?.realized)
      impact.append('. A compra voltará à previsão e deixará de compor o realizado.');
    if(cardPurchaseEditQuote.payments_preserved)impact.append('. Os pagamentos existentes permanecem nas faturas de origem, inclusive eventual crédito.');
    byId('card-purchase-edit-limit').hidden=!cardPurchaseEditQuote.exceeds_limit;byId('card-purchase-edit-preview').hidden=false;cardPurchaseEditForm.querySelector('.primary').textContent='Confirmar alterações';return;
  }
  const accepted=cardPurchaseEditQuote;
  try{
    await saveCommand(cardPurchaseEditForm,editRoute,{...payload,expected_signature:accepted.signature,confirm_limit_exceeded:!!data.confirm_limit});
  }catch(error){
    if(!current())return;
    if(error.status===400)clearCardPurchaseEdit();
    throw error;
  }
  if(!current())return;
  const currentMonth=byId('card-invoice-month').value;
  const revisedMonths=accepted.allocations.map(row=>row.due.slice(0,7));
  const month=revisedMonths.includes(currentMonth)?currentMonth:revisedMonths[0];byId('purchase-dialog').close();clearCardPurchaseEdit();byId('card-invoice-month').value=month;status('Compra atualizada.');await loadCardDetails();
}
function openCardPurchaseClone(purchase){
  byId('new-card-purchase').click();
  const f=byId('purchase-form');
  f.elements.amount_mode.value='total'; // A cópia carrega o valor original da compra.
  f.elements.repetition.value=purchase.installments>1?'installment':'single';
  syncCardRepetition();
  fillCardClassifications(f,purchase.entry);
  f.elements.description.value=purchase.entry.description;
  f.elements.first_installment.value=purchase.first_installment||1;
  f.elements.amount.value=((purchase.original_cents??purchase.entry.cents)/100).toFixed(2).replace('.',',');
  f.elements.installments.value=purchase.installments;
  f.elements.realize.value='planned';
  if(cardMemberCatalog.some(m=>m.id===purchase.member_id&&m.active))f.elements.member_id.value=purchase.member_id;
}

let cardSearchTimer=0;
const invoiceFilterDialog=byId('invoice-filter-dialog');
const invoiceFilterFields=['card-statement-state','card-statement-order','card-statement-flow'];
let invoiceFilterDraft=null;
const readInvoiceFilters=()=>Object.fromEntries(invoiceFilterFields.map(id=>[id,byId(id).value]));
const invoiceFilterValue=id=>invoiceFilterDraft?.[id]??byId(id).value;

for (const [kind, field] of [['search','card-statement-search'], ['filter','card-statement-state']]) {
  byId('invoice-' + kind + '-open').addEventListener('click', () => {
    showCardConsultation('card-statement-panel');
    if(kind==='filter')invoiceFilterDraft=readInvoiceFilters();
    byId('invoice-' + kind + '-dialog').showModal();
    byId(field).focus();
  });
}
byId('card-statement-search').addEventListener('input',()=>{clearTimeout(cardSearchTimer);cardSearchTimer=setTimeout(()=>loadCardInvoiceStatement(),350);});
for(const id of invoiceFilterFields)byId(id).addEventListener('change',()=>{
  if(!invoiceFilterDialog.open)loadCardInvoiceStatement();
});
invoiceFilterDialog.querySelector('form').addEventListener('submit',()=>{
  clearTimeout(cardSearchTimer);
  invoiceFilterDraft=null;
  loadCardInvoiceStatement();
});
invoiceFilterDialog.addEventListener('close',()=>{
  if(invoiceFilterDialog.open||!invoiceFilterDraft)return;
  restoreFinanceValues(invoiceFilterDraft,invoiceFilterFields);
  invoiceFilterDraft=null;
});
byId('card-statement-clear').addEventListener('click',()=>{
  clearTimeout(cardSearchTimer);
  byId('card-statement-search').value='';
  byId('card-statement-state').value='';
  byId('card-statement-order').value='asc';
  byId('card-statement-flow').value='0';
  invoiceFilterDraft=invoiceFilterDialog.open?readInvoiceFilters():null;
  loadCardInvoiceStatement();
});

byId('invoice-show-future').addEventListener('click',()=>{
  const details=byId('card-future-commitments');
  details.open=true;
  details.querySelector('summary').focus();
});

let cardClosingQuote=null,cardClosingContext=null;
const cardClosingForm=byId('card-closing-form');
const cardClosingDialog=byId('card-closing-dialog');
function showClosingTotals(invoice) {
  for (const field of byId('card-closing-totals').querySelectorAll('[data-closing-total]')) {
    signed(invoice[field.dataset.closingTotal], field);
  }
}
function openCardClosing(card,invoice) {
  const form=cardClosingForm;
  cardClosingContext={owner:workspace,session:accessGeneration,card:byId('card-select').value};
  form.reset();
  form.elements.card_id.value=card.id;
  form.elements.invoice_due.value=invoice.due;
  form.elements.state.value=invoice.closed?'open':'closed';
  form.elements.reason.value=invoice.closed?'Revisar fatura':'Fatura conferida com o banco';
  form.elements.source_id.replaceChildren(new Option('Selecione a conta',''),
    ...bankAccounts.map(account=>new Option(account.name,account.id)));
  if(bankAccounts.some(account=>account.id===card.payment_account_id)) {
    form.elements.source_id.value=String(card.payment_account_id);
  }
  form.elements.day.value=invoice.due;
  form.elements.amount.value=(Math.max(0,invoice.remaining_cents)/100).toFixed(2).replace('.',',');
  form.elements.payment_mode.querySelector('[value="planned"]').disabled=Boolean(invoice.payment_plan);
  if(invoice.payment_plan){
    const plan=invoice.payment_plan;
    form.elements.source_id.value=String(plan.source_id);
    form.elements.day.value=plan.day;
    form.elements.amount.value=(Math.min(invoice.remaining_cents,plan.cents)/100).toFixed(2).replace('.',',');
  }
  byId('closing-payment-mode').hidden=invoice.closed||invoice.remaining_cents<=0||!bankAccounts.length;
  byId('card-closing-description').textContent=card.name+' · Vencimento '+invoice.due.split('-').reverse().join('/');
  showClosingTotals(invoice);
  form.querySelector('.form-error').hidden=true;
  resetCardClosingPreview();
  cardClosingDialog.showModal();
}
function resetCardClosingPreview() {
  cardClosingQuote=null;
  const fields=byId('closing-payment-fields');
  fields.disabled=cardClosingForm.elements.payment_mode.value==='none';
  fields.hidden=fields.disabled;
  byId('card-closing-impact').hidden=true;
  cardClosingForm.querySelector('.primary').textContent='Conferir fatura';
}
cardClosingForm.addEventListener('input',resetCardClosingPreview);
cardClosingDialog.addEventListener('close',()=>{
  if(cardClosingDialog.open)return;
  cardClosingContext=null;
  resetCardClosingPreview();
});
bindSubmit(cardClosingForm,async (data,restoreControls)=>{
  const context=cardClosingContext;
  if(!context)return;
  const sameCard=()=>workspace===context.owner&&accessGeneration===context.session&&byId('card-select').value===context.card;
  const current=()=>cardClosingDialog.open&&cardClosingContext===context&&sameCard();
  const payload={card_id:Number(data.card_id),invoice_due:data.invoice_due,state:data.state,reason:data.reason};
  if(data.payment_mode!=='none') {
    payload.payment_mode=data.payment_mode;
    payload.payment={source_id:Number(data.source_id),day:data.day,amount:data.amount};
  }
  if(!cardClosingQuote) {
    const quote=await readDialogPreview(cardClosingDialog,current,restoreControls,signal=>
      api(`/api/workspaces/${context.owner}/card-invoice-close-preview`,{...payload,request_key:crypto.randomUUID()},signal));
    if(!quote)return;
    cardClosingQuote=quote;
    showClosingTotals(cardClosingQuote.invoice);
    const output=byId('card-closing-impact');
    output.replaceChildren(cardClosingQuote.note);
    if(cardClosingQuote.payment) {
      const amount=document.createElement('strong');
      signed(cardClosingQuote.payment.remaining_after_cents,amount);
      output.append(' Saldo em aberto após o pagamento: ',amount,'.');
    }
    output.hidden=false;
    cardClosingForm.querySelector('.primary').textContent=data.state==='closed'?'Confirmar fechamento':'Confirmar reabertura';
    return;
  }
  try {
    await saveCommand(cardClosingForm,'card-invoice-close',{...payload,expected_signature:cardClosingQuote.signature});
  } catch(error) {
    if(!current())return;
    if(error.status===400) resetCardClosingPreview();
    throw error;
  }
  if(!sameCard())return;
  if(current())cardClosingDialog.close();
  const message=payload.payment_mode==='planned'?'Fatura fechada e pagamento previsto.':
    payload.payment?'Fatura fechada e pagamento registrado.':'Fatura fechada.';
  status(data.state==='open'?'Fatura reaberta.':message);
  if(payload.payment) await loadLists();
  if(sameCard())await loadCardDetails();
});

let editingCardMembers=[], memberDialogContext=null;
const memberForm=byId('card-member-form');
const memberDialog=byId('card-members-dialog');
const profileMemberEditor=byId('card-profile-member-editor');
function memberDialogCurrent(context){
  return context && context===memberDialogContext
    && (context.inline ? cardProfileDialog.open&&!profileMemberEditor.hidden : memberDialog.open)
    && context.owner===workspace && context.generation===accessGeneration;
}
function closeProfileMemberEditor() {
  if (profileMemberEditor.hidden) return;
  const focus=memberDialogContext?.previousFocus;
  memberDialogContext=null;
  memberDialog.append(memberForm);
  profileMemberEditor.hidden=true;
  cardProfileForm.hidden=false;
  if (cardProfileDialog.open) {
    focus?.focus();
    refreshCardProfileMembers();
  }
}
profileMemberEditor.addEventListener('click',event=>{
  if (!event.target.closest('.cancel,.close-dialog')) return;
  event.stopPropagation();
  closeProfileMemberEditor();
},true);
cardProfileDialog.addEventListener('close',closeProfileMemberEditor);
cardProfileDialog.addEventListener('cancel',event=>{
  if (profileMemberEditor.hidden) return;
  event.preventDefault();
  if (!memberForm.querySelector('.primary').disabled) closeProfileMemberEditor();
});
function fillMemberHolders(memberId, holderId){
  const menu=memberForm.elements.holder_id;
  menu.replaceChildren(new Option('Não vincular',''), ...editingCardMembers
    .filter(member=>member.kind!=='virtual'&&member.active&&member.id!==memberId)
    .map(member=>new Option(member.name,member.id)));
  menu.value=holderId??'';
}
function fillCardMember(member=null){
 const f=memberForm;f.elements.member_id.value=member?.id??'';f.elements.expected_revision.value=member?.revision??0;f.elements.name.value=member?.name??'';f.elements.kind.value=member?.kind??'dependent';f.elements.active.checked=member?!!member.active:true;
 fillMemberHolders(member?.id,member?.holder_id);f.querySelector('.form-error').hidden=true;
}
function showCardMemberPicker(context,editing=false,member=null){
 const picker=Boolean(context.choose);
 memberDialog.classList.toggle('member-picker',picker);
 const choosing=picker&&!editing;
 byId('card-member-list').hidden=picker&&editing;
 byId('card-member-new').hidden=picker&&editing;
 byId('card-member-note').hidden=picker;
 byId('card-member-fields').hidden=choosing;
 byId('card-member-back').hidden=!picker;
 byId('card-member-close').hidden=picker;
 memberForm.querySelector('.primary').hidden=choosing;
 byId('card-members-title').textContent=picker&&editing?(member?'Editar portador':'Novo portador'):'Titular, dependentes e virtuais';
}
function chooseCardMember(context, member) {
 if(!memberDialogCurrent(context)||!member?.active)return;
 context.choose(member,editingCardMembers);
 memberDialog.close();
 context.previousFocus?.focus();
}
async function loadCardMembers(context){
 const request=++context.request;
 const members=await api(`/api/workspaces/${context.owner}/card-members/${context.cardId}`);
 if(!memberDialogCurrent(context)||request!==context.request)return;
 editingCardMembers=members;
 const fields=memberForm.elements;
 fillMemberHolders(Number(fields.member_id.value),fields.holder_id.value);
 const list=byId('card-member-list');list.replaceChildren();
 for(const member of editingCardMembers){
  const row=document.createElement('li');row.className='catalog-item';
  const text=document.createElement('span');
  text.textContent=member.name+' · '+({main:'Titular',dependent:'Dependente',virtual:'Virtual'}[member.kind])+(member.active?'':' · Inativo');
  const edit=document.createElement('button');
  edit.type='button';edit.className='icon';edit.textContent='✎';edit.setAttribute('aria-label','Editar portador '+member.name);
  edit.addEventListener('click',()=>editCardMemberInDialog(member));
  row.append(text);
  if(context.choose){
   const actions=document.createElement('span');actions.className='card-member-actions';
   if(member.active){
    const use=document.createElement('button');use.type='button';use.textContent='Usar';use.setAttribute('aria-label','Usar '+member.name);
    use.addEventListener('click',()=>chooseCardMember(context,member));actions.append(use);
   }
   actions.append(edit);row.append(actions);
  }else row.append(edit);
  list.append(row);
 }
}
async function openCardMembers(cid, member=null, inline=false,choose=null,knownMembers=null){
 const context={owner:workspace,cardId:cid,generation:accessGeneration,request:0,inline,choose,previousFocus:document.activeElement};
 memberDialogContext=context;editingCardMembers=knownMembers??[];
 byId('card-member-list').replaceChildren();
 memberForm.elements.card_id.value=cid;
 fillCardMember(member);
 showCardMemberPicker(context);
 if (inline) {
  profileMemberEditor.append(memberForm);
  cardProfileForm.hidden=true;
  profileMemberEditor.hidden=false;
  memberForm.elements.name.focus();
 } else memberDialog.showModal();
 if(knownMembers)return;
 try{await loadCardMembers(context);}
 catch(error){
  if(!memberDialogCurrent(context)||context.request!==1)return;
  const out=memberForm.querySelector('.form-error');out.textContent=error.message;out.hidden=false;
 }
}
memberDialog.addEventListener('close',()=>{ if (cardProfileDialog.open) refreshCardProfileMembers(); });
byId('manage-card-members').addEventListener('click',()=>{const cid=Number(byId('card-select').value);if(cid)openCardMembers(cid);});
function editCardMemberInDialog(member=null){
 const context=memberDialogContext;
 if(!memberDialogCurrent(context))return;
 fillCardMember(member);
 if(context.choose){showCardMemberPicker(context,true,member);memberForm.elements.name.focus();}
}
byId('card-member-new').addEventListener('click',()=>editCardMemberInDialog());
bindSubmit(memberForm,async data=>{
 const context=memberDialogContext;
 if(!memberDialogCurrent(context)||byId('card-member-fields').hidden)return;
 const cid=context.cardId;
 const saved=await saveCommand(memberForm,'card-member-save',{card_id:cid,member_id:data.member_id?Number(data.member_id):null,expected_revision:Number(data.expected_revision),name:data.name,kind:data.kind,holder_id:data.kind==='virtual'&&data.holder_id?Number(data.holder_id):null,active:!!data.active});
 if(!memberDialogCurrent(context))return;
 if(context.inline){
  closeProfileMemberEditor();
  await loadCards(String(cid));status('Portador atualizado.');
  return;
 }
 await loadCardMembers(context);
 if(!memberDialogCurrent(context))return;
 if(context.choose){
  const member=editingCardMembers.find(item=>item.id===saved.member_id);
  if(member?.active)chooseCardMember(context,member);
  else{showCardMemberPicker(context);fillCardMember();}
  return;
 }
 fillCardMember();
 await loadCards(String(cid));
 if(memberDialogCurrent(context))status('Portador atualizado.');
});

function syncCardRepetition(){
 const f=byId('purchase-form'),fixed=f.dataset.mode!=='edit'&&f.elements.repetition.value==='fixed',parcelled=f.elements.repetition.value==='installment';
 byId('card-recurrence-fields').hidden=!fixed;byId('purchase-installments').hidden=!parcelled;byId('card-amount-mode-field').hidden=!parcelled;f.elements.amount_mode.disabled=!parcelled;
 for(const label of f.querySelectorAll('.card-installment-field')){label.hidden=!parcelled;label.querySelector('input').disabled=!parcelled;}
 const invoice=f.querySelector('.card-purchase-invoice-field');invoice.hidden=fixed;f.elements.invoice_month.disabled=fixed;
 for(const name of ['frequency','interval','end_mode'])f.elements[name].disabled=!fixed;
 const endless=fixed&&f.elements.end_mode.value==='endless';f.elements.count.disabled=!fixed||endless;byId('card-recurrence-count-field').hidden=endless;byId('card-recurrence-note').textContent=endless?'Série sem término. Apenas a primeira pode começar realizada. Consultar não cria compras; as futuras são projetadas no período.':'Valor por ocorrência. Apenas a primeira pode começar realizada; as demais são previstas normais até a quantidade informada.';
 syncPurchaseAmountLabel();
 if(f.dataset.mode==='edit')clearCardPurchaseEdit();
 else if(f.dataset.mode==='new')clearPurchasePreview();
}
byId('purchase-form').elements.repetition.addEventListener('change',syncCardRepetition);
byId('purchase-form').elements.repetition.addEventListener('change',suggestPurchaseInvoice);
byId('purchase-form').elements.end_mode.addEventListener('change',syncCardRepetition);

const cardConferenceDialog=byId('card-conference-dialog');
const cardConferenceForm=byId('card-conference-form');
let cardConferenceContext=null;
function openCardConference(purchase) {
  const entry = purchase.entry;
  const form=cardConferenceForm;
  cardConferenceContext={owner:workspace,generation:accessGeneration};
  const undo = entry.state === 3;
  form.reset();
  form.elements.purchase_id.value = purchase.id;
  form.elements.expected_revision.value = entry.revision;
  form.elements.reconciled.value = String(!undo);
  form.elements.day.value = entry.expected_day || entry.realized_day || purchase.purchased || '';
  form.elements.day.disabled = undo;
  form.elements.reason.value = undo ? 'Revisar conferência anterior' : 'Compra conferida na fatura';
  byId('card-conference-description').textContent = entry.description;
  form.querySelector('.primary').textContent = undo ? 'Desfazer conciliação' : 'Confirmar conferência';
  form.querySelector('.form-error').hidden = true;
  cardConferenceDialog.showModal();
}

cardConferenceDialog.addEventListener('close',()=>{
  if(cardConferenceDialog.open)return;
  cardConferenceContext=null;
  cardConferenceForm.reset();
  byId('card-conference-description').textContent='';
});
bindSubmit(cardConferenceForm, async data => {
  const context=cardConferenceContext;
  if(!context)return;
  const sameSession=()=>workspace===context.owner&&accessGeneration===context.generation;
  await saveCommand(cardConferenceForm, 'card-conference', {
    purchase_id: Number(data.purchase_id),
    expected_revision: Number(data.expected_revision),
    reconciled: data.reconciled === 'true',
    day: data.day || null,
    reason: data.reason
  });
  if(!sameSession())return;
  if(cardConferenceContext===context)cardConferenceDialog.close();
  if(!cardConferenceDialog.open)status('Conferência atualizada; realização preservada.');
  await loadCardDetails();
});

const futureCardDetails=byId('card-future-commitments');
const futureCardVisible=()=>futureCardDetails.open&&byId('invoice-options').open;
for(const details of [futureCardDetails,byId('invoice-options')]){
  details.addEventListener('toggle',()=>{if(futureCardVisible())void renderFutureCardCommitments();});
}
async function renderFutureCardCommitments(){
  if(!futureCardVisible())return;
  const list=byId('card-future-list'),note=byId('card-future-note');
  const owner=workspace,month=byId('card-invoice-month').value,card=byId('card-select').value;
  const report=futureCardReport;
  list.replaceChildren();
  if(!owner||!month||String(report?.card_id)!==card){note.textContent='';return;}
  if(futureCardProjection?.report!==report||futureCardProjection?.month!==month){
    futureCardProjection={report,month,promise:api(`/api/workspaces/${owner}/card-invoices/${card}?after_month=${month}`)};
  }
  const pending=futureCardProjection;
  const current=()=>workspace===owner&&futureCardReport===report&&futureCardProjection===pending&&
    byId('card-invoice-month').value===month&&futureCardVisible();
  note.textContent='Carregando compromissos futuros…';
  let projection;
  try{projection=await pending.promise;}
  catch(error){
    const visible=current();
    if(futureCardProjection===pending)futureCardProjection=null;
    if(visible)note.textContent=error.message;
    return;
  }
  if(!current())return;
  list.replaceChildren();
  note.textContent=projection.invoices.length?'Valores conhecidos, sem estimar juros ou novas compras. Confirmado a pagar e previsto são mostrados separadamente.':'Nenhum compromisso futuro registrado após este mês.';
  for(const row of projection.invoices){
    const item=document.createElement('li'),date=document.createElement('button');
    date.type='button';
    date.className='description-link';
    date.textContent=row.due.split('-').reverse().join('/');
    date.setAttribute('aria-label','Abrir fatura '+date.textContent);
    date.addEventListener('click',()=>selectInvoiceMonth(row.due.slice(0,7)));
    item.append(date,' · Confirmado: ');
    const confirmed=document.createElement('span'),planned=document.createElement('span');
    signed(-row.remaining_cents,confirmed);
    signed(-row.planned_cents,planned);
    item.append(confirmed,' · Previsto: ',planned);
    list.append(item);
  }
  if(projection.count>12)note.append(' Mostradas as próximas 12 de '+projection.count+' faturas. As demais permanecem acessíveis pelo mês e pelo histórico.');
}


// Retoma apenas a sessão válida existente no cookie HttpOnly/Secure. Não guarda senha/token.
document.addEventListener('DOMContentLoaded',async()=>{
  if(accessGeneration)return;
  if(startTemporaryOwnerEntry())return;
  const generation=accessGeneration;
  // 1.0088 r30: a página de abertura leva a /entrar#criar-conta para abrir direto o cadastro.
  const wantsSignup=location.hash==='#criar-conta';
  try{
    const result=await retryWorkspaceRead(()=>api('/api/beta/session'),generation);
    if(generation!==accessGeneration||workspace)return;
    await enterWorkspace(result,{resume:true});
  }catch(error){
    if(generation!==accessGeneration)return;
    if(error.status===401){
      if(workspace)resetSession();
      else {clearFinanceLocation();setMode(wantsSignup?'register':'login');show('access');}
      status();
    }else{
      const reference=error.reference?(' Referência: '+error.reference+'.'):'';
      status('Não foi possível confirmar a sessão agora. Atualize a página para tentar novamente.'+reference);
    }
  }
},{once:true});

// Reaproveita a máscara da versão local. Dados das APIs continuam explícitos.
const moneyInputs=new WeakSet();
function attachMoneyInputs(root){
  const selector='input[inputmode="decimal"]';
  const inputs=root.matches?.(selector)?[root]:root.querySelectorAll(selector);
  for(const input of inputs){
    if(moneyInputs.has(input)||input.id==='correction-valor'||input.hasAttribute('data-investment-decimal'))continue;
    moneyInputs.add(input);input.placeholder='0,00';
    const negative=input.name==='initial_balance'||input.closest('form')?.id==='account-form'||
      (input.name==='net_cents'&&input.form?.id==='manual-note-form');
    MoneyInput.attach(input,negative);
  }
}
attachMoneyInputs(document);

const movementClipboardForms = new Set([
  'entry-form', 'purchase-form', 'import-correction-form',
  'card-realization-form', 'card-conference-form', 'card-refund-form', 'invoice-refund-form',
  'payment-form', 'ledger-reversal-form', 'bulk-ledger-state-form', 'delete-entry-form',
]);
function clipboardStatus(form,message) {
  let output=form.querySelector('.movement-clipboard-status');
  if(!output&&!message)return;
  if(!output){
    output=document.createElement('p');
    output.className='movement-clipboard-status panel-note';
    output.setAttribute('role','status');
    form.prepend(output);
  }
  output.textContent=message;
  output.hidden=!message;
}
function choosePastedOption(select,value) {
  const normalized=String(value).trim().toLocaleLowerCase('pt-BR');
  if(!normalized)return;
  const options=[...select.options].filter(option=>!option.disabled&&!option.closest('optgroup[disabled]'));
  const labels=options.filter(option=>option.label.trim().toLocaleLowerCase('pt-BR')===normalized);
  const matches=labels.length?labels:options.filter(option=>option.value&&option.value.toLocaleLowerCase('pt-BR')===normalized);
  if(matches.length!==1){
    clipboardStatus(select.form,'202 - O texto copiado deve corresponder a uma única opção deste campo.');
    return;
  }
  clipboardStatus(select.form,'');
  select.value=matches[0].value;
  select.dispatchEvent(new Event('input',{bubbles:true}));
  select.dispatchEvent(new Event('change',{bubbles:true}));
}
function isMovementSelect(element) {
  return element instanceof HTMLSelectElement&&!element.disabled&&movementClipboardForms.has(element.form?.id);
}
document.addEventListener('paste',event=>{
  if(!isMovementSelect(event.target))return;
  const value=event.clipboardData?.getData('text/plain');
  if(!value)return;
  event.preventDefault();
  choosePastedOption(event.target,value);
});
document.addEventListener('keydown',async event=>{
  const select=event.target;
  if(!isMovementSelect(select)||!(event.ctrlKey||event.metaKey)||event.altKey||event.shiftKey||event.defaultPrevented)return;
  const shortcut=event.key.toLowerCase();
  if(shortcut!=='c'&&shortcut!=='v')return;
  if(!navigator.clipboard||(shortcut==='c'?!navigator.clipboard.writeText:!navigator.clipboard.readText))return;
  event.preventDefault();
  const owner=workspace;
  try{
    if(shortcut==='c'){
      await navigator.clipboard.writeText(select.selectedOptions[0]?.label||'');
      if(select.isConnected)clipboardStatus(select.form,'');
    }else{
      const value=await navigator.clipboard.readText();
      if(owner===workspace&&select.isConnected&&document.activeElement===select)choosePastedOption(select,value);
    }
  }catch{
    if(owner===workspace&&select.isConnected){
      clipboardStatus(select.form,'202 - O navegador bloqueou o acesso à área de transferência. Confira a permissão do site ou escolha a opção na lista.');
    }
  }
});
new MutationObserver(changes=>{
  for(const change of changes)for(const node of change.addedNodes){
    if(node.nodeType===1 && node.isConnected && (node.childElementCount || node.localName==='input'))attachMoneyInputs(node);
  }
}).observe(document.body,{childList:true,subtree:true});

byId('catalog-dialog').addEventListener('close',()=>{cardCatalogContext=null;});
attachPasswordStrength(byId('password'));
attachPasswordStrength(byId('profile-password-form').elements.new_password);
attachPasswordStrength(byId('recovery-password-form').elements.password);
setMode('login');

// Somente interação humana renova a sessão.
async function sessionActivity(event) {
  if (!event.isTrusted || !workspace || document.visibilityState !== 'visible' || event.target?.closest?.('#logout')) return;
  if (sessionActivityState?.generation !== accessGeneration || sessionActivityState?.owner !== workspace) {
    sessionActivityState = {generation:accessGeneration, owner:workspace, nextAttempt:0, pending:false};
  }
  const activity = sessionActivityState;
  const now = performance.now();
  if (activity.pending || now < activity.nextAttempt) return;
  activity.pending = true;
  activity.nextAttempt = now + 60000;
  try {
    await api('/api/beta/activity', {});
  } catch (error) {
    if (sessionActivityState !== activity || accessGeneration !== activity.generation || workspace !== activity.owner) return;
    if (error.status === 401) {
      accessGeneration++;
      resetSession();
      status('Sua sessão foi encerrada. Entre novamente.');
    } else if (error.network || [502, 503, 504].includes(error.status)) {
      activity.nextAttempt = performance.now() + 5000;
    }
  } finally {
    activity.pending = false;
  }
}
for(const event of ['pointerdown','keydown','input','wheel','touchstart'])document.addEventListener(event,sessionActivity,{passive:true});


// Catálogo já carregado: busca local, sem requisições por tecla.
function attachContactPicker(form,addButtonId,category=false,inline=false){
 const payment=category==='payment';category=category===true;
 const field=payment?'payment_method_id':category?'category_id':'contact_id',noun=payment?'forma de pagamento ou recebimento':category?'categoria':'contato',plural=payment?'formas de pagamento ou recebimento':category?'categorias':'contatos',key=payment?'payment':category?'category':'contact';
 const select=form.elements[field],add=byId(addButtonId);if(!select||select.contactPicker)return;
 const label=select.closest('label'),container=label.parentElement;container.classList.add('contact-picker');
 const input=document.createElement('input'),list=document.createElement('datalist');input.id=form.id+'-'+key+'-search';input.className='contact-search';input.type='text';input.maxLength=category?300:120;input.autocomplete='off';input.placeholder='Digite para buscar '+(payment?'uma forma':category?'uma categoria':'um contato');
 list.id=form.id+'-'+key+'-options';input.setAttribute('list',list.id);label.htmlFor=input.id;label.insertBefore(input,select);label.append(list);
 select.id=select.id||form.id+'-'+key+'-id';select.hidden=true;select.tabIndex=-1;select.setAttribute('aria-hidden','true');select.setAttribute('aria-label','Lista completa de '+plural);if(!inline){label.after(select);select.style.gridColumn='1 / -1';select.style.gridRow='2';}label.style.gridColumn='1';add.style.gridColumn='2';add.style.gridRow='1';
 const toggle=document.createElement('button');toggle.type='button';toggle.className='contact-list-toggle';toggle.textContent='Lista completa';toggle.setAttribute('aria-controls',select.id);toggle.setAttribute('aria-expanded','false');container.append(toggle);toggle.hidden=inline;
 const offer=document.createElement('div'),hint=document.createElement('span'),create=document.createElement('button');offer.className='contact-create-offer';offer.hidden=true;hint.textContent='Contato não encontrado. Deseja adicioná-lo?';create.type='button';create.className='subtle';create.textContent='Adicionar contato';offer.append(hint,create);container.append(offer);
 let options=[],index=new Map(),foldedIndex=new Map(),dirty=false,lastID='',ownError=false;
 const exact=value=>value.trim().normalize('NFC').toLocaleLowerCase('pt-BR');
 const fold=value=>exact(value).normalize('NFD').replace(/\p{M}/gu,'').replace(/\s+/g,' ');
 function matches(value){return index.get(exact(value))||(!category?foldedIndex.get(fold(value)):null)||[];}
 function suggestions(){const query=fold(input.value);let count=0;list.replaceChildren();for(const row of options){if(!query||row.fold.includes(query)){list.append(new Option(row.name,row.name));if(++count===20)break;}}return count;}
 function offerChoice(blur=false){const value=input.value.trim(),found=matches(value);offer.hidden=!value||found.length!==0||(!blur&&list.options.length>0);if(found.length>1){hint.textContent='Há '+plural+' com esse nome. Escolha na lista completa.';offer.hidden=false;create.hidden=true;}else{hint.textContent=payment?'Forma não encontrada. Deseja adicioná-la?':category?'Categoria não encontrada. Deseja adicioná-la?':'Contato não encontrado. Deseja adicioná-lo?';create.textContent='Adicionar '+noun;create.hidden=false;}}
 function enabled(){input.disabled=select.disabled;toggle.disabled=select.disabled;create.disabled=select.disabled;}
 function sync(force=false){
   if(force||!dirty||select.value!==lastID){input.value=select.value?select.selectedOptions[0]?.textContent||'':'';dirty=false;}
   lastID=select.value;enabled();suggestions();offerChoice();
 }
 function rebuild(){
   options=[...select.options].filter(option=>option.value).map(option=>({id:option.value,name:option.textContent,fold:fold(option.textContent)}));
   index=new Map();foldedIndex=new Map();
   for(const row of options){
     const key=exact(row.name);
     if(!index.has(key))index.set(key,[]);
     index.get(key).push(row);
     if(!foldedIndex.has(row.fold))foldedIndex.set(row.fold,[]);
     foldedIndex.get(row.fold).push(row);
   }
   if(dirty&&!select.value){
     const found=matches(input.value);
     if(found.length===1){select.value=found[0].id;dirty=false;}
   }
   sync();
 }
 function typed(){const prior=select.value,found=matches(input.value);select.value=found.length===1?found[0].id:'';dirty=found.length!==1&&Boolean(input.value.trim());lastID=select.value;suggestions();offerChoice();if(ownError&&!dirty){const output=form.querySelector('.form-error,[data-picker-error]');if(output)output.hidden=true;ownError=false;}if(category&&prior!==select.value&&!dirty)select.dispatchEvent(new Event('change',{bubbles:true}));}
 input.addEventListener('input',typed);input.addEventListener('change',()=>{typed();if(select.value)sync(true);offerChoice(true);});input.addEventListener('blur',()=>{if(select.value)sync(true);offerChoice(true);});
 select.addEventListener('change',()=>sync(true));toggle.addEventListener('click',()=>{select.hidden=!select.hidden;select.setAttribute('aria-hidden',String(select.hidden));select.tabIndex=select.hidden?-1:0;toggle.textContent=select.hidden?'Lista completa':'Ocultar lista';toggle.setAttribute('aria-expanded',String(!select.hidden));if(!select.hidden)select.focus();});
 create.addEventListener('click',()=>add.click());const picker={sync:()=>sync(true),draftName:()=>!select.value&&matches(input.value).length===0?input.value.trim():''};select.contactPicker=picker;add.contactPicker=picker;
 form.addEventListener('submit',event=>{if(select.disabled||inline&&select.closest('.rule-field-row')?.hidden||!input.value.trim()||select.value)return;event.preventDefault();event.stopImmediatePropagation();const output=form.querySelector('.form-error,[data-picker-error]');if(output){output.textContent='Escolha '+(payment?'uma forma de pagamento ou recebimento':category?'uma categoria':'um contato')+' da lista, adicione o novo nome ou limpe o campo para salvar sem '+noun+'.';output.hidden=false;ownError=true;}offerChoice(true);input.focus();},{capture:true});
 form.addEventListener('reset',()=>{dirty=false;input.value='';ownError=false;queueMicrotask(()=>sync(true));});
 new MutationObserver(records=>{if(records.some(r=>r.type==='childList'))rebuild();else enabled();}).observe(select,{childList:true,subtree:true,attributes:true,attributeFilter:['disabled']});
 window.addEventListener('terakron:workspace',()=>{options=[];index.clear();foldedIndex.clear();dirty=false;lastID='';input.value='';list.replaceChildren();offer.hidden=true;select.replaceChildren(new Option('Sem '+noun,''));});rebuild();
}
for(const [form,button] of [['entry-form','entry-add-contact'],['purchase-form','purchase-add-contact']])attachContactPicker(byId(form),button);
for(const [form,button] of [['entry-form','entry-add-category'],['purchase-form','purchase-add-category']])attachContactPicker(byId(form),button,true);

function attachEntryClassificationHistory(form,scope){
  const fields=form.elements,dialog=form.closest('dialog'),description=fields.description;
  const card=scope==='card';
  const list=document.createElement('div');
  list.className='entry-history-suggestions';list.hidden=true;
  list.setAttribute('role','group');list.setAttribute('aria-label','Sugestões do histórico');
  description.closest(card?'.purchase-row':'label').after(list);
  const touched=new Set();
  const classificationKeys=['category_id','contact_id'];
  const labels={category_id:'category',contact_id:'contact'};
  let lookup=null,rendered='';
  const clear=()=>{lookup=null;rendered='';touched.clear();list.hidden=true;list.replaceChildren();};
  const available=(key,id)=>id!=null&&!fields[key].value&&!touched.has(key)&&
    !fields[key].contactPicker?.draftName()&&[...fields[key].options].some(option=>option.value===String(id));
  function render(){
    const owner=workspace,session=accessGeneration,history=window.EntryHistory;
    const kind=card?'expense':fields.kind.value;
    const cardId=card?cardCatalog.get(fields.card_id.value)?.id:null;
    if(lookup&&lookup.cardId!==cardId)lookup=null;
    const enabled=Boolean(owner&&history&&dialog.open&&(!card||cardId&&form.dataset.mode!=='import')&&
      ['income','expense'].includes(kind)&&history.text(description.value).length>=2&&
      classificationKeys.some(key=>!fields[key].value&&!touched.has(key)&&!fields[key].contactPicker?.draftName()));
    if(enabled&&!lookup){
      const current=lookup={rows:[],retryAfter:0,cardId};
      const route=`/api/workspaces/${owner}/import-history${card?'?scope=card&card_id='+cardId:''}`;
      void api(route).then(rows=>{
        if(lookup!==current||workspace!==owner||accessGeneration!==session)return;
        current.rows=rows;
        render();
      },()=>{
        if(lookup===current)current.retryAfter=performance.now()+1000;
      });
    }
    const rows=enabled?lookup?.rows??[]:[];
    const choices=[],seen=new Set();
    if(rows.length){
      for(const row of history.profiles(rows,description.value,kind,rows.length,false,true)){
        const category=classifications?.categories.find(item=>item.id===row.category_id&&categorySupports(item,kind)&&!item.unavailable&&!item.archived);
        const contact=classifications?.contacts.find(item=>item.id===row.contact_id&&!item.archived);
        if(!available('category_id',category?.id)&&!available('contact_id',contact?.id))continue;
        const title=[category?.label,contact?.name].filter(Boolean).join(' · ');
        if(seen.has(title))continue;
        seen.add(title);
        choices.push({title,category_id:category?.id,contact_id:contact?.id});
        if(choices.length===3)break;
      }
    }
    const signature=JSON.stringify(choices);
    if(signature===rendered)return;
    rendered=signature;list.replaceChildren();list.hidden=!choices.length;
    if(!choices.length)return;
    const label=document.createElement('small');label.textContent='Sugestões do histórico';list.append(label);
    for(const choice of choices){
      const button=document.createElement('button');button.type='button';button.textContent=choice.title;
      button.onclick=()=>{
        if(workspace!==owner||accessGeneration!==session||!dialog.open)return;
        for(const key of classificationKeys){
          if(!available(key,choice[key]))continue;
          fields[key].value=String(choice[key]);
          fields[key].dispatchEvent(new Event('change',{bubbles:true}));
        }
        render();description.focus();
      };
      list.append(button);
    }
  }
  description.addEventListener('input',()=>{
    if(lookup?.retryAfter&&performance.now()>=lookup.retryAfter)lookup=null;
    render();
  });
  fields.kind?.addEventListener('change',render);
  for(const key of classificationKeys){
    const input=byId(`${form.id}-${labels[key]}-search`);
    for(const [field,event] of [[input,'input'],[fields[key],'change']])field.addEventListener(event,change=>{
      if(change.isTrusted)touched.add(key);
      render();
    });
  }
  form.addEventListener('reset',clear);
  dialog.addEventListener('close',clear);
  window.addEventListener('terakron:workspace',clear);
}
attachEntryClassificationHistory(byId('entry-form'),'ledger');
attachEntryClassificationHistory(byId('purchase-form'),'card');

function applyEntryTemplate(form,scope,model){
  const fields=model.fields,day=scope==='ledger'?defaultEntryDate('ledger'):defaultEntryDate('card');
  const missing=[];
  const remember=form.elements.remember_template?.checked;
  form.reset();
  if(form.elements.remember_template)form.elements.remember_template.checked=Boolean(remember);
  const error=form.querySelector('.form-error');if(error)error.hidden=true;
  const set=(name,value)=>{const field=form.elements[name];if(field&&!field.disabled&&value!==undefined&&value!==null){field.value=String(value);if(field.tagName==='SELECT'&&String(value)!==''&&field.value!==String(value))missing.push(({account_id:'Conta',destination_id:'Conta de destino',category_id:'Categoria',contact_id:'Contato',payment_method_id:'Meio de pagamento',member_id:'Portador'})[name]||name);}};
  if(scope==='ledger'){
    set('kind',fields.kind);set('account_id',fields.account_id);set('status',fields.status);renderClassifications();set('destination_id',fields.destination_id);
    form.elements.repeat.checked=Boolean(fields.repeat);renderRecurrence();
    for(const name of ['frequency','interval','count'])set(name,fields[name]);
    set('day',day);renderOccurrenceAction();
  }else{
    set('card_id',fields.card_id);set('repetition',fields.repetition||'single');set('end_mode',fields.repetition==='fixed'&&fields.count==null?'endless':'defined');syncCardRepetition();fillCardClassifications(form);
    for(const name of ['installments','first_installment','member_id','frequency','interval','count'])set(name,fields[name]);
    set('amount_mode','total');set('realize',(fields.realize??fields.state==='confirmed')?'confirmed':'planned');set('purchased',day);
    purchaseInvoiceManual=false;form.elements.invoice_month.value='';
  }
  set('description',model.description);set('amount',String(fields.amount??'').replace('.',','));
  for(const name of ['category_id','contact_id','payment_method_id']){set(name,fields[name]);form.elements[name]?.contactPicker?.sync();}
  if(scope==='card'){clearPurchasePreview();suggestPurchaseInvoice();}
  form.dispatchEvent(new Event('input',{bubbles:true}));
  return missing;
}
// 1.0088 r21: Novo lançamento sugere, ao digitar a descrição, modelos salvos e lançamentos frequentes/recentes do histórico.
function attachLedgerSuggestions(form){
  const fields=form.elements,description=fields.description,dialog=form.closest('dialog');
  const panel=document.createElement('div'),note=document.createElement('small');
  panel.className='entry-autocomplete';panel.id=form.id+'-autocomplete';panel.hidden=true;panel.setAttribute('role','listbox');panel.setAttribute('aria-label','Sugestões para a descrição');
  note.className='panel-note entry-autocomplete-note';note.setAttribute('role','status');
  description.closest('label').after(panel,note);
  // 1.0088 r37: preferência para ligar/desligar o preenchimento automático pelo histórico (por espaço, neste navegador).
  const prefLabel=document.createElement('label'),pref=document.createElement('input');
  prefLabel.className='check-row entry-autofill-pref';pref.type='checkbox';pref.setAttribute('aria-describedby',note.id||'');prefLabel.append(pref,' Preencher pelo histórico ao digitar');
  (form.querySelector('.actions')||form.lastElementChild).before(prefLabel);
  const prefKey=()=>'terakron.autofill.'+workspace;
  const autofillOn=()=>{try{return localStorage.getItem(prefKey())!=='off';}catch{return true;}};
  const syncPref=()=>{pref.checked=autofillOn();};
  pref.addEventListener('change',event=>{event.stopPropagation();try{localStorage.setItem(prefKey(),pref.checked?'on':'off');}catch{}});
  pref.addEventListener('input',event=>event.stopPropagation());
  dialog.addEventListener('toggle',syncPref);window.addEventListener('terakron:workspace',syncPref);syncPref();
  description.autocomplete='off';description.setAttribute('aria-controls',panel.id);description.setAttribute('aria-autocomplete','list');
  let timer=null,generation=0,items=[],active=-1,applying=false,applied=null,chosen=null,deleting=false,snapshot=null;
  const touched=new Set(),auto=new Set(),kindLabels={income:'Receita',expense:'Despesa',transfer:'Transferência'};
  const blocked=()=>Boolean(editingEntry||entryImportReview||!dialog.open);
  const hint='Enter ou Tab preenche com a sugestão; clique nela também preenche.';
  const hide=()=>{if(note.textContent===hint)note.textContent='';panel.hidden=true;panel.replaceChildren();items=[];active=-1;description.removeAttribute('aria-activedescendant');description.setAttribute('aria-expanded','false');};
  const clear=()=>{clearTimeout(timer);generation++;hide();note.textContent='';touched.clear();auto.clear();applied=null;chosen=null;snapshot=null;};
  const autoNames=['kind','account_id','category_id','contact_id','payment_method_id','amount'];
  function restoreAuto(){
    // 1.0088 r37: a descrição deixou de corresponder ao histórico; desfaz só o que foi preenchido automaticamente.
    if(!snapshot||!auto.size)return;
    if(auto.has('kind')){fields.kind.value=snapshot.kind;renderClassifications();}
    for(const name of autoNames)if(name!=='kind'&&auto.has(name)){fields[name].value=snapshot[name];fields[name].contactPicker?.sync?.();fields[name].dispatchEvent(new Event('change',{bubbles:true}));}
    auto.clear();snapshot=null;note.textContent='';form.dispatchEvent(new Event('input',{bubbles:true}));
  }
  const brDay=day=>{const m=/^(\d{4})-(\d{2})-(\d{2})/.exec(String(day||''));return m?`${m[3]}/${m[2]}/${m[1]}`:'';};
  const optionText=(name,id)=>id==null?'':[...fields[name].options].find(option=>option.value===String(id))?.textContent||'';
  const fieldOf=target=>target?.name&&fields[target.name]===target?target.name:target?.closest?.('label')?.querySelector('select[name]')?.name;
  form.addEventListener('input',event=>{if(event.isTrusted&&event.target!==description){const name=fieldOf(event.target);if(name){touched.add(name);auto.delete(name);}}},true);
  form.addEventListener('change',event=>{if(event.isTrusted&&event.target!==description){const name=fieldOf(event.target);if(name){touched.add(name);auto.delete(name);}}},true);
  function summary(item){
    const f=item.fields,parts=[];
    if(item.model)parts.push('Modelo');
    parts.push(kindLabels[f.kind]||'Lançamento',accountNames.get(f.account_id)||accountNames.get(Number(f.account_id))||'Conta indisponível');
    const category=classifications?.categories.find(row=>row.id===Number(f.category_id));if(category)parts.push(category.label);
    const contact=classifications?.contacts.find(row=>row.id===Number(f.contact_id));if(contact)parts.push(contact.name);
    const method=classifications?.methods.find(row=>row.id===Number(f.payment_method_id));if(method)parts.push(method.name);
    if(item.count)parts.push(item.count===1?'1 vez':item.count+' vezes');
    if(item.last_day)parts.push('último em '+brDay(item.last_day));
    return parts.join(' · ');
  }
  function render(){
    panel.replaceChildren();active=-1;description.removeAttribute('aria-activedescendant');
    if(!items.length){hide();return;}
    items.forEach((item,index)=>{
      const button=document.createElement('button');button.type='button';button.id=panel.id+'-'+index;button.setAttribute('role','option');button.tabIndex=-1;
      const title=document.createElement('strong');title.textContent=item.description;
      const amount=document.createElement('span');amount.className='entry-autocomplete-amount';
      if(item.amount_cents!=null){amount.textContent=money.format((item.fields.kind==='expense'?-1:1)*item.amount_cents/100);amount.classList.toggle('negative',item.fields.kind==='expense');}
      const detail=document.createElement('small');detail.textContent=summary(item);
      button.append(title,amount,detail);
      button.addEventListener('mousedown',event=>event.preventDefault());
      button.addEventListener('click',()=>choose(item));
      panel.append(button);
    });
    panel.hidden=false;description.setAttribute('aria-expanded','true');
    // 1.0088 r37: sugestão única já vem destacada; Enter ou Tab preenche os campos.
    if(items.length===1){move(1);note.textContent=hint;}
  }
  function move(step){
    if(panel.hidden||!items.length)return false;
    active=(active+step+items.length)%items.length;
    [...panel.children].forEach((button,index)=>button.setAttribute('aria-selected',String(index===active)));
    const current=panel.children[active];description.setAttribute('aria-activedescendant',current.id);current.scrollIntoView({block:'nearest'});
    return true;
  }
  function fillHistory(item){
    const f=item.fields,kept=[],names={kind:'Natureza',account_id:'Conta',category_id:'Categoria',contact_id:'Contato',payment_method_id:'Meio de pagamento',amount:'Valor'};
    const hasOption=(name,id)=>id!=null&&[...fields[name].options].some(option=>option.value===String(id));
    const free=name=>!touched.has(name)&&!fields[name].disabled&&!fields[name].contactPicker?.draftName?.();
    const keep=name=>{if(!kept.includes(names[name]))kept.push(names[name]);};
    const selectedSupports=kind=>{
      const category=!auto.has('category_id')&&classifications?.categories.find(row=>String(row.id)===fields.category_id.value);
      const method=!auto.has('payment_method_id')&&classifications?.methods.find(row=>String(row.id)===fields.payment_method_id.value);
      return(!category||categorySupports(category,kind))&&(!method||method.kinds.includes(kind));
    };
    if(f.kind&&fields.kind.value!==f.kind){
      if(!touched.has('kind')&&selectedSupports(f.kind)){for(const name of ['category_id','contact_id','payment_method_id'])if(auto.has(name)){fields[name].value='';fields[name].contactPicker?.sync();auto.delete(name);}fields.kind.value=f.kind;renderClassifications();auto.add('kind');}else keep('kind');
    }
    if(f.account_id!=null&&fields.account_id.value!==String(f.account_id)){
      if(free('account_id')&&hasOption('account_id',f.account_id)){fields.account_id.value=String(f.account_id);auto.add('account_id');}else if(touched.has('account_id'))keep('account_id');
    }
    for(const name of ['category_id','contact_id','payment_method_id']){
      const value=f[name];if(value==null||fields[name].value===String(value))continue;
      if(free(name)&&(!fields[name].value||auto.has(name))&&hasOption(name,value)){fields[name].value=String(value);auto.add(name);fields[name].contactPicker?.sync();fields[name].dispatchEvent(new Event('change',{bubbles:true}));}
      else if(!auto.has(name)&&(fields[name].value||touched.has(name)))keep(name);
    }
    if(item.amount_cents!=null){
      if((!fields.amount.value.trim()||auto.has('amount'))&&!touched.has('amount')){fields.amount.value=(item.amount_cents/100).toFixed(2).replace('.',',');auto.add('amount');}
      else keep('amount');
    }
    return kept;
  }
  function choose(item){
    if(!item||blocked())return;
    applying=true;
    try{
      if(item.model){
        const missing=applyEntryTemplate(form,'ledger',item.row);applied=item.row.id;touched.clear();auto.clear();
        note.textContent='Modelo aplicado. Confira os dados; todos os campos continuam editáveis.'+(missing.length?' Cadastros indisponíveis, escolha novamente: '+missing.join(', ')+'.':'');
      }else{
        description.value=item.description;
        const kept=fillHistory(item);
        form.dispatchEvent(new Event('input',{bubbles:true}));
        note.textContent='Preenchido com o último lançamento parecido; o valor é uma sugestão. Confira antes de salvar.'+(kept.length?' Mantido o que você informou: '+kept.join(', ')+'.':'');
      }
      chosen=description.value;
    }finally{applying=false;}
    hide();description.focus();
  }
  function search(){
    clearTimeout(timer);const current=++generation;hide();
    if(applying||blocked())return;
    const query=description.value.trim(),owner=workspace;
    if(chosen!==null&&description.value===chosen)return;
    chosen=null;note.textContent='';
    if(!owner||query.length<2)return;
    timer=setTimeout(async()=>{try{
      const response=await api(`/api/workspaces/${owner}/entry-templates?scope=ledger&q=${encodeURIComponent(query)}`);
      if(current!==generation||workspace!==owner||description.value.trim()!==query||blocked()||form.querySelector('.primary')?.disabled)return;
      const models=response.rows.map(row=>({model:true,row,description:row.description,fields:row.fields,
        amount_cents:row.fields.amount!=null&&row.fields.amount!==''?Math.round(Number(String(row.fields.amount).replace(',','.'))*100):null}));
      const key=item=>[item.description.toLocaleLowerCase('pt-BR'),item.fields.kind,String(item.fields.account_id)].join('|');
      const seen=new Set(models.map(key));
      const history=(response.history||[]).map(row=>({model:false,description:row.description,amount_cents:row.amount_cents,count:row.count,last_day:row.last_day,
        fields:{kind:row.kind,account_id:row.account_id,category_id:row.category_id,contact_id:row.contact_id,payment_method_id:row.payment_method_id}}))
        .filter(item=>accountNames.has(item.fields.account_id)||accountNames.has(String(item.fields.account_id)));
      items=[...models,...history.filter(item=>!seen.has(key(item)))].slice(0,8);
      const exact=models.filter(item=>item.description.toLocaleLowerCase('pt-BR')===query.toLocaleLowerCase('pt-BR'));
      if(exact.length===1&&!touched.size&&exact[0].row.id!==applied){choose(exact[0]);return;}
      const exactHistory=exact.length?[]:items.filter(item=>!item.model&&item.description.toLocaleLowerCase('pt-BR')===query.toLocaleLowerCase('pt-BR'));
      if(exactHistory.length===1&&!touched.size){choose(exactHistory[0]);return;}
      // 1.0088 r37: ao reconhecer um único lançamento do histórico, preenche os campos enquanto o usuário digita.
      const typed=description.value,single=items.length===1&&items[0].description.toLocaleLowerCase('pt-BR').startsWith(typed.toLocaleLowerCase('pt-BR'))?items[0]:null;
      if(single&&!deleting&&autofillOn()&&(!single.model||!touched.size)){
        if(!single.model&&!snapshot)snapshot=Object.fromEntries(autoNames.map(name=>[name,fields[name].value]));
        choose(single);
        if(document.activeElement===description&&description.value.length>typed.length)description.setSelectionRange(typed.length,description.value.length);
        return;
      }
      if(!single)restoreAuto();
      render();
    }catch(error){if(current===generation&&workspace===owner)note.textContent='Não foi possível consultar as sugestões. Você pode preencher normalmente.';}},200);
  }
  description.addEventListener('beforeinput',event=>{deleting=String(event.inputType||'').startsWith('delete');});
  description.addEventListener('input',search);
  description.addEventListener('keydown',event=>{
    if(event.key==='ArrowDown'&&move(1)||event.key==='ArrowUp'&&move(-1)){event.preventDefault();return;}
    if(event.key==='Enter'&&!panel.hidden&&active>=0){event.preventDefault();choose(items[active]);return;}
    if(event.key==='Tab'&&!event.shiftKey&&!panel.hidden&&active>=0){choose(items[active]);return;}
    if(event.key==='Escape'&&!panel.hidden){event.preventDefault();event.stopPropagation();hide();}
  });
  description.addEventListener('blur',()=>setTimeout(()=>{if(document.activeElement!==description&&!panel.contains(document.activeElement))hide();},150));
  // P_REGRAS_DESCRICAO_01 (11/12/2026): as Regras de preenchimento também valem no lançamento manual.
  // Só completa campos vazios ou ainda não mexidos; o que o usuário informou é mantido.
  let rulesCache=null;
  const ruleWords=value=>(String(value).normalize('NFD').replace(/\p{M}/gu,'').toLocaleLowerCase('pt-BR').match(/[\p{L}\p{N}]+/gu)||[]);
  async function applyRule(){
    if(blocked()||applying||chosen!==null&&description.value===chosen||!autofillOn())return;
    const owner=workspace,text=description.value.trim();if(!owner||text.length<2)return;
    try{
      if(!rulesCache||rulesCache.owner!==owner){const result=await api(`/api/workspaces/${owner}/imports/rules`,{});rulesCache={owner,rules:(result.rules||[]).filter(rule=>rule.active&&rule.action==='fill'&&!rule.card_decision)};}
      if(workspace!==owner||description.value.trim()!==text||blocked())return;
      const sequence=ruleWords(text);
      const found=rulesCache.rules.filter(rule=>{const pattern=ruleWords(rule.phrase);return pattern.length&&sequence.some((_,i)=>pattern.every((word,j)=>sequence[i+j]===word));});
      if(found.length!==1){if(found.length>1)note.textContent='Mais de uma regra de preenchimento corresponde a esta descrição; preencha os campos manualmente.';return;}
      const rule=found[0];applying=true;
      try{
        if(!snapshot)snapshot=Object.fromEntries(autoNames.map(name=>[name,fields[name].value]));
        const kept=fillHistory({fields:{kind:rule.kind||undefined,category_id:rule.category_id,contact_id:rule.contact_id,payment_method_id:rule.payment_method_id}});
        form.dispatchEvent(new Event('input',{bubbles:true}));
        note.textContent='Preenchido pela regra “'+rule.phrase+'”. Confira antes de salvar.'+(kept.length?' Mantido o que você informou: '+kept.join(', ')+'.':'');
        chosen=description.value;
      }finally{applying=false;}
    }catch{}
  }
  description.addEventListener('change',()=>{void applyRule();});
  dialog.addEventListener('close',()=>{rulesCache=null;});
  form.addEventListener('reset',()=>{clear();queueMicrotask(syncPref);});dialog.addEventListener('close',clear);window.addEventListener('terakron:workspace',clear);
}
function attachEntryTemplates(form,scope,search=true){
  if(scope==='ledger'){if(search)attachLedgerSuggestions(form);return;}
  const label=document.createElement('label'),remember=document.createElement('input');label.className='check-row';remember.type='checkbox';remember.name='remember_template';label.append(remember,' Salvar como modelo');
  form.querySelector(form.id==='purchase-form'?'#purchase-preview':'.actions').before(label);
  if(!search)return;
  const description=form.elements.description,list=document.createElement('datalist'),choices=document.createElement('select'),note=document.createElement('small');
  list.id=form.id+'-description-models';description.setAttribute('list',list.id);description.autocomplete='off';description.after(list,choices,note);choices.hidden=true;choices.setAttribute('aria-label','Escolher modelo de lançamento');note.className='panel-note';note.setAttribute('role','status');
  let timer=null,generation=0,rows=[],applying=false,applied=null,manualDraft=false;
  const clear=()=>{clearTimeout(timer);generation++;rows=[];list.replaceChildren();choices.hidden=true;choices.replaceChildren();note.textContent='';applied=null;manualDraft=false;};
  const apply=row=>{if(!row||applying||row.id===applied||scope==='ledger'&&editingEntry)return;applying=true;try{const missing=applyEntryTemplate(form,scope,row);applied=row.id;note.textContent='Modelo aplicado. Confira os dados; todos os campos continuam editáveis. A data segue a última usada e a fatura é recalculada.'+(missing.length?' Cadastros indisponíveis, escolha novamente: '+missing.join(', ')+'.':'');}finally{applying=false;}};
  description.addEventListener('input',()=>{
    if(applying)return;clearTimeout(timer);const current=++generation;rows=[];choices.hidden=true;list.replaceChildren();note.textContent='';
    if(scope==='ledger'&&editingEntry||scope==='card'&&form.dataset.mode!=='new')return;
    const query=description.value.trim(),owner=workspace;if(!owner||query.length<2)return;
    timer=setTimeout(async()=>{try{
      const response=await api(`/api/workspaces/${owner}/entry-templates?scope=${scope}&q=${encodeURIComponent(query)}`);
      if(current!==generation||workspace!==owner||description.value.trim()!==query||!form.closest('dialog').open||form.querySelector('.primary').disabled)return;
      rows=response.rows.filter(row=>scope!=='card'||String(row.fields.card_id)===form.elements.card_id.value);
      // r72: primeiro os modelos da natureza e da conta já escolhidas; a ordem do servidor (uso) desempata.
      if(scope==='ledger'){
        const kindNow=form.elements.kind?.value,accountNow=form.elements.account_id?.value;
        const rank=row=>(row.fields.kind===kindNow?0:2)+(accountNow&&String(row.fields.account_id)===String(accountNow)?0:1);
        rows=rows.map((row,index)=>({row,index})).sort((a,b)=>rank(a.row)-rank(b.row)||a.index-b.index).map(item=>item.row);
      }
      list.replaceChildren(...[...new Set(rows.map(row=>row.description))].map(text=>new Option(text,text)));
      // r72: o preenchimento automático não troca a natureza escolhida; outra natureza só se o usuário escolher o modelo.
      const sameKind=row=>scope!=='ledger'||!form.elements.kind||row.fields.kind===form.elements.kind.value;
      const exact=rows.filter(row=>row.description.toLocaleLowerCase('pt-BR')===query.toLocaleLowerCase('pt-BR')&&sameKind(row));
      if(exact.length===1&&!manualDraft){apply(exact[0]);return;}
      if(rows.length){choices.replaceChildren(new Option('Escolha um modelo ou continue digitando',''),...rows.map(row=>{const f=row.fields;const context=scope==='ledger'?(({'income':'Receita','expense':'Despesa','transfer':'Transferência'})[f.kind]||'Lançamento')+' · '+(accountNames.get(f.account_id)||'Conta indisponível')+(f.kind==='transfer'?' → '+(accountNames.get(f.destination_id)||'Destino indisponível'):''):(cardCatalog.get(String(f.card_id))?.name||'Cartão')+' · '+(cardMemberCatalog.find(member=>member.id===f.member_id)?.name||'Portador');return new Option(row.description+' · '+context,row.id);}));choices.hidden=false;note.textContent='Modelos encontrados. Escolha para preencher ou continue com um lançamento novo.';}
    }catch(error){if(current===generation&&workspace===owner)note.textContent='Não foi possível consultar os modelos. Você pode preencher normalmente.';}},220);
  });
  choices.addEventListener('change',()=>apply(rows.find(row=>String(row.id)===choices.value)));
  form.addEventListener('input',event=>{
    if(applying||[description,remember,choices,form].includes(event.target))return;
    manualDraft=true;
  });
  description.addEventListener('change',()=>{const exact=rows.filter(row=>row.description===description.value&&(scope!=='ledger'||!form.elements.kind||row.fields.kind===form.elements.kind.value));if(!manualDraft&&exact.length===1)apply(exact[0]);});
  form.addEventListener('reset',clear);form.closest('dialog').addEventListener('close',clear);window.addEventListener('terakron:workspace',clear);
}
attachEntryTemplates(byId('entry-form'),'ledger');attachEntryTemplates(byId('purchase-form'),'card');


byId('app-help-open').addEventListener('click',()=>{if(!workspace)return;byId('app-help-dialog').showModal();byId('app-help-title').focus();});

const invoiceRefundDialog = byId('invoice-refund-dialog');
const invoiceRefundForm = byId('invoice-refund-form');
const invoiceRefundImpact = byId('invoice-refund-impact');
let invoiceRefundContext;
let invoiceRefundQuote;

function resetInvoiceRefundQuote() {
  invoiceRefundQuote = null;
  invoiceRefundImpact.textContent = '';
  invoiceRefundForm.querySelector('.primary').textContent = 'Conferir crédito';
}

function openInvoiceRefund(card, invoice) {
  const categories=invoiceRefundForm.elements.category_id;
  categories.replaceChildren(new Option('Sem categoria',''),...(classifications?.categories??[])
    .filter(item=>categorySupports(item,'expense')&&!item.unavailable).map(item=>new Option(item.label,item.id)));
  categories.disabled=false;
  byId('invoice-refund-category-field').hidden=false;
  invoiceRefundForm.reset();
  invoiceRefundForm.querySelector('[aria-invalid=true]')?.removeAttribute('aria-invalid');
  for(const field of invoiceRefundForm.querySelectorAll('input'))field.readOnly=false;
  resetInvoiceRefundQuote();
  invoiceRefundForm.querySelector('.primary').disabled=false;
  byId('invoice-refund-title').textContent='Registrar estorno na fatura';
  invoiceRefundContext = {owner:workspace, session:accessGeneration, card_id:card.id, invoice_due:invoice.due};
  byId('invoice-refund-context').textContent = card.name + ' · Vencimento ' + invoice.due.split('-').reverse().join('/');
  invoiceRefundDialog.showModal();
}

function openInvoiceRefundRepair(card,item) {
  openInvoiceRefund(card,{due:item.due});
  invoiceRefundContext.purchaseId = item.purchase_id;
  invoiceRefundForm.elements.category_id.disabled=true;
  byId('invoice-refund-category-field').hidden=true;
  byId('invoice-refund-title').textContent='Corrigir débito importado como estorno';
  invoiceRefundForm.elements.description.value=item.description;
  invoiceRefundForm.elements.day.value=item.day;
  invoiceRefundForm.elements.amount.value=(Math.abs(item.cents)/100).toFixed(2).replace('.',',');
  for(const field of invoiceRefundForm.querySelectorAll('input'))field.readOnly=true;
}

invoiceRefundForm.querySelector('.cancel').addEventListener('click', () => invoiceRefundDialog.close());
invoiceRefundDialog.addEventListener('close',()=>{
  if(invoiceRefundDialog.open)return;
  invoiceRefundContext=null;
  invoiceRefundForm.reset();
  resetInvoiceRefundQuote();
  byId('invoice-refund-context').textContent='';
});
invoiceRefundForm.addEventListener('input', event => {
  event.target.removeAttribute('aria-invalid');
  resetInvoiceRefundQuote();
});
invoiceRefundForm.addEventListener('submit', async event => {
  event.preventDefault();
  const context = invoiceRefundContext;
  if (!context || context.owner !== workspace) return;
  const sameSession=()=>context.owner===workspace&&context.session===accessGeneration;
  const current=()=>invoiceRefundDialog.open&&context===invoiceRefundContext&&sameSession();
  const button = invoiceRefundForm.querySelector('.primary');
  if (button.disabled) return;
  button.disabled = true;
  invoiceRefundForm.querySelector('[aria-invalid=true]')?.removeAttribute('aria-invalid');
  const values = Object.fromEntries(new FormData(invoiceRefundForm));
  const unchanged=()=>['description','day','amount','category_id'].every(name=>invoiceRefundForm.elements[name].value===values[name]);
  const route = context.purchaseId ? 'card-invoice-refund-repair' : 'card-invoice-refund';
  try {
    const payload = context.purchaseId ? {purchase_id:context.purchaseId} : {
      ...Object.fromEntries(moneyFormData(invoiceRefundForm)),
      card_id:context.card_id, invoice_due:context.invoice_due,
      category_id:invoiceRefundForm.elements.category_id.value?Number(invoiceRefundForm.elements.category_id.value):undefined,
    };
    if (invoiceRefundQuote) {
      await saveCommand(invoiceRefundForm,route,{...payload,expected_signature:invoiceRefundQuote.signature});
      if(!current())return;
      invoiceRefundDialog.close();
      await loadCardDetails();
      if(sameSession()&&!invoiceRefundDialog.open)status('Crédito de estorno registrado na fatura.');
    } else {
      const quote=await readDialogPreview(invoiceRefundDialog,()=>current()&&unchanged(),()=>{},
        signal=>api(`/api/workspaces/${context.owner}/${route}-preview`,{...payload,request_key:crypto.randomUUID()},signal));
      if(!quote)return;
      invoiceRefundQuote = quote;
      const before = document.createElement('strong'), after = document.createElement('strong');
      signed(quote.previous_cents,before);
      signed(quote.projected_cents,after);
      invoiceRefundImpact.replaceChildren('Valor a pagar: ',before,' → ',after);
      button.textContent = 'Confirmar crédito';
    }
  } catch (error) {
    if(current()&&unchanged()){
      const uncertain=Boolean(invoiceRefundQuote)&&(!error.status||error.status>=500);
      if(!uncertain)resetInvoiceRefundQuote();
      const field = error.field && invoiceRefundForm.elements.namedItem(error.field);
      if (field instanceof HTMLInputElement && !field.readOnly) {
        field.setAttribute('aria-invalid','true');
        field.focus();
      }
      invoiceRefundImpact.textContent = error.message+(uncertain?' Repita a confirmação nesta janela para consultar a mesma operação.':'');
    }
  } finally {
    if(context===invoiceRefundContext)button.disabled=false;
  }
});

// 07/12/2026: indexador em campos separados (Indexador, % do indexador, Taxa prefixada anual).
// Mantém rate_type/rate gravados como antes: CDI 115% -> cdi 115; CDI + 2% -> cdi-plus 2; IPCA + 6% -> ipca 6.
function indexerControls(rateType,rate,before){
  const make=(tag,text)=>{const node=document.createElement(tag);if(text!=null)node.textContent=text;return node;};
  const box=(label,node)=>{const wrap=make('label',label);wrap.append(node);before.before(wrap);return wrap;};
  const index=make('select');index.name='fixed_indexer';
  for(const [value,label] of [['','Selecione'],['cdi','CDI'],['selic','Selic'],['ipca','IPCA'],['igpm','IGP-M'],['tr','TR'],['fixed','Prefixado']])
    index.add(new Option(label,value));
  const percent=make('input'),spread=make('input');
  percent.name='fixed_indexer_percent';spread.name='fixed_spread';
  for(const node of [percent,spread]){node.type='text';node.inputMode='decimal';node.setAttribute('data-investment-decimal','');node.autocomplete='off';}
  percent.placeholder='100,00';
  box('Indexador',index);const percentBox=box('% do indexador',percent),spreadBox=box('Taxa prefixada anual (%)',spread);
  for(const node of [rateType,rate])(node.closest('label')||node.parentElement).hidden=true;
  const number=value=>{const compact=value.trim().replace(/\.(?=\d{3}(\D|$))/g,'').replace(',','.');return compact===''?null:Number(compact);};
  function show(){
    const value=index.value;
    percentBox.hidden=!['cdi','selic'].includes(value);
    spreadBox.hidden=!value||value==='selic';
    spread.placeholder=value==='cdi'?'Opcional':'';
    percent.required=['cdi','selic'].includes(value)&&!spread.value.trim();
    spread.required=['ipca','igpm','tr','fixed'].includes(value);
  }
  function sync(){
    show();
    spread.setCustomValidity('');
    const value=index.value,share=number(percent.value),extra=number(spread.value);
    let type='',amount='';
    if(value==='cdi'){
      if(extra==null){type='cdi';amount=percent.value.trim();}
      else if(share==null||share===100){type='cdi-plus';amount=spread.value.trim();}
      else spread.setCustomValidity('Informe % do CDI ou CDI + taxa prefixada; as duas juntas ainda não são aceitas.');
    }else if(value==='selic'){type='selic';amount=percent.value.trim();}
    else if(value){type=value;amount=spread.value.trim();}
    rateType.value=type;rate.value=amount;
    rateType.dispatchEvent(new Event('change',{bubbles:true}));
  }
  for(const node of [index,percent,spread]){node.addEventListener('input',sync);node.addEventListener('change',sync);}
  function fill(type,value){
    const text=value==null?'':String(value).replace('.',',');
    percent.value=spread.value='';
    if(type==='cdi'||type==='selic'){index.value=type;percent.value=text;}
    else if(type==='cdi-plus'){index.value='cdi';percent.value='100';spread.value=text;}
    else{index.value=type||'';spread.value=text;}
    rateType.value=type||'';rate.value=text;show();
  }
  show();
  return {fill,index,percent,spread};
}
let pendingInvestmentAsset=null, pendingInvestmentNote=null;
function openInvestmentFromEntry(lock){
  // 08/12/2026: lançamento de nota abre a edição da nota em pop-up sobre o Extrato.
  if(lock&&lock.note&&window.terakronOpenNoteEdit){
    window.terakronOpenNoteEdit(lock.note,()=>refresh()).catch(error=>status(error.message));
    return;
  }
  pendingInvestmentNote=lock&&lock.note?lock.note:null;
  pendingInvestmentAsset=!pendingInvestmentNote&&lock&&lock.asset?{id:lock.asset,tab:'history'}:null;
  const open=byId('invest-open');
  if(!open||open.hidden){pendingInvestmentAsset=pendingInvestmentNote=null;return;}
  open.click();
}

// r74: Shift+clique marca ou desmarca todos os lançamentos entre o último clicado e o atual.
let bulkShiftAnchor=null;
document.addEventListener('click',event=>{
  const check=event.target.closest?.('.bulk-conference-check');if(!check)return;
  const table=check.closest('table');
  if(event.shiftKey&&bulkShiftAnchor&&bulkShiftAnchor!==check&&bulkShiftAnchor.isConnected&&bulkShiftAnchor.closest('table')===table){
    const all=[...table.querySelectorAll('.bulk-conference-check')];
    const [a,b]=[all.indexOf(bulkShiftAnchor),all.indexOf(check)].sort((x,y)=>x-y);
    if(a>=0&&b>=0){
      const state=check.checked;
      for(const other of all.slice(a,b+1))if(other!==check&&other.checked!==state&&!other.disabled){other.checked=state;other.dispatchEvent(new Event('change',{bubbles:true}));}
    }
  }
  bulkShiftAnchor=check;
});
function appendBulkConference(row,item,id) {
  const cell=row.insertCell();
  cell.className='bulk-selection-cell';
  const check=document.createElement('input');
  check.type='checkbox';
  check.className='bulk-conference-check';
  if(id!=null)check.dataset.id=String(id);
  if(Number.isInteger(item.revision))check.dataset.revision=String(item.revision);
  check.dataset.conferenceEligible=String(id!=null&&Number.isInteger(item.revision)&&['Confirmado','Conciliado'].includes(item.state));
  check.dataset.state=item.state;
  check.bulkItem=item;
  check.setAttribute('aria-label','Selecionar '+item.description);
  cell.prepend(check);
  return check;
}

function getBulkSelection(table) {
  return [...table.querySelectorAll('.bulk-conference-check:checked')];
}

function updateBulkConference(table) {
  const bar=byId(table.id+'-bulk-status');
  if(!bar)return;
  const selected=getBulkSelection(table);
  const all=table.querySelector('.bulk-conference-all');
  const eligible=table.querySelectorAll('.bulk-conference-check');
  all.hidden=!selected.length;
  all.checked=eligible.length>0&&selected.length===eligible.length;
  all.indeterminate=selected.length>0&&!all.checked;
  // r74: no Extrato a barra de ícones fica fixa (desabilitada sem seleção), para a tela não se mover.
  bar.hidden=bar.classList.contains('ledger-icon-bar')?false:!selected.length;
  bar.querySelector('output').textContent=selected.length+' selecionado(s)'+(selected.length>200?' · selecione até 200':'');
  for(const button of bar.querySelectorAll('button')) button.disabled=!selected.length;
}

function previewBulkConference(selected,reconciled) {
  const dialog=byId('bulk-conference-review');
  const list=byId('bulk-conference-review-items');
  const dayField=byId('bulk-conference-day-field');
  const dayInput=byId('bulk-conference-day');
  const expected=reconciled?'Confirmado':'Conciliado';
  const target=reconciled?'Conciliado':'Confirmado';
  const applicable=[],dateNotes=[],planned=[];
  // 1.0088 r40 (P_EXTRATO_CONCILIAR_DATA_PADRAO_01): data padrão = a maior entre prevista e realização.
  const conferenceDefault=item=>{const {expected_day,day}=item;return expected_day&&(!day||expected_day>=day)?{day:expected_day,label:'Data prevista'}:{day:day||expected_day,label:'Data de realização'};};
  const brConference=iso=>iso?iso.split('-').reverse().join('/'):'';
  list.replaceChildren();
  for(const check of selected){
    const {state,conferenceEligible}=check.dataset;
    let outcome;
    if(conferenceEligible==='true'&&state===expected){
      applicable.push(check);
      const wholePurchase=check.bulkItem.kind==='purchase'&&check.bulkItem.total>1;
      outcome=wholePurchase
        ? (reconciled?'A compra inteira será conciliada, incluindo suas parcelas.':'A conciliação da compra inteira será desfeita.')
        : (reconciled?'Será conciliado.':'A conciliação será desfeita.');
      if(reconciled){
        const note=document.createElement('span');note.className='bulk-conference-day-note';
        dateNotes.push({note,item:check.bulkItem});
        outcome=[outcome,note];
      }
    }else if(conferenceEligible==='true'&&state===target){
      outcome='Já está no estado solicitado.';
    }else{
      // r50: conciliar um previsto marca como realizado e concilia no mesmo clique (pedido do Wilson).
      // r72: vale também para ocorrência de recorrência (previsto sem lançamento próprio) e fora da lista principal.
      if(reconciled&&isLedgerPlan({state})&&(check.bulkItem?.entry_id!=null||check.bulkItem?.occurrence)){planned.push(check);outcome='Será marcado como realizado e conciliado.';}
      else outcome=isLedgerPlan({state})?'Marque como realizado pela ação do lançamento.':'Use a ação na operação de origem.';
    }
    const item=document.createElement('li');
    if(Array.isArray(outcome))item.append(check.bulkItem.description+' — '+outcome[0]+' ',outcome[1]);
    else item.textContent=check.bulkItem.description+' — '+outcome;
    list.append(item);
  }
  byId('bulk-conference-review-title').textContent=reconciled?'Conferir conciliação':'Conferir desfazimento';
  byId('bulk-conference-review-confirm').hidden=!applicable.length&&!planned.length;
  dayField.hidden=!reconciled||(!applicable.length&&!planned.length);
  dayInput.disabled=dayField.hidden;
  dayInput.value='';
  dialog.returnValue='';
  const renderDayNotes=()=>{for(const {note,item} of dateNotes){const base=conferenceDefault(item);note.textContent=dayInput.value?'Data alternativa '+brConference(dayInput.value):base.day?base.label+' '+brConference(base.day):'';}};
  renderDayNotes();
  const form=dayInput.form;
  function validateDay(event){
    if(dayInput.disabled||event.submitter?.value!=='confirm')return;
    const today=currentFinanceDay(),problems=[];
    for(const check of applicable){
      const {description,day}=check.bulkItem;
      const chosen=dayInput.value||conferenceDefault(check.bulkItem).day;
      if(chosen>today)problems.push('“'+description+'”: a data '+brConference(chosen)+' é futura; use hoje ou uma data anterior.');
      else if(day&&chosen<day)problems.push('“'+description+'”: a data alternativa precisa ser igual ou posterior à realização em '+brConference(day)+'.');
    }
    if(problems.length){
      event.preventDefault();
      showDraftConflict(form,(problems.length>1?problems.length+' lançamentos precisam de ajuste:\n':'')+problems.join('\n'),dayInput);
    }
  }
  form.addEventListener('submit',validateDay);
  dayInput.addEventListener('input',renderDayNotes);dayInput.addEventListener('change',renderDayNotes);
  return new Promise(resolve=>{
    dialog.addEventListener('close',()=>{
      form.removeEventListener('submit',validateDay);
      dayInput.removeEventListener('input',renderDayNotes);dayInput.removeEventListener('change',renderDayNotes);
      const day=dayInput.value;
      dayField.hidden=true;
      dayInput.disabled=true;
      const ok=dialog.returnValue==='confirm';resolve({applicable:ok?applicable:[],planned:ok?planned:[],day});
    },{once:true});
    dialog.showModal();
  });
}

const ledgerBulkActions={
  realized:{label:'Marcar como realizado',note:'A realização usa a data prevista de cada lançamento.'},
  planned:{label:'Voltar para previsto',note:'Voltar para previsto retira a realização do saldo e mantém a data prevista original.'},
  canceled:{label:'Excluir selecionados',note:''},
};

function installBulkConference(table,route,reload) {
  let busy=null;
  function begin(){
    const owner=workspace,session=accessGeneration,operation={};
    busy=operation;
    return {
      current:()=>busy===operation&&workspace===owner&&accessGeneration===session,
      release:()=>{if(busy===operation){busy=null;updateBulkConference(table);}}
    };
  }
  window.addEventListener('terakron:workspace',()=>{busy=null;});
  const header=document.createElement('th');
  header.scope='col';
  header.className='bulk-selection-cell';
  const all=document.createElement('input');
  all.type='checkbox';
  all.className='bulk-conference-all';
  all.hidden=true;
  all.title='Selecionar todos os lançamentos elegíveis da lista carregada';
  all.setAttribute('aria-label',all.title);
  all.addEventListener('change',()=>{
    for(const check of table.querySelectorAll('.bulk-conference-check'))check.checked=all.checked;
    updateBulkConference(table);
  });
  header.append(all);
  table.tHead.rows[0].append(header);
  const bar=document.createElement('form');
  bar.id=table.id+'-bulk-status';
  bar.className='actions bulk-status-bar';
  bar.hidden=true;
  const selection=document.createElement('output');
  selection.setAttribute('aria-live','polite');
  const message=document.createElement('small');
  message.setAttribute('role','status');
  const controls=document.createElement('div');
  controls.className='bulk-status-buttons';
  bar.append(selection,controls,message);
  function validateSelection(selected){
    if(!selected.length)return false;
    if(selected.length<=200)return true;
    message.textContent='202 - Selecione até 200 lançamentos por alteração.';
    return false;
  }
  for(const [label,checked] of [['Conciliar selecionados',true],['Desfazer conciliação',false]]){
    const button=document.createElement('button');
    button.type='submit';button.dataset.reconciled=String(checked);button.textContent=label;
    controls.append(button);
  }
  if(table.id==='entries'){
    for(const [target,action] of Object.entries(ledgerBulkActions)){
      const button=document.createElement('button');
      button.type='button';button.textContent=action.label;
      button.addEventListener('click',()=>{
        if(!busy&&validateSelection(getBulkSelection(table)))openBulkLedgerState(table,target);
      });
      controls.append(button);
    }
  }
  if(table.id==='card-statement'){
    for(const [state,label,source] of [['confirmed','Marcar como realizado','Previsto'],['planned','Voltar para previsto','Confirmado']]){
      const button=document.createElement('button');
      button.type='button';
      button.textContent=label;
      button.addEventListener('click',async()=>{
        if(busy)return;
        const selection=getBulkSelection(table);
        if(!selection.length)return;
        const eligible=new Map(), skipped=[];
        for(const check of selection){
          const {id,revision,state:currentState}=check.dataset;
          if(id&&revision&&currentState===source){
            eligible.set(id,{id:Number(id),revision:Number(revision)});
          }else{
            const same=currentState===(state==='confirmed'?'Confirmado':'Previsto');
            skipped.push(check.bulkItem.description+' · '+(same?'Já está no status solicitado.':
              !id||!revision?'Use a ação individual no lançamento.':'Status atual: '+currentState+'.'));
          }
        }
        const items=[...eligible.values()];
        if(!items.length){
          message.textContent='Nenhuma das linhas selecionadas pode passar de '+source+' para o status solicitado.';
          return;
        }
        if(items.length>50){
          message.textContent='Selecione até 50 compras elegíveis por vez.';
          return;
        }
        const owner=workspace,base='/api/workspaces/'+owner+'/card-bulk-state';
        const operation=begin();
        const currentSelection=()=>{
          if(!operation.current()||byId('cards-view').hidden)return false;
          const checked=new Set(getBulkSelection(table));
          return checked.size===selection.length&&selection.every(check=>checked.has(check));
        };
        message.textContent='';
        try{
          const quote=await api(base+'-preview',{items,state,request_key:crypto.randomUUID()});
          if(!currentSelection())return;
          const review=byId('bulk-conference-review');
          byId('bulk-conference-review-title').textContent=label;
          byId('bulk-conference-review-confirm').hidden=false;
          byId('bulk-conference-day-field').hidden=true;
          byId('bulk-conference-day').disabled=true;
          byId('bulk-conference-review-items').replaceChildren(...quote.rows.map(row=>{
            const li=document.createElement('li');
            li.textContent=row.description+' · '+row.day.split('-').reverse().join('/')+' · '+money.format(row.cents/100);
            return li;
          }),...skipped.map(text=>{
            const li=document.createElement('li');
            li.textContent=text;
            return li;
          }));
          review.returnValue='';
          const confirmed=await new Promise(resolve=>{
            review.addEventListener('close',()=>resolve(review.returnValue==='confirm'),{once:true});
            review.showModal();
          });
          if(!confirmed||!currentSelection())return;
          const result=await saveCommand(bar,'card-bulk-state',{items,state,expected_signature:quote.signature});
          if(!operation.current())return;
          await reload();
          if(operation.current())status(result.count+' compra(s) atualizada(s).'+(skipped.length?' '+skipped.length+' linha(s) ficaram de fora.':''));
        }catch(error){if(currentSelection())message.textContent=error.message;}
        finally{operation.release();}
      });
      controls.append(button);
    }
    const remove=document.createElement('button');
    remove.type='button';
    remove.textContent='Excluir selecionados';
    remove.addEventListener('click',async()=>{
      if(busy)return;
      const selection=getBulkSelection(table);
      if(!selection.length)return;
      const purchases=selection.map(check=>check.bulkItem);
      if(purchases.some(item=>item.kind!=='purchase'||!Number.isInteger(item.purchase_id)||!Number.isInteger(item.revision))){
        message.textContent='202 - Selecione apenas linhas de compra para excluir. Créditos e pagamentos têm ações próprias.';
        return;
      }
      const items=[...new Map(purchases.map(item=>[item.purchase_id,{id:item.purchase_id,revision:item.revision}])).values()];
      if(items.length>50){message.textContent='202 - Selecione até 50 compras para excluir.';return;}
      const current=()=>{
        const checked=new Set(getBulkSelection(table));
        return checked.size===selection.length&&selection.every(check=>checked.has(check));
      };
      const operation=begin();
      message.textContent='';
      try{await openCardDeleteReview(Number(byId('card-select').value),items,true,current);}
      finally{operation.release();}
    });
    controls.append(remove);
  }
  table.closest('.table-wrap').before(bar);
  table.addEventListener('change',event=>{
    if(event.target.matches('.bulk-conference-check')){message.textContent='';updateBulkConference(table);}
  });
  bar.addEventListener('submit',async event=>{
    event.preventDefault();
    if(busy||!event.submitter||event.submitter.disabled)return;
    const selected=getBulkSelection(table);
    if(!validateSelection(selected))return;
    const reconciled=event.submitter.dataset.reconciled==='true';
    const operation=begin();
    message.textContent='';
    let {applicable,planned=[],day}=await previewBulkConference(selected,reconciled);
    if(planned.length&&operation.current()){
      // r50: primeiro realiza os previstos (data prevista), depois concilia todos juntos.
      try{
        const ids=planned.filter(check=>check.bulkItem.entry_id!=null).map(check=>String(check.bulkItem.entry_id));
        const series=planned.filter(check=>check.bulkItem.entry_id==null&&check.bulkItem.occurrence).map(check=>{const r=check.bulkItem.occurrence;return String(r.id??r.recurrence_id)+'#'+r.number;});
        const reference=check=>{const item=check.bulkItem;if(item.entry_id==null&&item.occurrence){const r=item.occurrence;return {occurrence_kind:r.kind,recurrence_id:r.id??r.recurrence_id,number:r.number,revision:Number(item.revision??0)};}return {entry_id:Number(item.entry_id),revision:Number(item.revision??0)};};
        const payload={items:planned.map(reference),target:'realized',reason:'',confirm_reconciled:false,day:''};
        const quote=await api('/api/workspaces/'+workspace+'/ledger-bulk-state-preview',{...payload,request_key:crypto.randomUUID()});
        if(!quote.can_commit)throw new Error('Não foi possível marcar como realizado: '+quote.rows.filter(r=>!r.eligible).map(r=>r.description+' ('+(r.skipped||r.error||r.state)+')').join('; '));
        await saveCommand(bar,'ledger-bulk-state',{...payload,expected_signature:quote.signature});
        await reload();
        const fresh=[...ids.map(id=>table.querySelector('.bulk-conference-check[data-id="'+id+'"]')).filter(Boolean),
          ...[...table.querySelectorAll('.bulk-conference-check')].filter(check=>{const r=check.bulkItem?.occurrence;return r&&check.dataset.id&&series.includes(String(r.id??r.recurrence_id)+'#'+r.number);})];
        for(const check of fresh)check.checked=true;
        const kept=new Set(applicable.map(check=>check.dataset.id));
        applicable=[...applicable.map(check=>table.querySelector('.bulk-conference-check[data-id="'+check.dataset.id+'"]')||check),...fresh.filter(check=>!kept.has(check.dataset.id))];
        for(const check of applicable)check.checked=true;
      }catch(error){if(operation.current())message.textContent=error.message;operation.release();return;}
    }
    if(!applicable.length||!operation.current()||!table.isConnected||
        applicable.some(check=>!table.contains(check)||!check.checked)){
      operation.release();
      return;
    }
    // 11/12/2026: na fatura, o pagamento da fatura é conciliado pelo lançamento do pagamento (mesma rota do Extrato).
    const pick=ledger=>[...new Map(applicable.filter(check=>(check.dataset.ledger==='1')===ledger).map(check=>[check.dataset.id,check])).values()].map(check=>({id:Number(check.dataset.id),revision:Number(check.dataset.revision)}));
    const items=pick(false),ledgerItems=route==='ledger-bulk-conference'?[]:pick(true);
    for(const button of bar.querySelectorAll('button'))button.disabled=true;
    try {
      const result={count:0};
      if(items.length)result.count+=(await saveCommand(bar,route,{items,reconciled,day})).count||0;
      if(ledgerItems.length)result.count+=(await saveCommand(bar,'ledger-bulk-conference',{items:ledgerItems,reconciled,day})).count||0;
      if(!operation.current())return;
      await reload();
      if(operation.current())status(result.count+' lançamento(s) atualizado(s).');
    }catch(error){if(operation.current())message.textContent=error.message;}
    finally{operation.release();}
  });
}

installBulkConference(byId('entries'),'ledger-bulk-conference',refresh);
installBulkConference(byId('card-statement'),'card-bulk-conference',()=>loadCardInvoiceStatement());

let bulkLedgerContext=null,bulkLedgerQuote=null;
function resetBulkLedgerQuote(){if(bulkLedgerContext)bulkLedgerContext.generation=(bulkLedgerContext.generation||0)+1;bulkLedgerQuote=null;clearBalanceConfirmation(byId('bulk-ledger-state-form'));byId('bulk-ledger-state-preview').replaceChildren();byId('bulk-ledger-state-form').querySelector('.primary').textContent='Conferir alterações';}
function openBulkLedgerState(table,target){
  const selected=getBulkSelection(table),items=[],seen=new Set();if(!selected.length)return;
  for(const check of selected){const item=check.bulkItem;let reference={};
    if(item.occurrence){const r=item.occurrence;reference={occurrence_kind:r.kind,recurrence_id:r.id??r.recurrence_id,number:r.number,revision:item.revision??0};}
    else if(item.entry_id!=null)reference={entry_id:item.entry_id,revision:item.revision};
    const identity=JSON.stringify(reference);if(!Object.keys(reference).length||!seen.has(identity)){items.push(reference);seen.add(identity);}
  }
  const form=byId('bulk-ledger-state-form');form.reset();
  const action=ledgerBulkActions[target];
  byId('bulk-ledger-state-title').textContent=action.label;
  const note=byId('bulk-ledger-action-note');
  note.textContent=action.note;note.hidden=!action.note;
  form.querySelector('.form-error').hidden=true;
  bulkLedgerContext={owner:workspace,items,target};
  resetBulkLedgerQuote();renderBulkLedgerTarget();
  byId('bulk-ledger-state-count').textContent=selected.length+' linha(s) selecionada(s) · '+items.length+' operação(ões) de origem. Transferências entre duas contas são consideradas uma vez.';
  byId('bulk-ledger-state-dialog').showModal();
}
function renderBulkLedgerTarget(){const target=bulkLedgerContext?.target,cancel=target==='canceled',needsReason=cancel||target==='planned';byId('bulk-ledger-reason-field').hidden=!needsReason;byId('bulk-ledger-reconciliation-field').hidden=!needsReason;byId('bulk-ledger-cancel-note').hidden=!cancel;byId('bulk-ledger-state-form').elements.reason.required=needsReason;}
byId('bulk-ledger-state-form').addEventListener('input',()=>{resetBulkLedgerQuote();renderBulkLedgerTarget();});
byId('bulk-ledger-state-dialog').addEventListener('close',()=>{bulkLedgerContext=null;resetBulkLedgerQuote();});
bindSubmit(byId('bulk-ledger-state-form'),async(data,restoreControls)=>{
  const context=bulkLedgerContext,form=byId('bulk-ledger-state-form');if(!context||context.owner!==workspace)return;
  const dialog=byId('bulk-ledger-state-dialog'),session=accessGeneration;
  const sameSession=()=>workspace===context.owner&&session===accessGeneration;
  const current=()=>dialog.open&&context===bulkLedgerContext&&sameSession();
  const payload={items:context.items,target:context.target,reason:form.elements.reason.value,confirm_reconciled:form.elements.confirm_reconciled.checked,day:''};
  if(!bulkLedgerQuote){
    const generation=context.generation;
    const quote=await readDialogPreview(dialog,current,restoreControls,signal=>
      api(`/api/workspaces/${context.owner}/ledger-bulk-state-preview`,{...payload,request_key:crypto.randomUUID()},signal));
    if(!quote||generation!==context.generation)return;
    const list=byId('bulk-ledger-state-preview');list.replaceChildren();
    for(const row of quote.rows){const li=document.createElement('li');if(row.investment)li.className='bulk-investment-skip';li.textContent=row.description+' · '+(row.eligible?row.state+' → '+(payload.target==='realized'?'Realizado':payload.target==='planned'?'Previsto':'Cancelado/excluído'):row.skipped||row.error);if(row.eligible&&payload.target!=='canceled')li.append(' · '+row.day.split('-').reverse().join('/'));list.append(li);}
    if(!quote.can_commit){
      if(quote.rows.every(row=>row.investment))throw new Error('Os lançamentos selecionados foram gerados por investimento. Altere-os pela operação no investimento.');
      if(quote.rows.every(row=>row.skipped))throw new Error('Todos os lançamentos selecionados já estão no status escolhido.');
      throw new Error('Revise os itens impedidos. Nenhum lançamento foi alterado.');
    }
    bulkLedgerQuote=quote;form.querySelector('.primary').textContent=context.target==='canceled'?'Confirmar exclusão':'Confirmar alterações';return;
  }
  try{
    const result=await saveCommand(form,'ledger-bulk-state',{...payload,expected_signature:bulkLedgerQuote.signature});
    if(!sameSession())return;
    if(current())dialog.close();
    await refresh();
    if(sameSession())status(result.count+' operação(ões) atualizada(s).');
  }catch(error){
    if(!current())return;
    if(!error.balanceConfirmation&&error.status===400)resetBulkLedgerQuote();
    throw error;
  }
});

const typeMigrationDialog=byId('account-type-migration-dialog');
const typeMigrationForm=byId('account-type-migration-form');
const typeMigrationImpact=byId('account-type-migration-impact');
const typeMigrationButton=typeMigrationForm.querySelector('.primary');
let typeMigrationContext;
let typeMigrationQuote;

function resetTypeMigration(){
  typeMigrationQuote=null;
  typeMigrationImpact.textContent='';
  typeMigrationButton.textContent='Conferir migração';
}

function openAccountTypeMigration(item){
  typeMigrationContext={owner:workspace,generation:accessGeneration,type_id:item.id};
  typeMigrationButton.disabled=false;
  typeMigrationForm.elements.target_type_id.disabled=false;
  byId('account-type-migration-source').textContent='Tipo a excluir: '+item.name;
  typeMigrationForm.elements.target_type_id.replaceChildren(new Option('Selecione o destino',''),
    ...accountTypes.filter(type=>type.id!==item.id && !type.archived).map(type=>new Option(type.name,type.id)));
  resetTypeMigration();
  typeMigrationDialog.showModal();
}

typeMigrationForm.querySelector('.cancel').addEventListener('click',()=>typeMigrationDialog.close());
typeMigrationForm.addEventListener('change',resetTypeMigration);
typeMigrationDialog.addEventListener('close',()=>{
  if(typeMigrationDialog.open)return;
  typeMigrationContext=null;
  byId('account-type-migration-source').textContent='';
  typeMigrationForm.elements.target_type_id.replaceChildren();
  resetTypeMigration();
});
typeMigrationForm.addEventListener('submit',async event=>{
  event.preventDefault();
  const context=typeMigrationContext;
  if(typeMigrationButton.disabled||!context||context.owner!==workspace)return;
  const sameSession=()=>context.owner===workspace&&context.generation===accessGeneration;
  const current=()=>typeMigrationDialog.open&&context===typeMigrationContext&&sameSession();
  const target=typeMigrationForm.elements.target_type_id;
  const data={type_id:context.type_id,target_type_id:target.value};
  const restore=()=>{
    if(context!==typeMigrationContext)return;
    typeMigrationButton.disabled=false;
    target.disabled=false;
  };
  typeMigrationButton.disabled=true;
  target.disabled=true;
  try{
    if(typeMigrationQuote){
      const result=await saveCommand(typeMigrationForm,'account-type-migrate',{...data,expected_signature:typeMigrationQuote.signature});
      if(!current())return;
      typeMigrationDialog.close();
      await loadLists(true);
      if(!sameSession()||typeMigrationDialog.open)return;
      await openCatalog('account-types');
      if(sameSession()&&!typeMigrationDialog.open)status(result.count+' conta(s) migrada(s). Tipo personalizado excluído.');
    }else{
      const quote=await readDialogPreview(typeMigrationDialog,current,restore,signal=>
        api(`/api/workspaces/${context.owner}/account-type-migrate-preview`,{...data,request_key:crypto.randomUUID()},signal));
      if(!quote)return;
      typeMigrationQuote=quote;
      typeMigrationImpact.textContent=quote.count+' conta(s) passarão para “'+quote.target_name+'”. O tipo “'+quote.source_name+'” será excluído.';
      typeMigrationButton.textContent='Confirmar migração e exclusão';
    }
  }catch(error){
    if(current()){
      if(!typeMigrationQuote||error.status===400)resetTypeMigration();
      typeMigrationImpact.textContent=error.message;
    }
  }finally{
    restore();
  }
});

const removalDialog=byId('category-removal-dialog');
const removalForm=byId('category-removal-form');
const removalImpact=byId('category-removal-impact');
const removalTarget=removalForm.elements.target_category_id;
const removalButton=removalForm.querySelector('.primary');
const removalCancel=removalForm.querySelector('.cancel');
let removalContext;
// r69: cada subcategoria da categoria excluída pode ir para um destino próprio (categoria ou subcategoria).
const removalChildren=document.createElement('div');
removalChildren.className='category-removal-children';removalChildren.hidden=true;
byId('category-removal-target').after(removalChildren);
function removalChildTargets(){
  const map={};
  for(const select of removalChildren.querySelectorAll('select'))if(select.value)map[select.dataset.child]=Number(select.value);
  return map;
}
function syncRemovalTargets(context){
  const mapped=removalChildren.querySelectorAll('select').length&&[...removalChildren.querySelectorAll('select')].every(s=>s.value);
  for(const option of removalTarget.options)if(option.value)option.hidden=Boolean(context.childIds?.size)&&!mapped&&option.dataset.parent!=='';
  if(removalTarget.selectedOptions[0]?.hidden)removalTarget.value='';
}

function currentRemoval(context){
  return removalContext===context&&removalDialog.open&&workspace===context.owner&&accessGeneration===context.session;
}

function openCategoryRemovalPreview(item,records,preferTarget=null){
  const context=removalContext={owner:workspace,session:accessGeneration,item,records,quote:null,saving:false,preferTarget};
  byId('category-removal-title').textContent=preferTarget?'Fundir categorias':item.parent_id?'Excluir subcategoria':'Excluir categoria';
  byId('category-removal-source').textContent=item.label;
  byId('category-removal-target').hidden=true;
  removalTarget.disabled=true;
  removalButton.disabled=true;
  removalButton.textContent='Conferir impacto';
  removalCancel.disabled=false;
  removalImpact.textContent='Consultando vínculos…';
  removalDialog.showModal();
  loadRemovalImpact(context);
}

function requestRemovalImpact(context,target){
  return api(`/api/workspaces/${context.owner}/category-removal-preview`,{
    category_id:context.item.id,target_category_id:target,request_key:crypto.randomUUID(),
    ...(Object.keys(removalChildTargets()).length?{child_targets:removalChildTargets()}:{})
  });
}

async function loadRemovalImpact(context,message=''){
  const previous=removalTarget.disabled?'':removalTarget.value;
  context.ready=false;
  context.quote=null;
  removalTarget.disabled=true;
  removalButton.disabled=true;
  try{
    const quote=await requestRemovalImpact(context,null);
    if(!currentRemoval(context))return;
    const {item,records}=context;
    const children=new Set(quote.children.map(child=>child.id));
    const destinations=records.filter(row=>row.id!==item.id&&!children.has(row.id)&&row.parent_id!==item.id&&(item.kinds??[item.kind]).every(kind=>categorySupports(row,kind))
      &&!row.archived&&!row.unavailable);
    context.childIds=children;
    const mappedBefore=removalChildTargets();
    removalChildren.replaceChildren();
    if(quote.children.length){
      removalChildren.append(Object.assign(document.createElement('p'),{textContent:'Subcategorias: escolha o destino de cada uma ou mantenha-a, passando para dentro do destino principal.'}));
      for(const child of quote.children){
        const label=document.createElement('label');label.textContent=child.name+(child.entries?' ('+child.entries+' lançamento'+(child.entries>1?'s':'')+')':'');
        const select=document.createElement('select');select.dataset.child=child.id;
        select.append(new Option('Manter como subcategoria do destino',''),...destinations.map(row=>new Option(row.label,row.id)));
        if(mappedBefore[child.id])select.value=String(mappedBefore[child.id]);
        else if(context.preferTarget){
          const fold=s=>String(s||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').trim().toLowerCase().replace(/\s+/g,' ');
          const same=records.find(row=>row.parent_id===context.preferTarget&&fold(row.name)===fold(child.name)&&destinations.includes(row));
          if(same)select.value=String(same.id);
        }
        select.addEventListener('change',()=>{removalContext.quote=null;removalImpact.textContent='';removalButton.textContent='Conferir impacto';syncRemovalTargets(removalContext);});
        label.append(select);removalChildren.append(label);
      }
    }
    removalChildren.hidden=!quote.children.length;
    byId('category-removal-target').hidden=!quote.requires_target&&!quote.children.length;
    if(quote.requires_target||quote.children.length){
      removalTarget.replaceChildren(new Option('Selecione o destino',''),...destinations.map(row=>new Option(row.label,row.id)));
      for(const option of removalTarget.options)if(option.value)option.dataset.parent=String(destinations.find(row=>String(row.id)===option.value)?.parent_id??'');
      if(destinations.some(row=>String(row.id)===previous))removalTarget.value=previous;
      else if(context.preferTarget&&destinations.some(row=>row.id===context.preferTarget))removalTarget.value=String(context.preferTarget);
      syncRemovalTargets(context);
    }else{
      removalTarget.replaceChildren();
      context.quote=quote;
    }
    removalTarget.disabled=(!quote.requires_target&&!quote.children.length)||!destinations.length;
    removalButton.disabled=quote.requires_target&&!destinations.length;
    removalButton.textContent=quote.requires_target?'Conferir impacto':'Confirmar exclusão';
    context.ready=true;
    removalImpact.textContent=[message,quote.requires_target?
      (destinations.length?'':'Cadastre uma categoria ativa compatível para receber os vínculos.'):
      'Este cadastro está sem vínculos.'].filter(Boolean).join(' ');
  }catch(error){
    if(currentRemoval(context)){
      removalImpact.textContent=error.message;
      removalButton.textContent='Conferir impacto';
      removalButton.disabled=false;
    }
  }
}

removalCancel.addEventListener('click',()=>removalDialog.close());
removalDialog.addEventListener('cancel',event=>{if(removalContext?.saving)event.preventDefault();});
removalTarget.addEventListener('change',()=>{
  removalContext.quote=null;
  removalImpact.textContent='';
  removalButton.textContent='Conferir impacto';
});

removalForm.addEventListener('submit',async event=>{
  event.preventDefault();
  const context=removalContext;
  if(!context||!currentRemoval(context)||removalButton.disabled)return;
  if(!context.ready){await loadRemovalImpact(context);return;}
  const target=removalTarget.disabled?null:Number(removalTarget.value);
  if(target===0)return;
  const confirming=Boolean(context.quote);
  removalButton.disabled=true;
  removalTarget.disabled=true;
  context.saving=confirming;
  removalCancel.disabled=confirming;
  let reload=false;
  removalImpact.textContent='Consultando vínculos…';
  try{
    if(confirming){
      await saveCommand(removalForm,'category-removal',{
        category_id:context.item.id,target_category_id:target,expected_signature:context.quote.signature,
        ...(Object.keys(removalChildTargets()).length?{child_targets:removalChildTargets()}:{})
      });
      if(!currentRemoval(context))return;
      const catalogOpening=catalogVersion;
      removalDialog.close();
      await loadLists(true);
      if(workspace!==context.owner||accessGeneration!==context.session)return;
      if(catalogVersion!==catalogOpening||removalDialog.open){
        window.dispatchEvent(new CustomEvent('terakron:catalog-changed'));
        return;
      }
      await openCatalog('categories');
      window.dispatchEvent(new CustomEvent('terakron:catalog-changed'));
      status(target===null?'Cadastro excluído.':'Vínculos transferidos e cadastro de origem excluído.');
      return;
    }
    const quote=await requestRemovalImpact(context,target);
    if(!currentRemoval(context))return;
    const summary=document.createElement('p');
    summary.textContent='Destinar a '+removalTarget.selectedOptions[0].textContent+'.';
    const list=document.createElement('ul');
    for(const [label,count] of Object.entries(quote.counts)){
      const item=document.createElement('li');item.textContent=label+': '+count;list.append(item);
    }
    for(const child of quote.children){
      const item=document.createElement('li');
      item.textContent=child.name+' passará para '+quote.target+' com '+child.entries+
        (child.entries===1?' lançamento.':' lançamentos.');
      list.append(item);
    }
    removalImpact.replaceChildren(summary,list);
    context.quote=quote;
    removalButton.textContent='Transferir e excluir';
  }catch(error){
    if(currentRemoval(context)){
      if(confirming&&error.status===400){
        removalTarget.disabled=target===null;
        reload=true;
        await loadRemovalImpact(context,error.message);
      }else removalImpact.textContent=error.message;
    }else if(workspace===context.owner&&!removalDialog.open&&confirming){
      status(error.message);
    }
  }finally{
    context.saving=false;
    if(currentRemoval(context)){
      removalCancel.disabled=false;
      if(!reload){
        removalButton.disabled=false;
        removalTarget.disabled=target===null;
      }
    }
  }
});

// Compact row actions reuse existing buttons, permissions and event handlers.
(() => {
  const media=matchMedia('(max-width:600px)');
  let openInvoiceMenu=null;
  function compact(menu){return media.matches||menu.classList.contains('invoice-row-menu');}
  function prepareCompactMenuOpen(menu){
    if(!compact(menu)||menu.open)return;
    for(const other of document.querySelectorAll('.mobile-row-actions[open]')){
      if(other!==menu&&compact(other))other.open=false;
    }
    openInvoiceMenu=menu;
  }
  function positionInvoiceMenu(menu){
    if(media.matches&&menu?.closest('table')?.id==='entries'){
      positionStatementMenu(menu);return;
    }
    if(!menu?.isConnected||!menu.open||media.matches)return;
    const summary=menu.firstElementChild,list=summary.nextElementSibling;
    const anchor=summary.getBoundingClientRect();
    const left=Math.max(8,Math.min(anchor.right-list.offsetWidth,innerWidth-list.offsetWidth-8));
    const top=anchor.bottom+list.offsetHeight+12<=innerHeight
      ?anchor.bottom+4:Math.max(8,anchor.top-list.offsetHeight-4);
    list.style.left=left+'px';
    list.style.top=top+'px';
  }
  function positionStatementMenu(menu){
    if(!menu?.isConnected||!menu.open||!media.matches)return;
    const summary=menu.firstElementChild,list=summary.nextElementSibling;
    const anchor=summary.getBoundingClientRect();
    const left=Math.max(8,Math.min(anchor.right-list.offsetWidth,innerWidth-list.offsetWidth-8));
    const viewport=window.visualViewport;
    const viewportTop=viewport?.offsetTop||0;
    const viewportBottom=viewportTop+(viewport?.height||innerHeight);
    const nav=document.querySelector('#workspace .workspace-nav');
    const navTop=nav&&getComputedStyle(nav).display!=='none'?nav.getBoundingClientRect().top:viewportBottom;
    const bottom=Math.min(viewportBottom-8,navTop>0?navTop-8:viewportBottom-8);
    if(anchor.top>=bottom||anchor.bottom<=viewportTop){menu.open=false;return;}
    list.style.maxHeight=Math.max(28,bottom-viewportTop-8)+'px';
    const top=anchor.bottom+list.offsetHeight+4<=bottom?anchor.bottom+4:
      Math.max(viewportTop+8,Math.min(anchor.top-list.offsetHeight-4,bottom-list.offsetHeight));
    list.style.left=left+'px';
    list.style.top=top+'px';
  }
  function placeQuickEdit(menu){
    const edit=menu.quickEdit;
    if(!edit)return;
    if(media.matches)menu.lastElementChild.insertBefore(edit,menu.editNext);
    else menu.before(edit);
  }
  function decorate(table){
    for(const host of table.querySelectorAll('td.table-actions,.invoice-actions')){
      if(host.querySelector(':scope > .mobile-row-actions'))continue;
      const buttons=[...host.children].filter(node=>node.tagName==='BUTTON');
      if(!buttons.length)continue;
      const menu=document.createElement('details');menu.className='mobile-row-actions';
      const invoice=host.classList.contains('invoice-actions');
      if(invoice)menu.classList.add('invoice-row-menu');
      const summary=document.createElement('summary');summary.textContent='⋮';
      summary.setAttribute('aria-label','Ações do lançamento');
      summary.addEventListener('click',()=>prepareCompactMenuOpen(menu));
      const list=document.createElement('div');list.className='mobile-row-action-list';
      for(const button of buttons){
        const label=document.createElement('span');label.className='mobile-action-label';
        label.dataset.fullLabel=button.getAttribute('aria-label')||button.title||'Ação';
        label.dataset.shortLabel=host.closest('table')?.id==='entries'?(label.dataset.fullLabel.startsWith('Clonar')?'Clonar lançamento':label.dataset.fullLabel.replace(/^(Editar|Copiar|Excluir)(?:\s.+)?$/,'$1')):label.dataset.fullLabel;
        label.textContent=media.matches?label.dataset.shortLabel:label.dataset.fullLabel;
        button.append(label);list.append(button);
        button.addEventListener('click',()=>{
          if(!compact(menu))return;
          menu.open=false;
          if(list.contains(button)&&document.activeElement===button)summary.focus();
        });
      }
      menu.append(summary,list);menu.open=!compact(menu);host.append(menu);
      if(invoice){
        menu.quickEdit=list.querySelector('[data-invoice-quick-edit]');
        menu.editNext=menu.quickEdit?.nextElementSibling||null;
        placeQuickEdit(menu);
      for(const label of menu.querySelectorAll('.mobile-action-label'))label.textContent=media.matches?label.dataset.shortLabel:label.dataset.fullLabel;
      }
      menu.addEventListener('toggle',()=>{
        if(menu.open&&compact(menu))openInvoiceMenu=menu;
        else if(openInvoiceMenu===menu)openInvoiceMenu=null;
        if(!menu.open||!compact(menu))return;
        for(const other of document.querySelectorAll('.mobile-row-actions[open]')){
          if(other!==menu&&compact(other))other.open=false;
        }
        if(invoice||host.closest('table')?.id==='entries')positionInvoiceMenu(menu);
      });
      menu.addEventListener('keydown',event=>{if(event.key==='Escape'){menu.open=false;summary.focus();event.preventDefault();event.stopPropagation();}});
    }
  }
  for(const table of [byId('entries'),byId('card-statement')]){
        new MutationObserver(records=>{
      const scopes=new Set();
      for(const record of records){
        if(!record.addedNodes.length)continue;
        if(record.target===table.tBodies[0]){
          for(const row of record.addedNodes)if(row.nodeName==='TR')scopes.add(row);
        }else if([...record.addedNodes].some(node=>node.nodeName==='BUTTON'||node.nodeName==='TD')){
          const row=record.target.closest('tr');
          if(row)scopes.add(row);
        }
      }
      for(const row of scopes)decorate(row);
    }).observe(table.tBodies[0],{childList:true,subtree:true});decorate(table);
  }
  document.addEventListener('pointerdown',event=>{
    if(openInvoiceMenu?.open&&!openInvoiceMenu.contains(event.target))openInvoiceMenu.open=false;
  });
  const updateInvoiceMenu=()=>positionInvoiceMenu(openInvoiceMenu);
  window.addEventListener('scroll',updateInvoiceMenu,true);
  window.addEventListener('resize',updateInvoiceMenu);
  window.visualViewport?.addEventListener('resize',updateInvoiceMenu);
  window.visualViewport?.addEventListener('scroll',updateInvoiceMenu);
  media.addEventListener('change',()=>{
    for(const menu of document.querySelectorAll('.mobile-row-actions')){
      menu.open=!compact(menu);
      placeQuickEdit(menu);
      for(const label of menu.querySelectorAll('.mobile-action-label'))label.textContent=media.matches?label.dataset.shortLabel:label.dataset.fullLabel;
    }
  });
})();

// Wealth uses registered account balances, never fabricated market valuations.
let wealthHistoryGeneration=0,wealthHistoryRequest=null;
const wealthHistoryButton=document.createElement('button');wealthHistoryButton.id='wealth-history-open';wealthHistoryButton.type='button';wealthHistoryButton.className='icon';wealthHistoryButton.textContent='↗';wealthHistoryButton.title='Evolução patrimonial';wealthHistoryButton.setAttribute('aria-label','Evolução patrimonial');wealthHistoryButton.setAttribute('aria-haspopup','dialog');
byId('ledger-title').parentElement.querySelector('.toolbar').append(wealthHistoryButton);
function clearWealthHistory(){
  wealthHistoryGeneration++;
  wealthHistoryRequest?.abort();
  wealthHistoryRequest=null;
  delete byId('wealth-history-chart').wealthRows;
  renderWealthComparison(null);
  byId('wealth-history-rows').replaceChildren();byId('wealth-history-chart').replaceChildren();drawMonthlyFlows([]);byId('wealth-history-basis').textContent='';byId('wealth-history-message').textContent='';
}
function renderWealthComparison(comparison) {
  const rows = byId('wealth-comparison-rows');
  rows.replaceChildren();
  byId('wealth-comparison').hidden = !comparison;
  if (!comparison) return;
  const asOf = comparison.as_of.split('-').reverse().join('/');
  byId('wealth-comparison-basis').textContent =
    'O saldo projetado parte do realizado em ' + asOf + ' e inclui os lançamentos previstos até o fim de cada mês.';
  for (const item of comparison.rows) {
    const row = rows.insertRow();
    const month = new Date(item.month + '-01T12:00:00Z');
    const label = month.toLocaleDateString('pt-BR', {month: 'long', timeZone: 'UTC'});
    row.insertCell().textContent = label[0].toUpperCase() + label.slice(1) + ' ' + item.month.slice(0, 4);
    for (const cents of [item.realized, item.planned, item.projected]) {
      const cell = row.insertCell();
      if (cents === null) cell.textContent = '—';
      else signed(cents, cell);
    }
  }
}
// P_RELATORIO_PATRIMONIO_01 (11/12/2026): patrimônio mês a mês por natureza (consolidado).
function renderWealthComposition(composition){
  const box=byId('wealth-composition');if(!box)return;
  const body=byId('wealth-composition-rows');body.replaceChildren();
  box.hidden=!composition?.rows?.length;if(box.hidden)return;
  byId('wealth-composition-basis').textContent=composition.basis;
  for(const row of composition.rows){
    const tr=body.insertRow();tr.insertCell().textContent=row.month.split('-').reverse().join('/')+(row.partial?' · parcial':'');
    for(const key of ['accounts_cents','investments_cents','cards_cents','net_cents']){const cell=tr.insertCell();if(row[key]===null)cell.textContent='Sem cobertura';else signed(row[key],cell);}
  }
}function drawWealthHistory(rows){
  const host=byId('wealth-history-chart');host.wealthRows=rows;host.replaceChildren();
  const known=rows.filter(r=>r.cents!==null);if(!known.length)return;
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');const width=Math.max(250,Math.round(host.getBoundingClientRect().width));svg.setAttribute('viewBox','0 0 '+width+' 190');svg.setAttribute('role','img');svg.setAttribute('aria-label','Evolução dos saldos realizados; os valores e períodos sem cobertura estão na tabela abaixo.');
  const low=Math.min(0,...known.map(r=>r.cents)),high=Math.max(0,...known.map(r=>r.cents)),range=high-low||1;
  const y=value=>160-(value-low)/range*135;
  const zero=document.createElementNS(ns,'path');zero.setAttribute('d',`M68 ${y(0)}H${width-28}`);zero.setAttribute('stroke','currentColor');zero.setAttribute('opacity','.25');svg.append(zero);
  const label=(x,y,value,anchor)=>{
    const text=document.createElementNS(ns,'text');
    text.setAttribute('x',x);text.setAttribute('y',y);
    text.setAttribute('text-anchor',anchor);text.setAttribute('fill','currentColor');
    text.setAttribute('font-size','11');text.textContent=value;svg.append(text);
  };
  const axisValue=new Intl.NumberFormat('pt-BR',{notation:'compact',maximumFractionDigits:2});
  for(let i=0;i<=4;i++){
    const value=low+i*(high-low)/4;
    if(high!==low||i===0)label(63,y(value)+4,'R$ '+axisValue.format(value/100),'end');
  }
  const pointX=index=>rows.length===1?(width+46)/2:72+index*(width-100)/(rows.length-1);
  const stride=Math.max(1,Math.ceil((rows.length-1)/Math.max(1,Math.floor((width-100)/49))));
  rows.forEach((row,index)=>{
    if(index===rows.length-1||(index%stride===0&&index<=rows.length-1-stride))
      label(pointX(index),183,row.month.split('-').reverse().join('/'),'middle');
  });
  let path='';rows.forEach((row,index)=>{if(row.cents===null){path+=' ';return;}const x=pointX(index),dot=document.createElementNS(ns,'circle');dot.setAttribute('cx',x);dot.setAttribute('cy',y(row.cents));dot.setAttribute('r','3');dot.setAttribute('fill',row.cents<0?'#b91c1c':'currentColor');const title=document.createElementNS(ns,'title');title.textContent=row.month.split('-').reverse().join('/')+': '+money.format(row.cents/100);dot.append(title);svg.append(dot);path+=(index===0||rows[index-1].cents===null?'M':'L')+x+' '+y(row.cents);});
  const line=document.createElementNS(ns,'path');line.setAttribute('d',path);line.setAttribute('fill','none');line.setAttribute('stroke','currentColor');line.setAttribute('stroke-width','2');svg.prepend(line);host.append(svg);
}
function drawMonthlyFlows(rows){
  const host=byId('monthly-flows-chart');
  const body=byId('monthly-flows-rows');
  host.replaceChildren();body.replaceChildren();
  const values=rows.flatMap(row=>[row.income,row.expense]).filter(Number.isFinite);
  if(!values.length)return;
  const width=Math.max(Math.round(host.getBoundingClientRect().width),rows.length*35+65), height=173;
  const min=Math.min(0,...values),max=Math.max(0,...values);
  const span=max-min||1;
  const y=value=>135-(value-min)*108/span;
  const step=(width-64)/rows.length;
  const bar=Math.min(14,(step-5)/2);
  const ns='http://www.w3.org/2000/svg';
  const chart=document.createElementNS(ns,'svg');
  chart.setAttribute('viewBox','0 0 '+width+' '+height);
  chart.style.minWidth=width+'px';
  chart.setAttribute('role','img');
  chart.setAttribute('aria-label','Barras mensais de receitas e despesas realizadas. Valores exatos na tabela.');
  const add=(name,attrs,label)=>{
    const node=document.createElementNS(ns,name);
    for(const [key,value] of Object.entries(attrs))node.setAttribute(key,value);
    if(label!==undefined)node.textContent=label;
    chart.append(node);return node;
  };
  const compact=new Intl.NumberFormat('pt-BR',{notation:'compact',maximumFractionDigits:1});
  for(const value of new Set([min,0,max,Math.round((max+min)/2)])){
    add('line',{x1:62,x2:width,y1:y(value),y2:y(value),stroke:'currentColor',opacity:value===0?.45:.15});
    add('text',{x:58,y:y(value)+3,fill:'currentColor','text-anchor':'end','font-size':10},'R$ '+compact.format(value/100));
  }
  rows.forEach((row,index)=>{
    const x=62+step*(index+.5);
    const month=row.month.split('-').reverse().join('/');
    if(rows.length<=12||index%3===0||index===rows.length-1)
      add('text',{x,y:158,'text-anchor':'middle',fill:'currentColor','font-size':10},month);
    const tr=body.insertRow();
    tr.insertCell().textContent=month+(row.partial?' · parcial':'');
    for(const [offset,key,label] of [[-bar,'income','Receitas'],[0,'expense','Despesas']]){
      const value=row[key];
      const cell=tr.insertCell();
      if(!Number.isFinite(value)){cell.textContent='Sem cobertura';continue;}
      signed(value,cell);
      if(value===0)continue;
      const mark=add('rect',{x:x+offset,y:Math.min(y(value),y(0)),width:bar-1,height:Math.abs(y(value)-y(0)),class:'monthly-flow-'+(value<0?'negative':key)});
      const title=document.createElementNS(ns,'title');
      title.textContent=month+' · '+label+': '+money.format(value/100);
      mark.append(title);
    }
  });
  host.append(chart);
}

async function loadWealthHistory(){
  if(!workspace)return;
  wealthHistoryRequest?.abort();
  const controller=new AbortController();
  wealthHistoryRequest=controller;
  const owner=workspace,generation=++wealthHistoryGeneration,month=byId('wealth-history-month').value,account=Array.from(byId('wealth-history-account').querySelectorAll('input[data-id]:checked'),el=>el.dataset.id).join(',');
  byId('wealth-history-message').textContent='Carregando evolução…';
  try{
    const result=await api(`/api/workspaces/${owner}/wealth-history?${new URLSearchParams({month,start_month:byId('wealth-history-start').value,account_id:account})}`,undefined,controller.signal);
    if(owner!==workspace||generation!==wealthHistoryGeneration||!byId('wealth-history-dialog').open)return;
    const select=byId('wealth-history-account');
    if(!select.childElementCount){
      for(const a of [{id:null,name:'Consolidado',active:true},...result.accounts]){
        const label=document.createElement('label'),check=document.createElement('input');
        check.type='checkbox';if(a.id)check.dataset.id=a.id;else check.checked=true;
        const text=a.name+(a.active?'':' (inativa)');
        label.append(check,a.id?accountBankIdentity(statementAccounts.get(a.name)||a.name,text):text);select.append(label);
      }
    }
    byId('wealth-history-rows').replaceChildren();
    for(const row of result.rows){const tr=document.createElement('tr');const td=document.createElement('td');td.textContent=row.month.split('-').reverse().join('/');tr.append(td);const amount=document.createElement('td');if(row.cents===null)amount.textContent='Sem cobertura';else signed(row.cents,amount);tr.append(amount);const coverage=document.createElement('td');coverage.textContent=row.cents===null?'Saldo inicial desconhecido ou controle ainda não iniciado':row.partial?'Até '+row.day.split('-').reverse().join('/'):'Fechamento do mês';tr.append(coverage);byId('wealth-history-rows').append(tr);}
    byId('wealth-history-message').textContent=result.warning||(!result.accounts.length?'Nenhuma conta cadastrada.':account?'Evolução da conta selecionada.':'Evolução consolidada das contas registradas.');byId('wealth-history-basis').textContent=result.basis;drawWealthHistory(result.rows);drawMonthlyFlows(result.rows);
    renderWealthComparison(result.comparison);
    renderWealthComposition(result.composition);
  }catch(error){if(owner===workspace&&generation===wealthHistoryGeneration&&byId('wealth-history-dialog').open){byId('wealth-history-message').textContent=error.message;if(error.status===401)resetSession();}}
  finally{if(wealthHistoryRequest===controller)wealthHistoryRequest=null;}
}
wealthHistoryButton.addEventListener('click',()=>{clearWealthHistory();byId('wealth-account-picker').open=false;byId('wealth-history-account').replaceChildren();byId('wealth-account-summary').textContent='Contas · Consolidado';byId('wealth-history-month').value=byId('month').value||currentFinanceDay().slice(0,7);const [year,month]=byId('wealth-history-month').value.split('-').map(Number);
  const start=new Date(year,month-12,1);
  byId('wealth-history-start').value=String(start.getFullYear()).padStart(4,'0')+'-'+String(start.getMonth()+1).padStart(2,'0');
  byId('wealth-history-dialog').showModal();loadWealthHistory();});
byId('wealth-history-form').addEventListener('submit',event=>{event.preventDefault();byId('wealth-account-picker').open=false;loadWealthHistory();});
byId('wealth-history-account').addEventListener('change',e=>{
  const panel=e.currentTarget;
  if(!e.target.dataset.id){panel.querySelectorAll('[data-id]').forEach(c=>c.checked=false);}
  panel.querySelector('input').checked=!panel.querySelector('[data-id]:checked');
  const chosen=panel.querySelectorAll('[data-id]:checked');
  const summary=byId('wealth-account-summary');
  summary.replaceChildren();
  if(!chosen.length)summary.textContent='Consolidado';
  chosen.forEach((box,index)=>{
    if(index)summary.append(' + ');
    summary.append(box.parentElement.querySelector('.account-bank-identity').cloneNode(true));
  });
});
byId('wealth-history-dialog').addEventListener('keydown',event=>{
  const picker=byId('wealth-account-picker');
  if(event.key==='Escape'&&picker.open){event.preventDefault();picker.open=false;byId('wealth-account-summary').focus();}
});
byId('wealth-history-dialog').addEventListener('close',()=>{if(!byId('wealth-history-dialog').open)clearWealthHistory();});
window.addEventListener('resize',()=>{const host=byId('wealth-history-chart');if(byId('wealth-history-dialog').open&&host.wealthRows&&host.querySelector('svg')){drawWealthHistory(host.wealthRows);drawMonthlyFlows(host.wealthRows);}});
window.addEventListener('terakron:workspace',clearWealthHistory);


let budgetSuggestionRequest=null,budgetSuggestionResult=null,budgetBalanceRequest=null;
function resetBudgetSuggestion(){
 budgetSuggestionRequest?.abort();budgetSuggestionRequest=null;budgetSuggestionResult=null;
 byId('budget-suggestion').open=false;byId('budget-suggest-status').textContent='';
 byId('budget-suggest-samples').replaceChildren();byId('budget-suggest-apply').disabled=true;
 byId('budget-suggest-load').disabled=false;
}
function clearBudgetBalance(){
  budgetBalanceRequest?.abort();
  budgetBalanceRequest=null;
  byId('budget-comparison-chart').replaceChildren();
  byId('budget-balance-table').tBodies[0].replaceChildren();
  byId('budget-balance-status').textContent='';
}
function clearBudgetAdditions(){resetBudgetSuggestion();byId('budget-balance-dialog').close();clearBudgetBalance();}
byId('budget-dialog').addEventListener('close',event=>{if(!event.currentTarget.open)resetBudgetSuggestion();});
window.addEventListener('terakron:workspace',clearBudgetAdditions);
byId('budget-suggest-load').addEventListener('click',async event=>{
 const f=byId('budget-form'),owner=workspace,category=f.elements.category_id.value,month=f.elements.month.value,button=event.currentTarget;
 budgetSuggestionRequest?.abort();
 const request=budgetSuggestionRequest=new AbortController();
 const current=()=>workspace===owner&&budgetSuggestionRequest===request&&byId('budget-dialog').open;
 budgetSuggestionResult=null;byId('budget-suggest-apply').disabled=true;byId('budget-suggest-samples').replaceChildren();byId('budget-suggest-status').textContent='Consultando histórico…';button.disabled=true;
 try{
  const result=await api(`/api/workspaces/${owner}/budget-suggestion/${month}?category_id=${category}${budgetTargetDraft?.kind?'&kind='+budgetTargetDraft.kind:''}`,undefined,request.signal);
  if(!current())return;
  budgetSuggestionResult={...result,workspace:owner};
  for(const sample of result.samples){const item=document.createElement('li');item.append(sample.month.split('-').reverse().join('/')+' · ');const value=document.createElement('span');if(sample.covered)signed(sample.actual,value);else value.textContent='Sem cobertura completa';item.append(value);byId('budget-suggest-samples').append(item);}
  const output=byId('budget-suggest-status');output.textContent=`${result.covered_months}/3 meses com cobertura. `+(result.suggested_cents===null?'Sem histórico suficiente para sugerir.':`Sugestão: ${money.format(result.suggested_cents/100)}. `)+result.note;
  byId('budget-suggest-apply').disabled=result.suggested_cents===null;
 }catch(error){if(current()&&!request.signal.aborted)byId('budget-suggest-status').textContent=error.message;}
 finally{if(budgetSuggestionRequest===request){budgetSuggestionRequest=null;button.disabled=false;}}
});
byId('budget-suggest-apply').addEventListener('click',()=>{
 const result=budgetSuggestionResult,f=byId('budget-form');if(!result||result.workspace!==workspace||String(result.category_id)!==f.elements.category_id.value||result.month!==f.elements.month.value||result.suggested_cents===null)return;
 f.elements.amount.value=(result.suggested_cents/100).toFixed(2).replace('.',',');f.elements.amount.dispatchEvent(new Event('input',{bubbles:true}));byId('budget-suggest-status').textContent='Valor preenchido. Confira o alcance e salve a meta se desejar.';
});
const budgetBalanceButton=document.createElement('button');budgetBalanceButton.id='budget-balance-open';budgetBalanceButton.type='button';budgetBalanceButton.className='icon';budgetBalanceButton.textContent='▥';budgetBalanceButton.title='Balanço e gráfico mensal';budgetBalanceButton.setAttribute('aria-label','Balanço e gráfico mensal');budgetBalanceButton.setAttribute('aria-haspopup','dialog');byId('new-category').before(budgetBalanceButton);
function drawBudgetComparison(summary){
 const host=byId('budget-comparison-chart');host.replaceChildren();const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 600 230');svg.setAttribute('role','img');svg.setAttribute('aria-label','Comparação gráfica de metas e realizados. Valores e cobertura na tabela.');
 const values=[summary.income.planned,summary.income.actual,summary.expense.planned,summary.expense.actual,summary.balance.planned||0,summary.balance.actual],maximum=Math.max(1,...values.map(Math.abs));
 const groups=[['Receitas',summary.income],['Despesas',summary.expense],['Saldo',summary.balance]];
 groups.forEach(([label,row],index)=>{const y=25+index*70,title=document.createElementNS(ns,'text');title.setAttribute('x','8');title.setAttribute('y',y);title.setAttribute('font-size','12');title.textContent=label;svg.append(title);
  for(const [part,amount] of [['Meta',row.planned],['Realizado',row.actual]]){if(amount===null)continue;const lineY=y+(part==='Meta'?8:27),bar=document.createElementNS(ns,'rect');bar.setAttribute('x','110');bar.setAttribute('y',lineY);bar.setAttribute('width',Math.abs(amount)/maximum*300);bar.setAttribute('height','12');bar.setAttribute('fill',part==='Meta'?'#cbd5d1':amount<0?'#b91c1c':'var(--workspace-accent)');svg.append(bar);const text=document.createElementNS(ns,'text');text.setAttribute('x','420');text.setAttribute('y',lineY+10);text.setAttribute('font-size','11');text.setAttribute('fill',amount<0?'#b91c1c':'currentColor');text.textContent=part+(part==='Meta'&&row.complete===false?' parcial':'')+': '+money.format(amount/100);svg.append(text);}
 });host.append(svg);
}
budgetBalanceButton.addEventListener('click',async()=>{
 const owner=workspace,month=byId('budget-month').value,dialog=byId('budget-balance-dialog');
 if(!owner||dialog.open)return;
 clearBudgetBalance();
 const request=budgetBalanceRequest=new AbortController();
 const current=()=>owner===workspace&&budgetBalanceRequest===request&&dialog.open;
 byId('budget-balance-status').textContent='Carregando balanço…';dialog.showModal();
 try{const report=await api(`/api/workspaces/${owner}/budget/${month}`,undefined,request.signal);if(!current())return;
  const summary=report.summary;if(!summary)throw new Error('Resumo indisponível nesta consulta.');
  byId('budget-balance-status').textContent=month.split('-').reverse().join('/')+' · Orçado e realizado do mês.';
  for(const [label,row] of [['Receitas',summary.income],['Despesas',summary.expense],['Saldo',summary.balance]]){const tr=document.createElement('tr');tr.insertCell().textContent=label;const target=tr.insertCell();if(row.planned===null)target.textContent='Sem meta completa';else{signed(row.planned,target);if(row.complete===false)target.prepend('Parcial: ');}signed(row.actual,tr.insertCell());const delta=tr.insertCell();if(row.planned===null||row.complete===false)delta.textContent='—';else signed(row.actual-row.planned,delta);byId('budget-balance-table').tBodies[0].append(tr);}
  drawBudgetComparison(summary);
 }catch(error){if(current())byId('budget-balance-status').textContent=error.message;}
 finally{if(budgetBalanceRequest===request)budgetBalanceRequest=null;}
});
byId('budget-balance-dialog').addEventListener('close',event=>{if(!event.currentTarget.open)clearBudgetBalance();});

let secondFactorFlow=null,secondFactorLogin=null,factorStatusRequest=null;
function resetFactorStatus(){
 factorStatusRequest?.abort();factorStatusRequest=null;
 byId('profile-factor-status').textContent='';
 byId('profile-trusted-devices').replaceChildren();
 byId('profile-trusted-message').textContent='';
 byId('profile-trusted-revoke-all').hidden=true;
 byId('profile-trusted-revoke-all').disabled=false;
}
function clearSecondFactorDrafts(){
 secondFactorFlow=null;secondFactorLogin=null;resetFactorStatus();byId('factor-login-dialog').close();
 for(const id of ['profile-factor-start','profile-factor-disable','profile-factor-proof','factor-login-form']){byId(id).reset();byId(id).querySelector('.form-error').hidden=true;}
 byId('profile-factor-secret').value='';byId('profile-factor-backup-codes').textContent='';byId('profile-factor-backups').hidden=true;byId('profile-factor-proof').hidden=true;byId('profile-factor-secret-field').hidden=true;
}
async function loadSecondFactorStatus(){
 const owner=workspace,session=accessGeneration,dialog=byId('profile-dialog');
 if(!owner||!dialog.open)return;
 resetFactorStatus();
 const request=factorStatusRequest=new AbortController();
 const current=()=>owner===workspace&&session===accessGeneration&&factorStatusRequest===request&&dialog.open;
 byId('profile-factor-status').textContent='Consultando segurança do acesso…';
 try{const result=await api('/api/beta/factor-status',{},request.signal);if(!current())return;
  byId('profile-factor-status').textContent=result.method?`${result.method==='totp'?'Aplicativo autenticador':'Código por e-mail'} ativo. ${result.backup_codes_remaining} código(s) de recuperação disponível(is).`:'Autenticação adicional desativada. A ativação é opcional.';
  byId('profile-factor-start').hidden=Boolean(result.method);byId('profile-factor-disable').hidden=!result.method;
  for(const radio of byId('profile-factor-methods').querySelectorAll('[name=method]')){radio.disabled=Boolean(result.method)||(radio.value==='email'&&!result.email_available);if(result.method)radio.checked=radio.value===result.method;}
  if(!result.method&&!byId('profile-factor-methods').querySelector('[name=method]:checked:not(:disabled)'))byId('profile-factor-methods').querySelector('[value=totp]').checked=true;
  const list=byId('profile-trusted-devices');list.replaceChildren();
  const format=value=>new Date(value*1000).toLocaleDateString('pt-BR',{timeZone:'America/Sao_Paulo'});
  for(const device of result.trusted_devices||[]){const li=document.createElement('li');li.className='catalog-item';const text=document.createElement('span');text.textContent=`Reconhecido em ${format(device.created)} · válido até ${format(device.expires)}`;const revoke=document.createElement('button');revoke.type='button';revoke.className='icon';revoke.textContent='×';revoke.setAttribute('aria-label','Revogar confiança deste navegador');revoke.addEventListener('click',()=>revokeBrowserTrust(device.id,revoke));li.append(text,revoke);list.append(li);}
  byId('profile-trusted-message').textContent=result.trusted_devices_more?'Mostrando os 50 mais recentes. Revogar todos inclui os demais.':list.childElementCount?'A confiança pode ser revogada a qualquer momento.':'Nenhum navegador confiável ativo.';
  byId('profile-trusted-revoke-all').hidden=!list.childElementCount;
 }catch(error){if(current()){byId('profile-factor-status').textContent=error.message;byId('profile-factor-start').hidden=true;byId('profile-factor-disable').hidden=true;}}
 finally{if(factorStatusRequest===request)factorStatusRequest=null;}
}
function showSecondFactorFlow(result){
 secondFactorFlow={...result,workspace};byId('profile-factor-proof').reset();byId('profile-factor-proof').hidden=false;setFactorCodeMode(byId('profile-factor-proof'));byId('profile-factor-use-recovery').hidden=result.purpose!=='disable';
 byId('profile-factor-secret').value=result.secret||'';byId('profile-factor-secret-field').hidden=!result.secret;
 byId('profile-factor-instructions').textContent=result.purpose==='disable'?(result.method==='totp'?'Informe o código atual do aplicativo ou um código de recuperação salvo.':'Informe o código enviado por e-mail ou use um código de recuperação salvo.'):(result.method==='totp'?'Adicione a chave ao seu aplicativo autenticador e digite o código de seis dígitos para ativar.':'Enviamos um código de seis dígitos ao seu e-mail confirmado. Digite-o para ativar.');
 if(result.method==='email'&&result.mail_sent===false)byId('profile-factor-instructions').textContent='O envio está indisponível. Para desativar, use um código de recuperação salvo. O método continua ativo.';
 byId('profile-factor-proof').elements.code.focus();
}
for(const [formId,path] of [['profile-factor-start','/api/beta/factor-setup'],['profile-factor-disable','/api/beta/factor-disable']]){
 const form=byId(formId);
 bindSubmit(form,async (data,restoreControls)=>{
   const result=await profileDialogRequest(path,data,restoreControls);
   if(!result)return;
   form.elements.password.value='';
   showSecondFactorFlow(result);
 });
}
bindSubmit(byId('profile-factor-proof'),async data=>{
 const flow=secondFactorFlow;if(!flow||flow.workspace!==workspace)throw new Error('Comece a confirmação novamente.');
 const result=await api('/api/beta/factor-confirm',{flow:flow.flow,code:data.code,recovery:Boolean(data.recovery)});if(secondFactorFlow!==flow||flow.workspace!==workspace)return;
 secondFactorFlow=null;byId('profile-factor-proof').hidden=true;byId('profile-factor-proof').reset();byId('profile-factor-secret').value='';byId('profile-factor-secret-field').hidden=true;
 if(result.backup_codes){byId('profile-factor-backup-codes').textContent=result.backup_codes.join('\n');byId('profile-factor-backups').hidden=false;}
 else{byId('profile-factor-backups').hidden=true;byId('profile-factor-backup-codes').textContent='';}
 await loadSecondFactorStatus();
});
function setFactorCodeMode(form){const recovery=form.elements.recovery.checked,code=form.elements.code;code.value='';code.pattern=recovery?'[A-Fa-f0-9-]{16,19}':'[0-9]{6}';code.minLength=recovery?16:6;code.maxLength=recovery?19:6;code.inputMode=recovery?'text':'numeric';code.focus();}
byId('profile-factor-proof').elements.recovery.addEventListener('change',()=>setFactorCodeMode(byId('profile-factor-proof')));
byId('factor-login-form').elements.recovery.addEventListener('change',()=>setFactorCodeMode(byId('factor-login-form')));
function openSecondFactorLogin(result,generation){
 secondFactorLogin={...result,generation};byId('password').value='';const f=byId('factor-login-form');f.reset();f.querySelector('.form-error').hidden=true;setFactorCodeMode(f);
 f.elements.trust_days.disabled=true;
 byId('factor-login-instructions').textContent=result.method==='totp'?'Digite o código de seis dígitos do seu aplicativo autenticador.':result.mail_sent===false?'O envio do e-mail está indisponível. Use um código de recuperação salvo ou tente novamente mais tarde.':'Digite o código de seis dígitos enviado ao seu e-mail confirmado.';
 byId('factor-login-dialog').showModal();f.elements.code.focus();
}
bindSubmit(byId('factor-login-form'),async data=>{
 const context=secondFactorLogin;if(!context)throw new Error('Entre com sua senha novamente.');
 const result=await api('/api/beta/factor-login',{challenge:context.challenge,code:data.code,recovery:Boolean(data.recovery),trust_days:data.trust_browser?Number(data.trust_days):0});if(secondFactorLogin!==context||context.generation!==accessGeneration)return;
 secondFactorLogin=null;byId('factor-login-dialog').close();byId('factor-login-form').reset();await enterWorkspace(result);
});
byId('factor-login-dialog').addEventListener('close',()=>{if(secondFactorLogin){secondFactorLogin=null;accessGeneration++;}byId('factor-login-form').reset();});
byId('profile-dialog').addEventListener('close',event=>{
 if(event.currentTarget.open)return;
 resetFactorStatus();
 secondFactorFlow=null;
 for(const id of ['profile-factor-start','profile-factor-disable','profile-factor-proof'])byId(id).reset();
 byId('profile-factor-secret').value='';
 byId('profile-factor-secret-field').hidden=true;
 byId('profile-factor-backup-codes').textContent='';
 byId('profile-factor-backups').hidden=true;
 byId('profile-factor-proof').hidden=true;
});
byId('profile-factor-backups-hide').addEventListener('click',()=>{byId('profile-factor-backup-codes').textContent='';byId('profile-factor-backups').hidden=true;});
window.addEventListener('terakron:workspace',clearSecondFactorDrafts);
byId('factor-login-form').elements.trust_browser.addEventListener('change',()=>{const f=byId('factor-login-form');f.elements.trust_days.disabled=!f.elements.trust_browser.checked;});
async function revokeBrowserTrust(device_id,button){
 const owner=workspace,session=accessGeneration,opening=profileDialogGeneration;
 const current=()=>owner===workspace&&session===accessGeneration&&
   opening===profileDialogGeneration&&byId('profile-dialog').open;
 button.disabled=true;
 try{
  await api('/api/beta/factor-trust-revoke',{device_id});
  if(current())await loadSecondFactorStatus();
 }catch(error){if(current())byId('profile-trusted-message').textContent=error.message;}
 finally{if(current())button.disabled=false;}
}
byId('profile-trusted-revoke-all').addEventListener('click',event=>revokeBrowserTrust('all',event.currentTarget));


{
 const dialog=byId('invest-dialog'), form=byId('invest-form'), choice=byId('invest-action');
 const actions={
  'account-new':['Criar conta de investimento',[]],
  'account-edit':['Editar conta de investimento',['account']],
  'account-archive':['Inativar ou reativar conta',['account']],
  'portfolio-link':['Vincular carteira e conta corrente',['account','name','bank']],
  'asset-add':['Cadastrar ativo',['name','asset_class']],
  'fund-new':['Novo investimento',[]],
  'investment-exit':['Vender ou resgatar investimento',[]],
  'payout-new':['Registrar provento',[]],
  'asset-edit':['Editar ativo',['asset','name','asset_class']],
  'asset-archive':['Inativar ativo',['asset']],
  'position-add':['Registrar posição inicial',['account','asset','day','quantity','average_price']],
  'positions-import':['Importar posições de uma planilha',['account','day']],
  'quote-add':['Registrar cotação manual',['asset','day','price','source']],
  'event-add':['Registrar evento',['account','asset','day','description']],
  'cash':['Consultar fluxo de caixa',['account','month']]
 };
 const labels={account:'Conta de investimento',bank:'Conta corrente vinculada',asset:'Ativo',name:'Nome',asset_class:'Classe',day:'Data',month:'Mês',quantity:'Quantidade na data',average_price:'Preço médio de aquisição em R$',price:'Cotação unitária em R$',source:'Fonte da cotação',description:'Evento'};
 const identifierFields=[['ticker','Código de negociação',20],['isin','ISIN',12],['cnpj','CNPJ do emissor ou fundo',18]];
 const directAccountModes=new Set(['portfolio-link','position-add','positions-import','event-add']);
 let data,accounts,owner,key,signature,fundForm,disposalForm,positionExtra=null,positionsImport=null;
 let portfolioRequest=0,managementRequest=0;
 let portfolioAccounts=[];
 for(const [id,[name]] of Object.entries(actions))choice.add(new Option(name,id));
 function addFundLookup(box){
   const controls=document.createElement('div'),lookup=document.createElement('button'),result=document.createElement('div');
   lookup.type='button';lookup.textContent='Consultar cota na CVM';result.setAttribute('aria-live','polite');
   controls.append(lookup,result);box.append(controls);
   const fields=form.elements;
   let revision=0;
   function reset(){
     revision++;result.replaceChildren();lookup.disabled=false;
     controls.hidden=!data.assets.some(a=>String(a.id)===fields.asset.value&&['Fundo','Fundo de renda fixa','Fundo multimercado','Fundo de ações','Fundo cambial','FMP-FGTS'].includes(a.kind)&&a.cnpj);
   }
   fields.asset.addEventListener('change',reset);fields.day.addEventListener('change',reset);reset();
   async function query(params){
     const generation=++revision, asset=fields.asset.value, day=fields.day.value, scope=workspace;
     const valid=()=>generation===revision&&controls.isConnected&&dialog.open&&scope===workspace&&fields.asset.value===asset&&fields.day.value===day;
     if(day)params.set('ate',day);
     lookup.disabled=true;result.textContent='Consultando a CVM…';
     try{
       const q=await api('/api/workspaces/'+scope+'/investment-fund-quote/'+asset+'?'+params);
       if(!valid())return;
       result.replaceChildren();
       if(q.selecionar){
         const label=document.createElement('label'),select=document.createElement('select');
         label.textContent=q.selecionar==='classe'?'Classe do fundo':'Subclasse';
         select.add(new Option('Selecione',''));for(const option of q.opcoes)select.add(new Option(option||'Sem identificador',option));
         label.append(select);result.append(label);
         select.onchange=()=>{if(select.selectedIndex){params.set(q.selecionar,select.value);query(params)}};
       }else{
         const price=q.valor.replace('.',','),apply=document.createElement('button');
         result.textContent=q.data.split('-').reverse().join('/')+' · R$ '+price+' ';
         apply.type='button';apply.textContent='Usar esta cota';result.append(apply);
         apply.onclick=()=>{if(!valid())return;fields.price.value=price;fields.source.value=['CVM',q.cnpj,q.subclasse].filter(Boolean).join(' · ');fields.day.value=q.data;fields.day.dispatchEvent(new Event('change',{bubbles:true}));result.textContent='Cota preenchida. Confira e salve.'};
       }
     }catch(error){if(valid())result.textContent=error.message}
     finally{if(valid())lookup.disabled=false}
   }
   lookup.onclick=()=>query(new URLSearchParams());
 }
 const current=request=>owner===workspace&&dialog.open&&request===managementRequest;
 function renderFundRegistration(box){
   const make=(tag,text)=>{
     const element=document.createElement(tag);
     if(text!==undefined)element.textContent=text;
     return element;
   };
   const field=(parent,title,name,type='text')=>{
     const label=make('label',title),input=make(type==='select'?'select':'input');
     input.name=name;
     if(type!=='select')input.type=type;
     label.append(input);parent.append(label);return input;
   };
   const status=byId('invest-result'),submit=form.querySelector('.primary');
   const search=make('div'),found=make('section'),facts=make('dl'),fields=make('div');
   const type=field(box,'Tipo de investimento','investment_type','select');
   const progress=make('ol');progress.className='fund-registration-stages';
   progress.setAttribute('aria-label','Etapas de Novo investimento');
   for(const label of ['Operação','Tipo','Ativo e valores','Revisar'])progress.append(make('li',label));
   choice.closest('label').before(progress);
   const typeDetails=make('section');
   typeDetails.className='fund-registration-position';
   box.append(typeDetails);
   const listed=['Ticker ou ISIN','Quantidade negociada','Preço por unidade (R$)'];
   const derivatives=['Código da série','Ativo de referência','Vencimento','Quantidade de contratos','Preço da operação'];
   const privateFields=['Tipo de título','Emissor e CNPJ','Código do ativo ou ISIN, se houver','Vencimento','Indexador ou taxa contratada','Valor aplicado (R$)'];
   const profiles={
     fund:['Fundo de investimentos'],
     stock:['Ação / BDR',listed,'B3 · Ticker ou ISIN e preço negociado na nota.','asset-add'],
     option:['Opção de ação',derivatives,'B3 · Série, vencimento e prêmio da opção.','note'],
     fii:['FII',listed,'B3 e CVM · Ticker ou ISIN para negociação e CNPJ para o cadastro.','asset-add'],
     fiagro:['FIAGRO',listed,'B3 e CVM · Ticker ou ISIN de bolsa, ou CNPJ da classe.','asset-add'],
     infra:['FI-Infra',['Ticker, CNPJ ou ISIN','Quantidade de cotas','Preço por cota (R$)'],'B3 ou CVM, conforme a classe.','asset-add'],
     fip:['FIP',['CNPJ ou ISIN','Quantidade de cotas','Preço por cota (R$)'],'CVM · Consulte o CNPJ e a cota informada pelo administrador.','asset-add'],
     etf:['ETF',listed,'B3 · Ticker ou ISIN e preço negociado no mercado.','asset-add'],
     'etf-fixed':['ETF de renda fixa',listed,'B3 · Ticker ou ISIN do ETF de renda fixa.','asset-add'],
     treasury:['Tesouro Direto',['Título','Vencimento','Quantidade de títulos','Preço por título (R$)'],'Tesouro Transparente · Série diária por título e vencimento.','asset-add'],
     cdb:['CDB'],
     private:['RDB, LCA, LCI, LC, LIG, CRA, CRI, LF',privateFields,'Use o código de registro quando disponível e as condições do comprovante.','asset-add'],
     crypto:['Criptomoeda',['Ativo','Rede','Endereço do contrato, se houver','Quantidade','Preço efetivo (R$)'],'CoinGecko · Consulte a rede e o contrato.','asset-add'],
     fx:['Moeda',['Código da moeda','Quantidade em moeda estrangeira','Taxa de câmbio efetiva'],'Banco Central · PTAX como referência e taxa efetiva pelo comprovante.','asset-add'],
     property:['Imóvel',['Descrição do imóvel','Endereço','Matrícula e cartório','Valor de aquisição (R$)'],'Use o título de aquisição e a certidão do Registro de Imóveis.','asset-add'],
     debenture:['Debênture',privateFields,'ANBIMA · Consulte pelo código da debênture ou ISIN.','asset-add'],
     subscription:['Direito de subscrição',['Ticker ou ISIN do direito','Ativo de origem','Prazo de exercício','Quantidade','Preço de exercício (R$)'],'B3 e aviso do emissor · Série e condições do exercício.','asset-add'],
     forward:['Contrato a termo',derivatives,'B3 e comprovante da corretora · Quantidade, vencimento e preço contratado.','note'],
     futures:['Mercado futuro',['Código do contrato','Vencimento','Quantidade de contratos','Preço em pontos'],'B3 e nota BM&F · Código, vencimento e regra de ajuste do contrato.','note'],
     pgbl:['PGBL',[],'Informe o plano e as cotas do comprovante.','asset-add'],
     vgbl:['VGBL',[],'Informe o plano e as cotas do comprovante.','asset-add'],
     coe:['COE',[],'Informe as unidades e o vencimento do certificado.','asset-add'],
     foreign_stock:['Ação no exterior',[],'Use o preço na moeda de origem e o câmbio efetivo da compra.','asset-add'],
     other:['Outros ativos',['Nome do ativo','Identificador, se houver','Valor de aquisição (R$)'],'Use o comprovante ou cadastro do emissor.','asset-add']
   };
   const knownClass={fii:'FII',fiagro:'FIAGRO',etf:'ETF','etf-fixed':'ETF',other:'Outros ativos',pgbl:'PGBL',vgbl:'VGBL',coe:'COE',foreign_stock:'Ação no exterior'};
   const privateProducts=['RDB','LCA','LCI','LC','LIG','CRA','CRI','LF'];
   const manualProfiles={
     stock:['Ticker ou ISIN','Quantidade negociada','share_type'],
     option:['Ticker da série','Quantidade de opções','expiry'],
     fii:['Ticker ou ISIN','Quantidade de cotas'],
     fiagro:['Ticker, CNPJ ou ISIN','Quantidade de cotas'],
     infra:['Ticker, CNPJ ou ISIN','Quantidade de cotas'],
     fip:['CNPJ ou ISIN','Quantidade de cotas'],
     etf:['Ticker ou ISIN','Quantidade de cotas'],
     'etf-fixed':['Ticker ou ISIN','Quantidade de cotas'],
     subscription:['Ticker ou ISIN do direito','Quantidade de direitos','expiry','underlying'],
     crypto:['Símbolo','Quantidade de moedas','network','contract'],
     fx:['Código da moeda','Quantidade em moeda estrangeira'],
     property:['Matrícula (opcional)','Quantidade','office'],
     forward:['Código do contrato','Quantidade de contratos','expiry','price','debit_kind'],
     futures:['Código do contrato','Quantidade de contratos','expiry','price','debit_kind'],
     pgbl:['Código do plano','Quantidade de cotas','issuer_cnpj','fees'],
     vgbl:['Código do plano','Quantidade de cotas','issuer_cnpj','fees'],
     coe:['Código do certificado','Quantidade','issuer_cnpj','expiry','fees'],
     foreign_stock:['Ticker','Quantidade','exchange','currency','exchange_rate','unit_price','fees'],
     other:['Identificador (opcional)','Quantidade','expiry','correction','index','index_percent','annual_rate','fees']
   };
   const typesWithReference=new Set(['stock','option','fii','fiagro','etf','etf-fixed','subscription','fx']);
   const typesWithQuantitySuggestion=new Set(['stock','option','fii','fiagro','etf','subscription','fx']);
   const b3Source='https://www.b3.com.br/pt_br/dados/hub-de-dados-publicos/';
   const typeSources={
     stock:b3Source,option:b3Source,fii:b3Source,fiagro:b3Source,etf:b3Source,'etf-fixed':b3Source,
     subscription:b3Source,forward:b3Source,futures:b3Source,infra:'https://dados.cvm.gov.br/dataset/fi-cad',
     fip:'https://dados.cvm.gov.br/dataset/fi-cad',
     treasury:'https://www.tesourotransparente.gov.br/temas/divida-publica-federal/tesouro-direto',
     private:'https://www.b3.com.br/pt_br/b3/qualificacao-e-governanca/certificacoes/certifica/sobre-o-certifica.htm',
     debenture:'https://developers.anbima.com.br/pt/documentacao/precos-indices/apis-de-precos/debentures/',
     fx:'https://dadosabertos.bcb.gov.br/dataset/taxas-de-cambio-todos-os-boletins-diarios',
     crypto:'https://docs.coingecko.com/reference/coins-list',
     property:'https://www.onr.org.br/como-cadastrar-o-seu-usuario-no-servico-de-atendimento-eletronico-compartilhado-saec/'
   };
   type.add(new Option('Selecione',''));
   for(const [code,profile] of Object.entries(profiles))type.add(new Option(profile[0],code));
   search.className='fund-registration-search';
   const identifier=field(search,'CNPJ ou ISIN','identifier');
   identifier.maxLength=18;identifier.autocomplete='off';
   const lookup=make('button','Buscar fundo');lookup.type='button';search.append(lookup);box.append(search);
   found.hidden=true;found.className='fund-registration-position';
   fields.className='fund-registration-fields';
   const fundHeading=make('h3','Fundo identificado'), applicationTitle=make('h3','Aplicação em fundo');
   const treasuryFields=make('div'),cdbFields=make('div'),manualFields=make('div');
   treasuryFields.className=cdbFields.className=manualFields.className='fund-registration-fields';
   const product=field(cdbFields,'Tipo de título','fixed_product','select');
   product.add(new Option('Selecione',''));
   for(const item of privateProducts)product.add(new Option(item,item));
   const title=field(treasuryFields,'Título','fixed_title');
   const treasuryExpiry=field(treasuryFields,'Vencimento','fixed_treasury_expiry','date');
   const issuer=field(cdbFields,'Emissor','fixed_issuer');
   const issuerCnpj=field(cdbFields,'CNPJ do emissor (opcional)','fixed_cnpj');
   const cdbExpiry=field(cdbFields,'Vencimento','fixed_cdb_expiry','date');
   const rateType=field(cdbFields,'Indexador','fixed_rate_type','select');
   rateType.add(new Option('Selecione',''));
   for(const [value,label] of [['cdi','Percentual do CDI'],['fixed','Prefixado ao ano'],
     ['ipca','IPCA + taxa ao ano'],['cdi-plus','CDI + taxa ao ano'],['selic','Percentual da Selic'],
     ['igpm','IGP-M + taxa ao ano'],['tr','TR + taxa ao ano']])rateType.add(new Option(label,value));
   const rate=field(cdbFields,'Taxa contratada (%)','fixed_rate');
   rate.inputMode='decimal';rate.setAttribute('data-investment-decimal','');
   const code=field(cdbFields,'Código ou ISIN do comprovante (opcional)','fixed_code');
   const indexer=indexerControls(rateType,rate,code.closest('label')||code.parentElement);
   title.maxLength=issuer.maxLength=80;issuerCnpj.maxLength=18;code.maxLength=40;
   const treasuryQuote=make('section'),treasurySearch=make('button','Consultar referência');
   const treasuryCatalog=make('button','Abrir cadastro de ativos');
   treasuryCatalog.type='button';
   treasuryCatalog.onclick=()=>{choice.value='asset-add';choice.onchange();form.elements.asset_class.value='Tesouro Direto';};
   const treasuryStatus=make('p');
   treasurySearch.type='button';treasuryStatus.setAttribute('role','status');
   treasuryQuote.append(make('p',profiles.treasury[2]),treasurySearch,document.createTextNode(' '),treasuryCatalog,treasuryStatus);
   found.append(fundHeading,facts,applicationTitle,treasuryFields,cdbFields,manualFields,fields,treasuryQuote);
   const account=field(fields,'Conta de investimento','account','select');
   account.add(new Option('Selecione',''));
   for(const item of accounts.filter(a=>a.active&&['checking','brokerage','investment'].includes(a.account_type)))
     account.add(new Option(item.name,item.id));
   account.value=fundForm?.account||'';
   const amount=field(fields,'Valor aplicado (R$)','invested_amount');
   const day=field(fields,'Data da aplicação','day','date');day.value=currentFinanceDay();
   const settlement=field(fields,'Data da liquidação','settlement_day','date');
   const price=field(fields,'Cotação por cota (R$)','reference_quote');
   const quoteSource=make('small','');quoteSource.id='fund-application-quote-source';
   quoteSource.setAttribute('role','status');price.setAttribute('aria-describedby',quoteSource.id);
   price.closest('label').append(quoteSource);
   const quantity=field(fields,'Quantidade de cotas','quantity');
   amount.inputMode='decimal';
   for(const input of [quantity,price]){
     input.inputMode='decimal';input.setAttribute('data-investment-decimal','');
   }
   const recalculate=make('button','Recalcular quantidade');recalculate.type='button';
   const total=make('output','—'),average=make('output','—'),result=make('dl');
   result.append(make('dt','Valor investido'),make('dd'),make('dt','Custo médio por cota'),make('dd'));
   result.children[1].append(total);result.children[3].append(average);
   const cashPanel=make('section'),cashSummary=make('p'),cashChoices=make('fieldset');
   const otherGrid=make('section'), otherNet=make('output'), receiptLabel=make('label','Anexar comprovante');
   const otherFile=make('input'), otherLine=make('div');
   otherGrid.className='other-purchase-grid';otherGrid.hidden=true;
   otherFile.type='file';otherFile.accept='.pdf,.jpg,.jpeg';otherFile.name='other_receipt';
   receiptLabel.append(otherFile);otherLine.className='other-purchase-net';
   otherLine.append(make('span','Líquido da operação'),otherNet);
   found.insertBefore(otherGrid,manualFields);
   function configureOther(show){
     const labels=[account,amount,day,settlement,quantity].map(node=>node.closest('label'));
     if(!show){
       if(otherGrid.contains(labels[0])){
         fields.replaceChildren(labels[0],labels[1],labels[2],labels[3],price.closest('label'),labels[4]);
         otherGrid.replaceChildren();
       }
       otherGrid.hidden=true;
       return;
     }
     const label=key=>manualInputs[key].closest('label');
     otherGrid.replaceChildren(labels[0],label('name'),label('expiry'),label('identifier'),label('correction'),
       label('index'),label('index_percent'),label('annual_rate'),labels[2],labels[3],labels[1],labels[4],label('fees'),otherLine,receiptLabel);
     for(const key of ['correction','identifier'])label(key).classList.add('other-full');
     labels[0].classList.add('other-full');
     otherGrid.hidden=false;
     function syncRates(){
       const auto=manualInputs.correction.value==='auto';
       for(const key of ['index','index_percent','annual_rate']){
         const hide=!auto||(key==='index_percent'&&manualInputs.index.value==='Prefixado');
         label(key).hidden=hide;
       }
     }
     manualInputs.correction.onchange=manualInputs.index.onchange=syncRates;syncRates();
   }
   cashPanel.className='fund-registration-settlement';cashPanel.hidden=true;
   cashPanel.append(make('h3','Conferir débito no Extrato'),cashSummary,cashChoices);
   found.append(recalculate,result,cashPanel);box.append(found);
   let proof='',revision=0,quoteRevision=0,manualQuantity=false,saving=false,quoting=false;
   let settlementPlan=null, balanceToken='';
   const principal=()=>['cdb','private','debenture'].includes(type.value);
   const fixed=()=>type.value==='treasury'||principal();
   const manual=()=>Object.hasOwn(manualProfiles,type.value);
   const derivative=()=>['forward','futures'].includes(type.value);
   const eligibleApplication=()=>fixed()||manual()||Boolean(proof);
   let lastType='',treasuryRequest=0,treasuryPurchase=0n;
   const quantityByType={},manualDrafts={};
   let manualInputs={},marketIdentifier=null,marketIsin='',marketReferenceDay=null;
   let applicationMarketQuote=null,cdbLookupRequest=0;
   function renderManualFields(kind){
     manualFields.replaceChildren();manualInputs={};marketIdentifier=null;marketIsin='';marketReferenceDay=null;
     if(!manual())return;
     const labels={
       expiry:kind==='subscription'?'Prazo de exercício (opcional)':'Vencimento',
       underlying:'Ativo de origem (opcional)', network:'Rede (opcional)',contract:'Endereço do contrato (opcional)',
       office:'Cartório (opcional)',price:kind==='futures'?'Preço em pontos':'Preço contratado (R$)',
       debit_kind:'Natureza do débito',share_type:'Categoria',correction:'Atualização do valor',index:'Indexador',
       index_percent:'% do indexador',annual_rate:'Taxa prefixada anual (%)',fees:'Custos operacionais (R$)',
       issuer_cnpj:'CNPJ do emissor',exchange:'Bolsa',currency:'Moeda',exchange_rate:'Câmbio efetivo (R$)',unit_price:'Preço na moeda de origem'
     };
     const input=(key,label,type='text')=>{
       const node=field(manualFields,label,'application_'+key,type);
       manualInputs[key]=node;
       return node;
     };
     const [identifierLabel,,...additional]=manualProfiles[kind];
     if(!typesWithReference.has(kind))input('identifier',identifierLabel).maxLength=100;
     if(!['fx','forward','futures'].includes(kind)){
       const required=['property','crypto','other','pgbl','vgbl','coe','foreign_stock'].includes(kind);
       input('name',kind==='property'?'Descrição do imóvel':required?'Nome do ativo':'Nome do ativo (opcional)').maxLength=100;
     }
     for(const key of additional){
       const options=key==='correction'?[['auto','Corrigir valor automaticamente'],['manual','Informar valor manualmente']]:
         key==='index'?[['','Selecione'],...['CDI','Selic','IPCA','Prefixado'].map(value=>[value,value])]:
         key==='share_type'?[['Ação','Ação'],['BDR','BDR']]:key==='debit_kind'?
         (kind==='futures'?[['margin','Margem'],['adjustment','Ajuste'],['fees','Taxas']]:
           [['purchase','Liquidação da compra'],['margin','Margem'],['fees','Taxas']]):null;
       const node=input(key,labels[key],options?'select':key==='expiry'?'date':'text');
       if(options){
         if(key==='debit_kind')node.add(new Option('Selecione',''));
         for(const [value,label] of options)node.add(new Option(label,value));
       }
       if(key==='price'){node.inputMode='decimal';node.setAttribute('data-investment-decimal','');}
       if(['fees','index_percent','annual_rate','exchange_rate','unit_price'].includes(key)){
         node.inputMode='decimal';if(key!=='fees')node.setAttribute('data-investment-decimal','');
         if(key==='fees')node.value='0,00';
       }
       if(node.type==='text')node.maxLength=100;
     }
     for(const [key,value] of Object.entries(manualDrafts[kind]||{})){
       if(manualInputs[key])manualInputs[key].value=value;
     }
   }
   function invalidateSettlement(){
     settlementPlan=null;balanceToken='';cashPanel.hidden=true;submit.textContent='Conferir e salvar';
   }
   type.addEventListener('change',()=>{
     ++revision;++quoteRevision;quoting=false;proof='';found.hidden=true;lookup.disabled=false;status.textContent='';
     invalidateSettlement();
     const profile=profiles[type.value];
     search.hidden=type.value!=='fund';
     typeDetails.hidden=!profile||type.value==='fund'||fixed();
     configureOther(false);
     quantityByType[lastType]=(lastType==='treasury'||typesWithQuantitySuggestion.has(lastType))&&!manualQuantity?'':quantity.value;
     if(lastType&&Object.hasOwn(manualProfiles,lastType)){
       manualDrafts[lastType]=Object.fromEntries(Object.entries(manualInputs).map(([key,node])=>[key,node.value]));
       if(marketIdentifier)manualDrafts[lastType].identifier=marketIdentifier.value;
     }
     lastType=type.value;
     quantity.value=quantityByType[lastType]||'';
     if(!quantity.value&&type.value==='property')quantity.value='1';
     manualQuantity=Boolean(quantity.value);
     fundHeading.hidden=facts.hidden=type.value!=='fund';
     treasuryFields.hidden=treasuryQuote.hidden=type.value!=='treasury';
     cdbFields.hidden=!principal();
     cdbFields.classList.toggle('cdb-application-fields',type.value==='cdb');
     product.closest('label').hidden=type.value!=='private';
     manualFields.hidden=!manual();
     price.closest('label').hidden=recalculate.hidden=type.value!=='fund';
     quantity.closest('label').hidden=principal();
     quantity.closest('label').firstChild.textContent=manual()?manualProfiles[type.value][1]:
       type.value==='treasury'?'Quantidade de títulos':'Quantidade de cotas';
     amount.closest('label').firstChild.textContent=derivative()?'Débito efetivo (R$)':'Valor aplicado (R$)';
     result.children[2].textContent=type.value==='fund'?'Custo médio por cota':'Custo por unidade';
     result.hidden=principal()||derivative();
     applicationTitle.textContent=type.value==='treasury'?'Aplicação no Tesouro Direto':
       type.value==='fund'?'Aplicação em fundo':'Dados da aplicação';
     if(fixed()||manual())found.hidden=false;
     renderManualFields(type.value);
     if(type.value==='other'){
       applicationTitle.textContent='Compra de outros ativos';
       configureOther(true);result.hidden=true;
     }
     treasuryPurchase=0n;
     ++treasuryRequest;++cdbLookupRequest;applicationMarketQuote=null;treasurySearch.disabled=false;treasuryStatus.textContent='';
     typeDetails.replaceChildren();
     if(!typeDetails.hidden){
       const [,,source,next]=profile;
       const title=make('h3','Dados para este tipo de investimento');
       const reference=make('p',source);
       if(typeSources[type.value]){
         const link=make('a','Consultar fonte');link.href=typeSources[type.value];link.target='_blank';link.rel='noopener noreferrer';
         reference.append(document.createTextNode(' '),link);
       }
       const nextButton=make('button',next==='note'?'Importar nota de corretagem':'Abrir cadastro de ativos');
       nextButton.type='button';
       let selectedAsset=null;
       nextButton.onclick=()=>{
         if(next==='note'){dialog.close();byId('portfolio-note-open').click();}
         else{
           const category=selectedAsset?.asset_class||knownClass[type.value], identifierClass=type.value;
           choice.value='asset-add';choice.onchange();
           if(category&&Array.from(form.elements.asset_class.options).some(option=>option.value===category))
             form.elements.asset_class.value=category;
           if(selectedAsset){
             for(const name of ['name','ticker','isin']){
               if(selectedAsset[name]&&form.elements[name])form.elements[name].value=selectedAsset[name];
             }
           }
           if(identifierClass==='stock'&&form.elements.ticker)form.elements.ticker.focus();
         }
       };
       typeDetails.append(title,reference);
       if(derivative())typeDetails.append(make('p','Informe a margem, o ajuste, as taxas ou a liquidação debitada conforme o comprovante. O preço do contrato é registrado em campo próprio.'));
       if(typesWithReference.has(type.value)){
         const section=make('div'),results=make('div'),searchButton=make('button','Consultar referência');
         section.className='fund-registration-fields';
         const kind=type.value;
         const lookupLabel=manualProfiles[kind][0];
         const id=field(section,lookupLabel,'market_identifier');
         marketIdentifier=id;id.value=manualDrafts[kind]?.identifier||'';id.maxLength=30;
         const quoteDay=field(section,'Data de referência','market_reference_day','date');
         marketReferenceDay=quoteDay;quoteDay.value=day.value||currentFinanceDay();
         searchButton.type='button';results.setAttribute('role','status');
         let sequence=0;
         section.addEventListener('input',()=>{
           invalidateSettlement();calculate();
           sequence++;selectedAsset=null;marketIsin='';applicationMarketQuote=null;suggestMarketQuantity();calculate();searchButton.disabled=false;results.replaceChildren();
         });
         function useReference(item){
           id.value=item.ticker||item.name;
           marketIsin=item.isin||'';
           if(manualInputs.name)manualInputs.name.value=item.name||'';
           if(manualInputs.expiry&&item.expiry)manualInputs.expiry.value=item.expiry;
           if(manualInputs.share_type&&item.asset_class)manualInputs.share_type.value=item.asset_class;
           applicationMarketQuote=typesWithQuantitySuggestion.has(kind)?{
             day:item.day,price:kind==='fx'?item.sale:item.reference
           }:null;
           suggestMarketQuantity();
           invalidateSettlement();calculate();
         }
         id.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();searchButton.click();}});
         searchButton.onclick=async()=>{
           const cursor=++sequence, request=managementRequest;
           const currentResult=()=>current(request)&&!saving&&type.value===kind&&searchButton.isConnected&&cursor===sequence;
           searchButton.disabled=true;selectedAsset=null;results.textContent='Consultando a referência…';
           try{
             const query=new URLSearchParams({kind,identifier:id.value.trim(),day:quoteDay.value});
             const result=await api('/api/workspaces/'+workspace+'/investment-market-reference?'+query);
             if(!currentResult())return;
             results.replaceChildren();
             if(!result.matches.length){
               applicationMarketQuote=null;suggestMarketQuantity();calculate();
               results.textContent='Sem correspondência confirmada para os dados informados.';return;
             }
             applicationMarketQuote=null;suggestMarketQuantity();calculate();
             for(const item of result.matches){
               const named=make('strong',[item.ticker,item.name].filter(Boolean).join(' · '));
               const info=make('p');info.append(named,document.createTextNode(' · '+item.source));
               const details=[item.isin,item.asset_class,item.option_type,item.expiry&&'Vencimento '+noteDay(item.expiry),
                 kind==='etf-fixed'&&'Confirme a classe de renda fixa no cadastro do emissor',noteDay(item.day)].filter(Boolean);
               info.append(make('br'),document.createTextNode(details.join(' · ')));
               const quote=[item.reference&&'Fechamento '+money.format(Number(item.reference)),item.quote_source,
                 item.purchase&&'Compra '+asReferenceMoney(item.purchase),
                 item.sale&&'Venda '+asReferenceMoney(item.sale)].filter(Boolean);
               if(quote.length)info.append(make('br'),document.createTextNode(quote.join(' · ')));
               if(result.matches.length===1){
                 if(item.ticker)selectedAsset=item;
                 useReference(item);
               }
               if(result.matches.length>1&&item.ticker){
                 const select=make('button','Usar '+item.ticker);select.type='button';
                 select.onclick=()=>{selectedAsset=item;useReference(item);amount.focus();};
                 info.append(document.createTextNode(' '),select);
               }
               results.append(info);
             }
           }catch(error){if(currentResult())results.textContent=error.message;}
           finally{if(currentResult())searchButton.disabled=false;}
         };
         typeDetails.append(section,searchButton,results);
       }
       typeDetails.append(nextButton);
       if(type.value==='other'){
         typeDetails.replaceChildren(nextButton);nextButton.className='text-button';
         found.after(typeDetails);
       }else box.insertBefore(typeDetails,search);
     }
     calculate();
   });
   typeDetails.hidden=search.hidden=true;
   const normalized=value=>{
     const raw=value.trim();
     return (/^\d{1,3}(?:\.\d{3})+(?:,\d+)?$/.test(raw)?raw.replaceAll('.',''):raw).replace(',','.');
   };
   const decimal=(input,places)=>{
     const match=/^(\d{1,12})(?:\.(\d+))?$/.exec(normalized(input.value));
     return match&&(!match[2]||match[2].length<=places)?
       BigInt(match[1]+(match[2]||'').padEnd(places,'0')):0n;
   };
   const ratio=(dividend,divisor)=>(dividend+divisor/2n)/divisor;
   const referenceMoney=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',maximumFractionDigits:6});
   const asReferenceMoney=value=>referenceMoney.format(Number(value));
   function asDecimal(value,places){
     const text=value.toString().padStart(places+1,'0');
     const fraction=text.slice(-places).replace(/0+$/,'');
     return text.slice(0,-places)+(fraction?','+fraction:'');
   }
   function suggestQuantity(){
     const cents=decimal(amount,2), unitQuote=decimal(price,12);
     const units=unitQuote?ratio(cents*10n**18n,unitQuote):0n;
     quantity.value=units>0n?asDecimal(units,8):'';
   }
   function suggestTreasuryQuantity(){
     if(manualQuantity)return;
     const cents=decimal(amount,2);
     const hundredths=treasuryPurchase?ratio(cents*10n**12n,treasuryPurchase):0n;
     quantity.value=hundredths>0n?asDecimal(hundredths,2):'';
   }
   function suggestMarketQuantity(){
     if(manualQuantity||!typesWithQuantitySuggestion.has(type.value))return;
     const digits=type.value==='fx'?2:0;
     const price=applicationMarketQuote?.day===day.value?
       decimal({value:(applicationMarketQuote.price||'').replace('.',',')},12):0n;
     const units=price?decimal(amount,2)*10n**BigInt(10+digits)/price:0n;
     quantity.value=units>0n?(digits?asDecimal(units,digits):String(units)):'';
   }
   function calculate(){
     const units=decimal(quantity,8),unitQuote=decimal(price,12),cents=decimal(amount,2);
     const costs=manualInputs.fees?decimal(manualInputs.fees,2):0n;
     if(type.value==='other'&&manualInputs.fees){
       signed(-Number(cents+costs),otherNet);
       if(cents||costs)otherNet.append(' (D)');
     }
     total.textContent=cents>0n?money.format(Number(cents)/100):'—';
     average.textContent=cents>0n&&units>0n?'R$ '+asDecimal(ratio((cents+costs)*10n**14n,units),8):'—';
     recalculate.disabled=saving||!cents||!unitQuote;
     const step=settlementPlan?3:type.value?2:1;
     [...progress.children].forEach((node,index)=>{
       node.classList.toggle('complete',index<step);
       if(index===step)node.setAttribute('aria-current','step');else node.removeAttribute('aria-current');
     });
     submit.hidden=!eligibleApplication();
     submit.disabled=saving||!eligibleApplication()||!account.value||!day.value||!settlement.value||!cents||
       settlement.value<day.value||Boolean(settlementPlan&&!cashChoices.querySelector('input:checked'));
   }
   treasurySearch.onclick=async()=>{
     const request=managementRequest, generation=++treasuryRequest;
     const active=()=>current(request)&&type.value==='treasury'&&generation===treasuryRequest;
     if(!title.value.trim()||!day.value){
       treasuryStatus.textContent='Informe o título e a data da aplicação.';
       return;
     }
     treasurySearch.disabled=true;treasuryStatus.textContent='Consultando a referência…';
     try{
       const query=new URLSearchParams({kind:'treasury',identifier:title.value.trim(),expiry:treasuryExpiry.value,day:day.value});
       const response=await api('/api/workspaces/'+workspace+'/investment-market-reference?'+query);
       if(!active())return;
       const item=response.matches[0];
       if(item?.expiry&&!treasuryExpiry.value){
         treasuryExpiry.value=item.expiry;
         treasuryExpiry.dispatchEvent(new Event('change',{bubbles:true}));
       }
       treasuryPurchase=item?.purchase?decimal({value:item.purchase},12):0n;
       const previousQuantity=quantity.value;
       suggestTreasuryQuantity();
       if(previousQuantity!==quantity.value)invalidateSettlement();
       calculate();
       treasuryStatus.textContent=item?.purchase
         ? 'Compra '+asReferenceMoney(item.purchase)+(item.sale?' · Venda '+asReferenceMoney(item.sale):'')+' · '+item.source+' · '+noteDay(item.day)
         : 'Sem cotação para a data. Use a quantidade e o valor do comprovante.';
     }catch(error){if(active())treasuryStatus.textContent=error.message;}
     finally{if(active())treasurySearch.disabled=false;}
   };
   async function fetchQuote(){
     if(type.value!=='fund')return;
     const generation=++quoteRevision,selectedDay=day.value,selectedProof=proof,request=managementRequest;
     quoting=Boolean(selectedProof&&selectedDay);
     price.value='';quoteSource.textContent='';
     if(!manualQuantity)suggestQuantity();
     calculate();
     if(!selectedProof||!selectedDay)return;
     quoteSource.textContent='Buscando a cotação da data…';
     const valid=()=>current(request)&&quoteSource.isConnected&&generation===quoteRevision&&proof===selectedProof;
     try{
       const result=await api('/api/workspaces/'+workspace+'/investment-fund-application-quote',
         {fund_proof:selectedProof,day:selectedDay});
       if(!valid())return;
       if(result.quote?.data===selectedDay){
         price.value=result.quote.valor.replace('.',',');
         quoteSource.textContent='CVM · '+selectedDay.split('-').reverse().join('/');
       }else quoteSource.textContent='Sem cotação confirmada para esta data. Informe a quantidade de cotas.';
     }catch(error){
       if(valid())quoteSource.textContent=error.message+' Você pode informar a quantidade de cotas.';
     }finally{if(valid()){quoting=false;if(!manualQuantity)suggestQuantity();calculate();}}
   }
   day.addEventListener('change',()=>{
     fetchQuote();
     if(marketReferenceDay&&marketReferenceDay.value!==day.value){
       marketReferenceDay.value=day.value;
       marketReferenceDay.dispatchEvent(new Event('input',{bubbles:true}));
       marketReferenceDay.dispatchEvent(new Event('change',{bubbles:true}));
     }
   });
   code.addEventListener('keydown',event=>{
     if(event.key==='Enter'&&type.value==='cdb'){
       event.preventDefault();
       code.dispatchEvent(new Event('change'));
     }
   });
   code.addEventListener('change',async()=>{
     const identifier=code.value.trim();
     if(type.value!=='cdb'||!identifier)return;
     const generation=++cdbLookupRequest,request=managementRequest;
     const active=()=>current(request)&&!saving&&type.value==='cdb'&&generation===cdbLookupRequest&&code.value.trim()===identifier;
     const fields=[[issuer,'issuer'],[issuerCnpj,'cnpj'],[cdbExpiry,'expiry'],[rateType,'rate_type'],[rate,'rate']];
     const edited=new Set();
     const track=event=>edited.add(event.target);
     for(const [field] of fields)field.addEventListener('input',track);
     status.textContent='Consultando o código no cadastro de CDBs…';
     try{
       const query=new URLSearchParams({kind:'cdb',identifier});
       const answer=await api('/api/workspaces/'+workspace+'/investment-market-reference?'+query);
       if(!active())return;
       const item=answer.matches[0];
       if(!item){
         status.textContent='Código sem correspondência no cadastro. Preencha emissor, vencimento, indexador e taxa pelo comprovante.';
         return;
       }
       for(const [field,key] of fields){
         if(!field.value&&!edited.has(field)&&item[key]){
           field.value=key==='rate'?item[key].replace('.',','):item[key];
           if(field===cdbExpiry)field.dispatchEvent(new Event('change',{bubbles:true}));
         }
       }
       invalidateSettlement();calculate();
       status.textContent='CDB encontrado no seu cadastro. Confira os dados com o comprovante.';
     }catch(error){if(active())status.textContent=error.message;}
     finally{for(const [field] of fields)field.removeEventListener('input',track);}
   });
   found.addEventListener('input',event=>{
     if(cashPanel.contains(event.target))return;
     if(type.value==='foreign_stock'&&event.target!==quantity&&!manualQuantity){
       const fx=decimal(manualInputs.exchange_rate,8),unit=decimal(manualInputs.unit_price,8);
       if(fx&&unit&&decimal(amount,2))quantity.value=asDecimal(ratio(decimal(amount,2)*10n**22n,fx*unit),8);
     }
     invalidateSettlement();
     if([title,treasuryExpiry,day].includes(event.target)){
       ++treasuryRequest;treasurySearch.disabled=false;treasuryStatus.textContent='';
       if(type.value==='treasury'){
         treasuryPurchase=0n;
         suggestTreasuryQuantity();
       }
     }
     if(event.target===quantity)manualQuantity=type.value==='treasury'||typesWithQuantitySuggestion.has(type.value)||Boolean(quantity.value.trim());
     if(event.target===price){++quoteRevision;quoting=false;quoteSource.textContent='Cotação informada manualmente.';}
     if(type.value==='fund'&&!manualQuantity&&(event.target===amount||event.target===price))suggestQuantity();
     if(type.value==='treasury'&&event.target===amount)suggestTreasuryQuantity();
     if(event.target===amount||event.target===day)suggestMarketQuantity();
     calculate();
   });
   recalculate.onclick=()=>{invalidateSettlement();manualQuantity=false;suggestQuantity();calculate();};
   identifier.addEventListener('input',()=>{
     ++revision;proof='';found.hidden=true;lookup.disabled=false;status.textContent='';invalidateSettlement();calculate();
   });
   identifier.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();lookup.click();}});
   lookup.onclick=async()=>{
     const code=identifier.value.trim();
     if(!code){status.textContent='Informe o CNPJ ou o ISIN do fundo.';identifier.focus();return;}
     const request=managementRequest, generation=++revision, scope=workspace;
     const valid=()=>current(request)&&choice.value==='fund-new'&&generation===revision&&lookup.isConnected;
     lookup.disabled=true;proof='';found.hidden=true;calculate();status.textContent='Buscando fundo…';
     try{
       const query=new URLSearchParams({identifier:code});
       const result=await api('/api/workspaces/'+scope+'/investment-fund-lookup?'+query);
       if(!valid())return;
       if(!result.fund){status.textContent=result.message;return;}
       const fund=result.fund;
       facts.replaceChildren();
       for(const [label,value] of [['Nome do fundo',fund.name],['Classe',fund.asset_class],
         ['CNPJ',fund.cnpj],['ISIN',fund.isin],['Fonte',fund.source]]){
         if(value)facts.append(make('dt',label),make('dd',value));
       }
       proof=result.fund_proof;found.hidden=false;status.textContent='';calculate();
       (account.value?amount:account).focus();
       fetchQuote();
     }catch(error){if(valid())status.textContent=error.message;}
     finally{if(valid())lookup.disabled=false;}
   };
   fundForm={...fundForm, async submit(){
     if(submit.disabled||!eligibleApplication())return;
     const request=managementRequest,scope=workspace;
     if(type.value==='fund'&&!manualQuantity&&decimal(price,12))suggestQuantity();
     if(type.value==='cdb'){
       for(const [field,label] of [[issuer,'o emissor'],[cdbExpiry,'o vencimento'],[rateType,'o indexador'],[rate,'a taxa contratada']]){
         if(!field.value.trim()){
           status.textContent='Informe '+label+' do CDB conforme o comprovante.';
           field.focus();return;
         }
       }
     }
     if(!principal()&&!decimal(quantity,8)){
       status.textContent=quoting?'A cotação da data ainda está sendo consultada.':
         manual()?'Informe a quantidade do comprovante.':
           type.value==='treasury'?'Informe a quantidade de títulos do comprovante.':'Informe a quantidade de cotas do comprovante.';
       if(!quoting)quantity.focus();
       return;
     }
     const fixedTerms=type.value==='treasury'?{
       kind:'treasury',title:title.value.trim(),expiry:treasuryExpiry.value,quantity:normalized(quantity.value)
     }:principal()?{
       kind:type.value==='cdb'?'cdb':'private',issuer:issuer.value.trim(),cnpj:issuerCnpj.value.trim(),expiry:cdbExpiry.value,
       rate_type:rateType.value,rate:normalized(rate.value),code:code.value.trim(),
       ...(type.value==='cdb'?{}:{product:type.value==='debenture'?'Debênture':product.value})
     }:null;
     const assetTerms=manual()?{
       kind:type.value,identifier:(marketIdentifier||manualInputs.identifier)?.value.trim()||'',
       name:'',quantity:normalized(quantity.value),
       ...(marketIsin?{isin:marketIsin}:{}),
       ...Object.fromEntries(Object.entries(manualInputs).map(([key,node])=>[key,['price','fees'].includes(key)?normalized(node.value):node.value.trim()]))
     }:null;
     const base={fund_proof:proof,account:account.value,day:day.value,
       invested_amount:normalized(amount.value),settlement_day:settlement.value,
       ...(fixedTerms?{fixed_terms:fixedTerms}:{}),...(assetTerms?{asset_terms:assetTerms}:{}),
       ...(fundForm.asset&&(fixedTerms||assetTerms)?{target_asset:String(fundForm.asset)}:{})};
     if(type.value==='other'){
       for(const key of ['index','index_percent','annual_rate']){
         if(manualInputs[key].closest('label').hidden)delete assetTerms[key];
       }
       if(otherFile.files[0]?.size>2*1024*1024){status.textContent='Selecione um comprovante de até 2 MB.';return;}
     }
     function lock(value){
       saving=choice.disabled=type.disabled=lookup.disabled=identifier.disabled=cashChoices.disabled=value;
       for(const input of [account,day,settlement,amount,price,quantity,title,treasuryExpiry,issuer,issuerCnpj,
         cdbExpiry,rateType,rate,code,product,treasuryCatalog,...Object.values(manualInputs)])input.disabled=value;
       for(const input of typeDetails.querySelectorAll('input,button'))input.disabled=value;
       otherFile.disabled=value;
       calculate();
     }
     lock(true);
     try{
       if(!settlementPlan){
         const next=await api('/api/workspaces/'+scope+'/investment-fund-settlement-preview',base);
         if(!current(request))return;
         settlementPlan=next;
         const debitAmount=make('span');
         signed(-next.cents,debitAmount);
         cashSummary.replaceChildren(document.createTextNode([next.account,next.day.split('-').reverse().join('/')].join(' · ')+' · '),debitAmount);
         for(const text of next.warnings||[]){const warn=make('strong','⚠ '+text);warn.className='investment-date-warning';cashSummary.append(document.createElement('br'),warn);}
         cashChoices.replaceChildren(make('legend','Débito da aplicação'));
         for(const item of next.matches.length?next.matches:[null]){
           const label=make('label'),option=make('input');
           option.type='radio';option.name='fund_cash';option.value=item?.id||'create';option.checked=!item;
           option.onchange=()=>{balanceToken='';submit.textContent='Registrar aplicação';calculate();};
           label.append(option,document.createTextNode(item?
             'Vincular · '+item.description+' · '+(item.state==='planned'?'Previsto':'Realizado'):
             next.future?'Criar débito previsto no Extrato':'Criar débito no Extrato'));
           cashChoices.append(label);
         }
         cashPanel.hidden=false;submit.textContent='Registrar aplicação';status.textContent='';
         cashChoices.disabled=false;cashChoices.querySelector('input')?.focus();
         // r46: sem débito existente para vincular e sem aviso, grava direto (sem segunda aprovação).
         if(!next.matches.length&&!(next.warnings||[]).length)setTimeout(()=>{if(settlementPlan===next&&submit.isConnected)submit.click();},0);
         return;
       }
       const option=cashChoices.querySelector('input:checked')?.value;
       if(!option)return;
       const command={...base,quantity:principal()?'':normalized(quantity.value),
         reference_quote:fixedTerms||assetTerms?'':normalized(price.value),
         settlement_revision:settlementPlan.revision,cash_choice:option==='create'?'create':'link',
         ...(option==='create'?{}:{cash_candidate:option})};
       if(type.value==='other'&&otherFile.files[0])command.attachment=await encodeReceipt(otherFile.files[0]);
       const next=JSON.stringify([scope,command]);
       if(next!==signature){signature=next;key=crypto.randomUUID();}
       const saved=await api('/api/workspaces/'+scope+'/investment-fund-position',
         {...command,request_key:key,...(balanceToken?{balance_confirmation:balanceToken}:{})});
       if(!current(request))return;
       proof='';signature=null;invalidateSettlement();
       if(type.value==='other')otherFile.value='';
       status.textContent=saved.cash_choice==='link'?'Aplicação registrada. Débito existente vinculado.':
         saved.cash_state==='planned'?'Aplicação registrada. Débito previsto no Extrato.':'Aplicação registrada. Débito lançado no Extrato.';
       if(saved.attachment_id){
         const link=make('a','Abrir comprovante');
         link.href='/api/workspaces/'+scope+'/attachments/'+saved.attachment_id;link.target='_blank';link.rel='noopener noreferrer';
         status.append(document.createTextNode(' '),link);
       }
       calculate();
       if(fixedTerms||assetTerms){amount.value='';quantity.value='';manualQuantity=false;calculate();}
       if(fundForm.refresh)await fundForm.refresh();
     }catch(error){if(current(request)){
       if(error.balanceConfirmation){balanceToken=error.balanceConfirmation;submit.textContent='Confirmar saldo negativo';}
       else invalidateSettlement();
       status.textContent=error.message;
     }}
     finally{if(current(request))lock(false);}
   }};
   if((fundForm.instrument?.issuer||fundForm.instrument?.product)&&fundForm.instrument?.product!=='Tesouro Direto'&&!('title' in (fundForm.instrument||{}))){
     const terms=fundForm.instrument;
     type.value=terms.product==='Debênture'?'debenture':terms.product&&terms.product!=='CDB'?'private':'cdb';
     if(type.value==='private')product.value=terms.product;
     issuer.value=terms.issuer||'';issuerCnpj.value=terms.cnpj||'';code.value=terms.code||'';
     cdbExpiry.value=terms.expiry||'';indexer.fill(terms.rate_type||'',terms.rate);
   }
   submit.textContent='Conferir e salvar';type.dispatchEvent(new Event('change'));calculate();
   // r44: aberta na página de um ativo, a aplicação fica nele: tipo e ativo preenchidos, título com o nome e volta ao ativo ao salvar.
   // r46: a cotação de referência é consultada sozinha para qualquer ativo quando o ativo ou a data mudam.
   let autoReferenceTimer=0;
   const autoReference=()=>{clearTimeout(autoReferenceTimer);autoReferenceTimer=setTimeout(()=>{
     const button=[...box.querySelectorAll('button')].find(node=>node.textContent==='Consultar referência'&&node.offsetParent&&!node.disabled);
     if(button)button.click();},350);};
   box.addEventListener('change',event=>{
     const name=event.target.name;
     const settle=form.elements.settlement_day;
     if(name==='day'&&settle&&!settle.value&&event.target.value){settle.value=event.target.value;settle.dispatchEvent(new Event('change',{bubbles:true}));}
     if(name==='day'&&form.elements.market_reference_day&&form.elements.market_reference_day.value!==event.target.value){
       form.elements.market_reference_day.value=event.target.value;form.elements.market_reference_day.dispatchEvent(new Event('input',{bubbles:true}));}
     if(['day','market_identifier','market_reference_day','fixed_title','fixed_treasury_expiry'].includes(name))autoReference();
   });
   const pageAsset=fundForm.asset&&data.assets.find(item=>String(item.id)===String(fundForm.asset));
   if(pageAsset){
     const byKind={'Ação':'stock','BDR':'stock','FII':'fii','FIAGRO':'fiagro','FI-Infra':'infra','FIP':'fip','ETF':'etf','ETF de renda fixa':'etf-fixed',
       'Tesouro Direto':'treasury','CDB':'cdb','Debênture':'debenture','Fundo':'fund','Criptomoeda':'crypto','Moeda':'fx','Imóvel':'property',
       'PGBL':'pgbl','VGBL':'vgbl','COE':'coe','Ação no exterior':'foreign_stock','Outros ativos':'other'};
     const code=byKind[pageAsset.kind]||(['RDB','LCA','LCI','LC','LIG','CRA','CRI','LF'].includes(pageAsset.kind)?'private':'');
     if(code&&(code==='treasury'||(!fundForm.instrument?.issuer&&!fundForm.instrument?.product))){type.value=code;type.dispatchEvent(new Event('change'));}
     if(code==='private'&&!fundForm.instrument){const warn=document.createElement('p');warn.className='positions-import-summary positions-import-warning';
       warn.textContent='Este título ainda não tem as condições cadastradas. Complete-as em Editar ativo para que a aplicação entre neste mesmo ativo.';box.prepend(warn);}
     // r45: dados do ativo vêm preenchidos e travados; o usuário só informa data, valor e quantidade.
     // Sem condições no próprio ativo, usa as de um cadastro irmão (mesmo nome com vencimento) ou a data do nome.
     const sibling=data.assets.find(other=>other.id!==pageAsset.id&&other.fixed_terms&&other.name.startsWith(pageAsset.name));
     const terms={...(sibling?.fixed_terms||{}),...(fundForm.instrument||{})};
     const namedDate=/(\d{2})\/(\d{2})\/(\d{4})/.exec(pageAsset.name);if(!terms.expiry&&namedDate)terms.expiry=namedDate[3]+'-'+namedDate[2]+'-'+namedDate[1];
     const fill=(name,value)=>{const node=form.elements[name];if(!node||value==null||value==='')return;node.value=value;
       node.dispatchEvent(new Event('input',{bubbles:true}));node.dispatchEvent(new Event('change',{bubbles:true}));node.readOnly=true;node.setAttribute('aria-readonly','true');
       node.classList.add('investment-locked-field');const twin=node.closest('label')?.querySelector('input:not([type=date])');if(twin&&twin!==node){twin.readOnly=true;twin.classList.add('investment-locked-field');}};
     if(code==='treasury'){fill('fixed_title',terms.title||pageAsset.name);fill('fixed_treasury_expiry',terms.expiry);
       [...box.querySelectorAll('button')].find(button=>button.textContent==='Abrir cadastro de ativos')?.setAttribute('hidden','');
       setTimeout(()=>[...box.querySelectorAll('button')].find(button=>button.textContent==='Consultar referência'&&button.offsetParent)?.click(),0);}
     if(fundForm.instrument&&['cdb','private','debenture'].includes(type.value))
       for(const name of ['fixed_product','fixed_issuer','fixed_cnpj','fixed_cdb_expiry','fixed_indexer','fixed_indexer_percent','fixed_code'])
         {const node=form.elements[name];if(node&&node.value){node.readOnly=true;if(node.tagName==='SELECT')node.disabled=false,node.classList.add('investment-locked-field'),node.style.pointerEvents='none';}}
     if(form.elements.market_identifier?.value)fill('market_identifier',form.elements.market_identifier.value);
     type.disabled=true;
     const fixedProduct=form.elements.fixed_product;
     if(code==='private'&&fixedProduct&&!fixedProduct.value&&[...fixedProduct.options].some(o=>o.value===pageAsset.kind)){fixedProduct.value=pageAsset.kind;fixedProduct.dispatchEvent(new Event('change',{bubbles:true}));}
     type.disabled=true;progress.hidden=true;
     byId('invest-title').textContent='Nova aplicação · '+pageAsset.name;
     const identifier=form.elements.market_identifier;
     if(identifier){
       identifier.value=pageAsset.ticker||pageAsset.isin||pageAsset.name;identifier.dispatchEvent(new Event('input',{bubbles:true}));
       [...box.querySelectorAll('button')].find(button=>button.textContent==='Consultar referência')?.click();
     }
     const named=form.elements.application_name;if(named&&!named.value)named.value=pageAsset.name;
     const settleDay=form.elements.settlement_day;if(settleDay&&!settleDay.value&&form.elements.day?.value){settleDay.value=form.elements.day.value;settleDay.dispatchEvent(new Event('change',{bubbles:true}));}
     const target=form.elements.account,wanted=fundForm.account||String((pageAsset.positions||[])[0]?.account||'');
     if(target&&!target.value){const opts=[...target.options].filter(o=>o.value);const pick=opts.find(o=>o.value===wanted)||(opts.length===1?opts[0]:null);
       if(pick){target.value=pick.value;target.dispatchEvent(new Event('change',{bubbles:true}));}}
     (target&&!target.value?target:form.elements.invested_amount)?.focus();
   }
 }
 const payoutKinds=[['dividend','Dividendo'],['jcp','Juros sobre capital próprio (JCP)'],['yield','Rendimento'],['coupon','Cupom de juros'],['amortization','Amortização de cotas (reduz o custo)'],['btc','Aluguel de ações (BTC) · crédito'],['restitution','Restituição de capital (reduz o custo)'],['btc_debit','Aluguel de ações (BTC) · débito']];
 function renderDisposal(box,payout=false){
   const status=byId('invest-result'),submit=form.querySelector('.primary');
   const make=(tag,text)=>{
     const element=document.createElement(tag);if(text!==undefined)element.textContent=text;return element;
   };
   const fields=make('div');fields.className='fund-registration-fields'+(payout?' investment-payout-layout':' investment-exit-layout');
   const inputs={};
   const field=(key,title,type='text',options=[])=>{
     const label=make('label',title);label.dataset.field=key;
     const node=make(type==='select'?'select':'input');
     node.name=key;node.required=key!=='receipt'&&!(payout&&key==='day');inputs[key]=node;
     if(type==='select'){
       node.add(new Option('Selecione',''));
       for(const [value,name] of options)node.add(new Option(name,value));
     }else node.type=type;
     label.append(node);fields.append(label);return node;
   };
   const activeAccounts=accounts.filter(a=>a.active&&['investment','brokerage','checking'].includes(a.account_type));
   const accountOptions=activeAccounts.map(a=>[a.id,a.name]);
   const operation=payout?field('payout_type','Tipo de provento','select',payoutKinds):
     field('operation','Operação','select',[['sale','Venda'],['redeem','Resgate']]);
   const account=payout?null:field('account','Conta da posição','select',accountOptions);
   // 1.0089 r11: na lista, o apelido vem antes do nome completo (mais fácil de achar).
   const asset=field('asset','Ativo','select',data.assets.map(a=>[a.id,(a.nickname?a.nickname+' — ':'')+a.name+(a.active?'':' · Inativo')]));
   // r72: FII e Fiagro pagam rendimento; ao escolher um deles, sugere Rendimento no lugar de Dividendo (o usuário pode trocar).
   if(payout)asset.addEventListener('change',()=>{
     const chosen=data.assets.find(a=>String(a.id)===asset.value);
     const text=chosen?[chosen.category,chosen.asset_class,chosen.kind,chosen.class,chosen.name].filter(Boolean).join(' '):'';
     if(/\bFII\b|Fiagro|imobili/i.test(text)&&operation.value==='dividend'){operation.value='yield';operation.dispatchEvent(new Event('change',{bubbles:true}));}
   });
   const day=field('day',payout?'Data do evento (opcional)':'Data da operação','date');
   const cash=field('cash_account','Conta do crédito','select',accountOptions);
   const settlement=field('settlement_day',payout?'Data do pagamento':'Data da liquidação','date');
   // 1.0089 r11 (P_LOTE15_08): o provento lembra a última conta de crédito escolhida para o ativo (neste navegador e espaço).
   if(payout){
     const memoryKey=()=>'terakron.payout-cash.'+workspace+'.'+asset.value;
     cash.addEventListener('change',event=>{if(event.isTrusted&&asset.value&&cash.value){try{localStorage.setItem(memoryKey(),cash.value);}catch{}}});
     // 1.0089 r12 (P_LOTE16_05): também lembra o último tipo de provento do ativo.
     // 1.0089 r13 (P_LOTE17_15): pagamento antes da data do evento avisa (não bloqueia).
     const datesNote=make('small','');datesNote.className='investment-unit-note';datesNote.setAttribute('aria-live','polite');settlement.closest('label').append(datesNote);
     for(const node of [day,settlement])node.addEventListener('change',()=>{const bad=day.value&&settlement.value&&settlement.value<day.value;
       datesNote.textContent=bad?'O pagamento está antes da data do evento; confira as datas.':'';datesNote.classList.toggle('negative',Boolean(bad));});
     const typeKey=()=>'terakron.payout-type.'+workspace+'.'+asset.value;
     operation.addEventListener('change',event=>{if(event.isTrusted&&asset.value&&operation.value){try{localStorage.setItem(typeKey(),operation.value);}catch{}}});
     asset.addEventListener('change',()=>{let saved='';try{saved=localStorage.getItem(typeKey())||'';}catch{}
       if(saved&&saved!==operation.value&&[...operation.options].some(o=>o.value===saved)){operation.value=saved;operation.dispatchEvent(new Event('change',{bubbles:true}));}});
     asset.addEventListener('change',()=>{
       if(cash.value||!asset.value)return;
       let saved='';try{saved=localStorage.getItem(memoryKey())||'';}catch{}
       if(saved&&[...cash.options].some(o=>o.value===saved)){cash.value=saved;cash.dispatchEvent(new Event('change',{bubbles:true}));}
     });
   }
   const quantity=payout?null:field('quantity','Quantidade');
   // 1.0089 r2: venda/resgate com valor bruto, IRRF, IOF e outras despesas; o líquido é calculado (e pode ser editado).
   const costs=payout?null:{gross:field('gross','Valor bruto (R$)'),irrf:field('irrf','IRRF (R$)'),
     iof:field('iof','IOF (R$)'),other_costs:field('other_costs','Outras despesas (R$)')};
   const proceeds=field('proceeds',payout?'Valor líquido a receber (R$)':'Valor líquido (R$)');
   field('receipt',payout?'Comprovante (opcional)':'Referência do comprovante (opcional)').maxLength=80;
   // 1.0089 r9: clipe para anexar o comprovante (PDF ou JPG) ao lançamento do Extrato.
   const receiptFile=make('input');receiptFile.type='file';receiptFile.accept='application/pdf,image/jpeg,.pdf,.jpg,.jpeg';
   {const label=make('label','📎 Anexar comprovante (PDF ou JPG, opcional)');label.dataset.field='receipt_file';label.className='investment-operation-attachment';label.append(receiptFile);fields.append(label);
    // 1.0089 r13 (P_LOTE17_19): tipo e tamanho conferidos ao escolher o arquivo.
    const fileNote=make('small','');fileNote.className='investment-unit-note';fileNote.setAttribute('aria-live','polite');label.append(fileNote);
    receiptFile.addEventListener('change',()=>{const file=receiptFile.files[0];fileNote.textContent='';fileNote.classList.remove('negative');if(!file)return;
      const okType=/\.(pdf|jpe?g)$/i.test(file.name)||['application/pdf','image/jpeg'].includes(file.type);
      const problem=!okType?'Use um arquivo PDF ou JPG.':file.size>2*1024*1024?'O comprovante deve ter até 2 MB.':'';
      if(problem){receiptFile.value='';fileNote.textContent=problem;fileNote.classList.add('negative');}else fileNote.textContent='Será anexado: '+file.name+' ('+(file.size<1024*1024?Math.max(1,Math.round(file.size/1024))+' KB':(file.size/1024/1024).toLocaleString('pt-BR',{maximumFractionDigits:1})+' MB')+')';});}
   proceeds.inputMode='decimal';
   // 1.0089 r14 (P_LOTE18_14): o título do pop-up inclui o ativo escolhido.
   {const title=byId('invest-title');
    asset.addEventListener('change',()=>{const base=title.textContent.split(' · ')[0],name=asset.selectedOptions[0]?.value?asset.selectedOptions[0].text:'';title.textContent=name?base+' · '+name:base;});}
   // 1.0089 r14 (P_LOTE18_04/05/24): avisos do provento (não bloqueiam) e dica do JCP.
   if(payout){
     const payoutNote=make('small','');payoutNote.className='investment-unit-note';payoutNote.setAttribute('aria-live','polite');proceeds.closest('label').append(payoutNote);
     const readMoney=text=>{const c=String(text).trim();if(!c)return NaN;return Number((/^\d{1,3}(?:\.\d{3})+(?:,\d+)?$/.test(c)?c.replaceAll('.',''):c).replace(',','.'));};
     const checkPayout=()=>{const v=readMoney(proceeds.value);
       payoutNote.textContent=proceeds.value.trim()&&v===0?'O valor líquido está zerado; confira o provento.':v>100000?'Valor acima de R$ 100.000: confira se não há zeros a mais.':'';
       payoutNote.classList.toggle('negative',Boolean(payoutNote.textContent));};
     for(const type of ['input','change'])proceeds.addEventListener(type,()=>setTimeout(checkPayout,0));
     const jcpNote=make('small','');jcpNote.className='investment-unit-note';operation.closest('label').append(jcpNote);
     const checkJcp=()=>{const label=operation.selectedOptions[0]?.text||'';jcpNote.textContent=/juros sobre capital|jcp/i.test(label+' '+operation.value)?'JCP costuma ter IR retido na fonte: informe o valor líquido creditado.':'';};
     operation.addEventListener('change',checkJcp);checkJcp();
   }
   const quoteNote=make('small','');quoteNote.className='investment-quote-note';quoteNote.setAttribute('aria-live','polite');
   if(quantity)quantity.closest('label').append(quoteNote);
   if(costs){
     for(const node of Object.values(costs)){node.inputMode='decimal';node.required=false;}
     const parseMoney=text=>{const clean=String(text).trim();if(!clean)return 0;
       const n=Number((/^\d{1,3}(?:\.\d{3})+(?:,\d+)?$/.test(clean)?clean.replaceAll('.',''):clean).replace(',','.'));return Number.isFinite(n)?n:NaN;};
     let netTyped=false,quantityTyped=false,quoteRun=0;
     quoteNote.reset=()=>{netTyped=quantityTyped=false;quoteRun++;};
     proceeds.addEventListener('input',event=>{if(event.isTrusted)netTyped=Boolean(proceeds.value.trim());});
     quantity.addEventListener('input',event=>{if(event.isTrusted){quantityTyped=Boolean(quantity.value.trim());if(quantityTyped)quoteNote.textContent='';}});
     const recompute=()=>{
       const gross=parseMoney(costs.gross.value);
       if(!(gross>0)||netTyped)return;
       const net=gross-parseMoney(costs.irrf.value)-parseMoney(costs.iof.value)-parseMoney(costs.other_costs.value);
       if(Number.isFinite(net))proceeds.value=net.toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2});
     };
     // a máscara de moeda formata o campo depois do evento; calcula em seguida, com o valor já formatado.
     for(const node of Object.values(costs))for(const type of ['input','change'])node.addEventListener(type,()=>setTimeout(recompute,0));
     // Resgate de fundo com CNPJ: busca a cota da data na CVM e calcula a quantidade (bruto ÷ cota). A pessoa pode editar.
     const fundKinds=['Fundo','Fundo de renda fixa','Fundo multimercado','Fundo de ações','Fundo cambial','FMP-FGTS'];
     async function autoQuantity(){
       const run=++quoteRun,chosen=data.assets.find(a=>String(a.id)===asset.value);
       if(quantityTyped||operation.value!=='redeem'||!chosen||!chosen.cnpj||!fundKinds.includes(chosen.kind)||!day.value)return;
       const gross=parseMoney(costs.gross.value)||parseMoney(proceeds.value);
       if(!(gross>0))return;
       quoteNote.textContent='Consultando a cota na CVM…';
       try{
         const q=await api('/api/workspaces/'+workspace+'/investment-fund-quote/'+chosen.id+'?ate='+day.value);
         if(run!==quoteRun||quantityTyped)return;
         if(!q.valor){quoteNote.textContent='Cota não encontrada; informe a quantidade.';return;}
         const unit=Number(q.valor);
         quantity.value=String(Number((gross/unit).toFixed(8))).replace('.',',');
         quantity.dispatchEvent(new Event('change',{bubbles:true}));
         quoteNote.textContent='Cota de '+noteDay(q.data||day.value)+': '+String(q.valor).replace('.',',')+' (CVM). Quantidade calculada pelo '+
           (parseMoney(costs.gross.value)>0?'valor bruto':'valor líquido (aproximada; informe o bruto)')+'; pode editar.';
       }catch(error){if(run===quoteRun)quoteNote.textContent='Cota indisponível agora ('+error.message+'). Informe a quantidade.';}
     }
     for(const node of [costs.gross,proceeds])node.addEventListener('change',autoQuantity);
     for(const node of [asset,day,operation])node.addEventListener('change',()=>{if(!quantityTyped)quoteNote.textContent='';autoQuantity();});
   }
   for(const node of [quantity].filter(Boolean)){node.inputMode='decimal';node.setAttribute('data-investment-decimal','');}
   // 1.0089 r11 (P_LOTE15_06/07/09): posição disponível na data, atalho Tudo e preço por unidade.
   if(quantity){
     const qLabel=quantity.closest('label');
     const all=make('button','Tudo');all.type='button';all.className='investment-quantity-all';all.disabled=true;
     all.title='Preencher com toda a posição disponível na data';all.setAttribute('aria-label','Usar toda a posição disponível');
     const availableNote=make('small','');availableNote.className='investment-available-note';availableNote.setAttribute('aria-live','polite');
     const unitNote=make('small','');unitNote.className='investment-unit-note';
     const closingNote=make('small','');closingNote.className='investment-unit-note investment-closing-note';
     const quoteHint=make('small','');quoteHint.className='investment-unit-note';
     qLabel.append(all,availableNote,unitNote,closingNote);
     if(costs)costs.gross.closest('label').append(quoteHint);
     quantity.addEventListener('input',event=>{if(event.isTrusted)closingNote.textContent='';});
     let availableValue='',availableRun=0,averageCost=null;
     // 1.0089 r15 (P_LOTE19_01/02): preço médio da posição e resultado estimado antes de salvar.
     const resultNote=make('small','');resultNote.className='investment-unit-note investment-result-estimate';resultNote.setAttribute('aria-live','polite');
     proceeds.closest('label').append(resultNote);
     const brl=v=>v.toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
     const showResult=()=>{const q=parseNum(quantity.value),net=parseNum(proceeds.value);resultNote.classList.remove('negative');
       if(averageCost===null||!(q>0)||!(net>0)){resultNote.textContent='';return;}
       const result=net-averageCost*q;resultNote.textContent='Resultado estimado: '+brl(result)+' (custo '+brl(averageCost*q)+').';resultNote.classList.toggle('negative',result<0);};
     for(const node of [quantity,proceeds,...(costs?Object.values(costs):[])])for(const type of ['input','change'])node.addEventListener(type,()=>setTimeout(showResult,30));
     // 1.0089 r20 (P_LOTE19_31): IRRF estimado de renda fixa pela tabela regressiva (sugestão; LCI/LCA isentas).
     if(costs){
       const irHint=make('small','');irHint.className='investment-unit-note investment-ir-hint';costs.irrf.closest('label').append(irHint);
       const showIr=()=>{irHint.replaceChildren();const chosen=data.assets.find(a=>String(a.id)===asset.value);
         const kind=String(chosen?.kind||'');if(!/^(CDB|RDB|LC|LF|LIG|CRI|CRA|Debênture|Tesouro|T[ií]tulo p[uú]blico)/i.test(kind)&&!/tesouro/i.test(chosen?.name||''))return;
         if(/^(LCI|LCA|CRI|CRA)$/i.test(kind)){irHint.textContent='Isento de IR para pessoa física: deixe o IRRF em branco, salvo retenção informada.';return;}
         const q=parseNum(quantity.value),gross=parseNum(costs.gross.value);
         if(averageCost===null||!(q>0)||!(gross>0))return;
         const gain=gross-averageCost*q;if(!(gain>0)){irHint.textContent='Sem ganho estimado: não há IR a reter.';return;}
         irHint.append('IR sobre o ganho de '+gain.toLocaleString('pt-BR',{style:'currency',currency:'BRL'})+' pelo prazo: ');
         for(const [rate,label] of [[22.5,'até 180 dias'],[20,'181–360'],[17.5,'361–720'],[15,'acima de 720']]){
           const value=Math.round(gain*rate)/100,button=make('button',rate.toLocaleString('pt-BR')+'%');button.type='button';button.className='investment-review-link';
           button.title=label+': '+value.toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
           button.onclick=()=>{costs.irrf.value=value.toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2,useGrouping:false});costs.irrf.dispatchEvent(new Event('input',{bubbles:true}));costs.irrf.dispatchEvent(new Event('change',{bubbles:true}));};
           irHint.append(button,' ');}
         irHint.append('(estimativa; confira o informe do banco).');};
       for(const node of [quantity,asset,costs.gross])for(const type of ['input','change'])node.addEventListener(type,()=>setTimeout(showIr,40));
       for(const node of [account,asset,day])node.addEventListener('change',()=>setTimeout(showIr,1600));
     }
     const shownQty=value=>String(value).replace('.',',');
     async function refreshAvailable(){
       const run=++availableRun;availableValue='';averageCost=null;all.disabled=true;availableNote.textContent='';
       if(!account.value||!asset.value||!day.value)return;
       try{
         const r=await api('/api/workspaces/'+workspace+'/investment-disposal-available',{account:account.value,asset:asset.value,day:day.value});
         if(run!==availableRun)return;
         availableValue=r.available||'0';all.disabled=!(Number(availableValue)>0);
         averageCost=r.cost_cents!==undefined&&Number(r.held)>0?Number(r.cost_cents)/100/Number(r.held):null;
         // 1.0089 r12 (P_LOTE16_07): sem posição, mensagem clara.
         availableNote.textContent=Number(availableValue)>0?'Disponível na data: '+shownQty(availableValue)+(r.held&&r.held!==availableValue?' (em carteira: '+shownQty(r.held)+')':''):
           Number(r.held)>0?'Sem quantidade livre na data: operações posteriores usam a posição (em carteira: '+shownQty(r.held)+').':'Sem posição deste ativo nesta conta na data.';
         if(averageCost!==null&&availableNote.textContent)availableNote.textContent+=' · preço médio '+averageCost.toLocaleString('pt-BR',{style:'currency',currency:'BRL',maximumFractionDigits:4});
         showResult();
       }catch(error){if(run===availableRun)availableNote.textContent='';}
     }
     all.onclick=()=>{if(!availableValue)return;quantity.value=shownQty(availableValue);closingNote.textContent='Toda a posição disponível: a posição nesta conta fica zerada após a operação.';quantity.dispatchEvent(new Event('input',{bubbles:true}));quantity.dispatchEvent(new Event('change',{bubbles:true}));quantity.focus();};
     for(const node of [account,asset,day])node.addEventListener('change',refreshAvailable);
     const parseNum=text=>{const c=String(text).trim();if(!c)return NaN;return Number((/^\d{1,3}(?:\.\d{3})+(?:,\d+)?$/.test(c)?c.replaceAll('.',''):c).replace(',','.'));};
     const unitPrice=()=>{
       const q=parseNum(quantity.value),v=parseNum(proceeds.value);
       unitNote.textContent=q>0&&v>0?'Líquido por unidade: R$ '+(v/q).toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:6}):'';
     };
     for(const node of [quantity,proceeds])for(const type of ['input','change'])node.addEventListener(type,()=>setTimeout(unitPrice,0));
     if(costs)for(const node of Object.values(costs))node.addEventListener('change',()=>setTimeout(unitPrice,0));
     quantity.terakronRefreshAvailable=refreshAvailable;
     // 1.0089 r12 (P_LOTE16_02/03/04/09): datas e contas acompanham a operação; dica do bruto pela última cotação.
     let settlementTyped=false;
     settlement.addEventListener('input',event=>{if(event.isTrusted)settlementTyped=true;});
     settlement.addEventListener('change',event=>{if(event.isTrusted)settlementTyped=true;});
     day.addEventListener('change',()=>{if(!settlementTyped&&day.value&&(!settlement.value||settlement.value<day.value||settlement.dataset.followsDay==='1')){settlement.value=day.value;settlement.dataset.followsDay='1';settlement.dispatchEvent(new Event('change',{bubbles:true}));}});
     settlement.dataset.followsDay='1';
     const accountKey=()=>'terakron.exit-account.'+workspace+'.'+asset.value;
     account.addEventListener('change',event=>{
       if(event.isTrusted&&asset.value&&account.value){try{localStorage.setItem(accountKey(),account.value);}catch{}}
       if(account.value&&!cash.value&&[...cash.options].some(o=>o.value===account.value)){cash.value=account.value;cash.dispatchEvent(new Event('change',{bubbles:true}));}
     });
     asset.addEventListener('change',()=>{
       if(account.value||!asset.value)return;
       let saved='';try{saved=localStorage.getItem(accountKey())||'';}catch{}
       if(saved&&[...account.options].some(o=>o.value===saved)){account.value=saved;account.dispatchEvent(new Event('change',{bubbles:true}));}
     });
     const quoteFor=()=>{
       const rows=(data.quotes||[]).filter(q=>String(q.asset)===asset.value&&(!day.value||q.day<=day.value));
       return rows.sort((a,b)=>a.day<b.day?1:-1)[0];
     };
     const showQuoteHint=()=>{
       const q=quoteFor(),n=parseNum(quantity.value),price=q?Number(String(q.price).replace(',','.')):NaN;
       quoteHint.textContent=q&&n>0&&price>0?'Pela cotação de '+noteDay(q.day)+' ('+price.toLocaleString('pt-BR',{style:'currency',currency:'BRL'})+'): cerca de '+(n*price).toLocaleString('pt-BR',{style:'currency',currency:'BRL'})+'.':'';
     };
     for(const node of [quantity,asset,day])for(const type of ['input','change'])node.addEventListener(type,()=>setTimeout(showQuoteHint,0));
     // 1.0089 r13 (P_LOTE17_01/02): operação sugerida pelo tipo do ativo ou a última usada para ele.
     const operationKey=()=>'terakron.exit-operation.'+workspace+'.'+asset.value;
     operation.addEventListener('change',event=>{if(event.isTrusted&&asset.value&&operation.value){try{localStorage.setItem(operationKey(),operation.value);}catch{}}});
     asset.addEventListener('change',()=>{
       if(operation.value||!asset.value)return;
       let saved='';try{saved=localStorage.getItem(operationKey())||'';}catch{}
       const chosen=data.assets.find(a=>String(a.id)===asset.value);
       const text=chosen?[chosen.kind,chosen.asset_class,chosen.category].filter(Boolean).join(' '):'';
       const guess=saved||(/fundo|cdb|rdb|lci|lca|lc\b|lig|cri|cra|deb[êe]nture|tesouro|t[íi]tulo|fmp|renda fixa/i.test(text)?'redeem':text?'sale':'');
       if(guess&&[...operation.options].some(o=>o.value===guess)){operation.value=guess;operation.dispatchEvent(new Event('change',{bubbles:true}));}
     });
     // P_LOTE17_03: dicas dos custos.
     if(costs){costs.irrf.title='Imposto de renda retido na fonte informado na nota ou no extrato.';
       costs.iof.title='IOF cobrado no resgate (aplicações com menos de 30 dias).';
       costs.other_costs.title='Corretagem, emolumentos, taxas de custódia ou outras despesas descontadas.';}
     // P_LOTE17_12: quantidade vinda do Tudo é limpa quando conta, ativo ou data mudam.
     const allButton=qLabel.querySelector('.investment-quantity-all');
     allButton.addEventListener('click',()=>{quantity.dataset.fromAll='1';});
     quantity.addEventListener('input',event=>{if(event.isTrusted)delete quantity.dataset.fromAll;});
     for(const node of [account,asset,day])node.addEventListener('change',()=>{
       if(quantity.dataset.fromAll){delete quantity.dataset.fromAll;quantity.value='';closingNote.textContent='Conta, ativo ou data mudaram: confira a quantidade (use Tudo de novo, se quiser).';}
     });
     // P_LOTE17_13/14: custos acima do bruto e líquido diferente de bruto menos custos.
     const costsNote=make('small','');costsNote.className='investment-unit-note investment-costs-warning';costsNote.setAttribute('aria-live','polite');
     proceeds.closest('label').append(costsNote);
     const checkCosts=()=>{
       costsNote.textContent='';costsNote.classList.remove('negative');
       if(!costs)return;
       const gross=parseNum(costs.gross.value);if(!(gross>0))return;
       const spent=['irrf','iof','other_costs'].map(k=>parseNum(costs[k].value)).filter(n=>n>0).reduce((a,b)=>a+b,0);
       const money=n=>n.toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
       if(spent>gross){costsNote.textContent='Os custos ('+money(spent)+') passam do valor bruto ('+money(gross)+').';costsNote.classList.add('negative');return;}
       const net=parseNum(proceeds.value),expected=Math.round((gross-spent)*100)/100;
       if(net>0&&Math.abs(net-expected)>=0.005){costsNote.textContent='O líquido difere de bruto menos custos ('+money(expected)+'). Confira antes de salvar.';costsNote.classList.add('negative');}
     };
     for(const node of [proceeds,...(costs?Object.values(costs):[])])for(const type of ['input','change'])node.addEventListener(type,()=>setTimeout(checkCosts,0));
     // P_LOTE17_16: data da operação no futuro avisa na hora.
     const futureNote=make('small','');futureNote.className='investment-unit-note';futureNote.setAttribute('aria-live','polite');day.closest('label').append(futureNote);
     const todayIso=()=>{const d=new Date();return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');};
     day.addEventListener('change',()=>{futureNote.textContent=day.value&&day.value>todayIso()?'A data da operação deve ser até hoje.':'';futureNote.classList.toggle('negative',Boolean(futureNote.textContent));});
     // 1.0089 r14 (P_LOTE18_01/02): Limpar custos e Recalcular o líquido.
     if(costs){
       const clear=make('button','Limpar custos');clear.type='button';clear.className='investment-review-link investment-costs-clear';
       clear.title='Zerar IRRF, IOF e outras despesas';costs.other_costs.closest('label').append(clear);
       clear.onclick=()=>{for(const k of ['irrf','iof','other_costs']){costs[k].value='';costs[k].dispatchEvent(new Event('input',{bubbles:true}));costs[k].dispatchEvent(new Event('change',{bubbles:true}));}};
       const recalc=make('button','Recalcular');recalc.type='button';recalc.className='investment-review-link';recalc.hidden=true;proceeds.closest('label').append(recalc);
       recalc.onclick=()=>{const gross=parseNum(costs.gross.value),spent=['irrf','iof','other_costs'].map(k=>parseNum(costs[k].value)).filter(n=>n>0).reduce((a,b)=>a+b,0);
         if(gross>0){proceeds.value=(gross-spent).toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2});proceeds.dispatchEvent(new Event('change',{bubbles:true}));setTimeout(checkCosts,0);}};
       for(const node of [proceeds,...Object.values(costs)])for(const type of ['input','change'])node.addEventListener(type,()=>setTimeout(()=>{recalc.hidden=!costsNote.textContent.startsWith('O líquido difere');},5));
     }
     // P_LOTE18_03: Resgate escolhido para ação/FII avisa (não bloqueia).
     const operationNote=make('small','');operationNote.className='investment-unit-note';operationNote.setAttribute('aria-live','polite');operation.closest('label').append(operationNote);
     const checkOperation=()=>{const chosen=data.assets.find(a=>String(a.id)===asset.value);const text=chosen?[chosen.kind,chosen.asset_class,chosen.category].filter(Boolean).join(' '):'';
       operationNote.textContent=operation.value==='redeem'&&/a[çc][ãa]o|\bfii\b|fiagro|bdr|\betf\b/i.test(text)?'Ações e FII normalmente são vendidos; confira a operação.':'';};
     for(const node of [operation,asset])node.addEventListener('change',checkOperation);
     // P_LOTE18_06: valor muito alto (possível erro de digitação).
     const bigNote=make('small','');bigNote.className='investment-unit-note';proceeds.closest('label').append(bigNote);
     const checkBig=()=>{const v=parseNum(proceeds.value);bigNote.textContent=v>1000000?'Valor acima de R$ 1.000.000: confira se não há zeros a mais.':'';};
     for(const node of [proceeds,...(costs?Object.values(costs):[])])for(const type of ['input','change'])node.addEventListener(type,()=>setTimeout(checkBig,20));
     // P_LOTE18_15/16: casas decimais e quantidade acima do disponível, na hora.
     const qtyNote=make('small','');qtyNote.className='investment-unit-note';qtyNote.setAttribute('aria-live','polite');qLabel.append(qtyNote);
     const checkQty=()=>{const raw=quantity.value.trim(),decimals=(raw.split(',')[1]||'').length,q=parseNum(raw),free=Number(availableValue);
       qtyNote.textContent=decimals>8?'Use no máximo 8 casas decimais.':availableValue!==''&&q>free?'A quantidade passa do disponível na data ('+shownQty(availableValue)+').':'';
       qtyNote.classList.toggle('negative',Boolean(qtyNote.textContent));};
     for(const type of ['input','change'])quantity.addEventListener(type,()=>setTimeout(checkQty,0));
     for(const node of [account,asset,day])node.addEventListener('change',()=>setTimeout(checkQty,1500));
     // P_LOTE18_17: clicar em Disponível na data preenche a quantidade.
     availableNote.classList.add('investment-available-click');availableNote.title='Clique para usar toda a posição disponível';
     availableNote.addEventListener('click',()=>{if(!allButton.disabled)allButton.click();});
   }
   const hint=make('small','Informe o principal que está saindo da posição. Inclua rendimentos no valor líquido recebido.');
   if(quantity)quantity.closest('label').append(hint);hint.hidden=true;
   const cashPanel=make('section');cashPanel.className='fund-registration-settlement';cashPanel.hidden=true;
   const position=make('p'),summary=make('p'),options=make('fieldset');
   position.hidden=payout;
   cashPanel.append(make('h3','Conferir crédito no Extrato'),position,summary,options);
   if(payout){
     // r69: formulário de provento em grade de 3 colunas e atalho para os proventos publicados pela B3.
     fields.classList.add('investment-payout-fields');
     const fromB3=make('button','Buscar na B3');fromB3.type='button';fromB3.className='investment-review-link investment-payout-b3';
     fromB3.title='Proventos de ações e FIIs publicados pela B3 desde 01/01/2026, pela sua posição na data-com';
     fromB3.onclick=()=>window.terakronB3Payouts?.(asset.value||undefined);
     box.append(fromB3);
   }
   box.append(fields,cashPanel);
   settlement.value=disposalForm?.payment||currentFinanceDay();
   if(!payout){day.value=settlement.value;operation.value=disposalForm?.operation||'';}
   else{
     day.value=disposalForm?.eventDay||'';
     operation.value=disposalForm?.payoutType||'';
     if(operation.value==='coupon'&&disposalForm?.instrument){
       for(const option of operation.options)option.hidden=option.value!=='coupon';
       asset.disabled=true;
     }
     inputs.receipt.value=disposalForm?.receipt||'';
   // 1.0089 r15 (P_LOTE19_46): mostra a última referência usada como modelo de numeração.
   {const key='terakron.last-receipt.'+workspace+(payout?'.payout':'.exit');try{const last=localStorage.getItem(key);if(last)inputs.receipt.placeholder='Última: '+last;}catch(e){}
    inputs.receipt.addEventListener('change',()=>{const v=inputs.receipt.value.trim();if(v)try{localStorage.setItem(key,v.slice(0,80));}catch(e){}});}
   }
   if(account)account.value=disposalForm?.account||'';
   cash.value=disposalForm?.account||'';
   if(disposalForm?.asset)asset.value=disposalForm.asset;
   if(disposalForm?.cents)proceeds.value=(disposalForm.cents/100).toFixed(2).replace('.',',');
   const couponContext=payout&&disposalForm?.payoutType==='coupon'&&Boolean(disposalForm?.instrument);
   if(payout){
     const coupon=Array.from(operation.options).find(option=>option.value==='coupon');
     const income=Array.from(operation.options).find(option=>option.value==='yield');
     let suggested=false;
     operation.addEventListener('change',()=>{suggested=false;});
     const syncCoupon=()=>{
       const kind=data.assets.find(item=>String(item.id)===asset.value)?.kind;
       const fund=['FII','Fundo','FIAGRO','FI-Infra'].includes(kind);
       // r72: Cupom de juros sempre visível; sugerido para renda fixa com cupom (Tesouro, debêntures, CRI/CRA...).
       const fixed=['Tesouro Direto','CDB','RDB','LCA','LCI','LC','LIG','CRA','CRI','LF','Debênture'].includes(kind);
       income.textContent=fund?'Rendimento (provento do fundo)':'Rendimento';
       if(suggested){operation.value='';suggested=false;}
       if(fund&&!operation.value){operation.value='yield';suggested=true;}
       if(fixed&&!operation.value){operation.value='coupon';suggested=true;}
       coupon.disabled=false;coupon.hidden=false;
     };
     asset.addEventListener('change',syncCoupon);syncCoupon();
   }
   let cashEdited=false,saving=false,preview=null,requestKey='',lastCommand='';
   const decimalForPayload=value=>{
     const clean=value.trim();
     return (/^\d{1,3}(?:\.\d{3})+(?:,\d+)?$/.test(clean)?clean.replaceAll('.',''):clean).replace(',','.');
   };
   const label=()=>payout?'provento':operation.value==='redeem'?'resgate':'venda';
   function sync(){
     submit.textContent=preview?'Registrar '+label():'Conferir e salvar';
     submit.disabled=saving||Boolean(preview&&!options.querySelector('input:checked'));
   }
   function reset(){
     preview=null;cashPanel.hidden=true;status.textContent='';sync();
   }
   function quantityLabel(){
     if(!quantity)return;
     const kind=data.assets.find(item=>String(item.id)===asset.value)?.kind;
     hint.hidden=!['CDB','RDB','LCA','LCI','LC','LIG','CRA','CRI','LF','Debênture'].includes(kind);
     quantity.closest('label').firstChild.textContent=hint.hidden?'Quantidade':'Principal retirado (R$)';
   }
   asset.addEventListener('change',quantityLabel);
   account?.addEventListener('change',()=>{if(!cashEdited)cash.value=account.value;reset();});
   cash.addEventListener('change',()=>{cashEdited=true;});
   fields.addEventListener('input',reset);
   fields.addEventListener('change',reset);
   const lock=value=>{
     saving=choice.disabled=options.disabled=value;
     for(const input of Object.values(inputs))input.disabled=value||(couponContext&&input===asset);
     sync();
   };
   const formatQuantity=value=>hint.hidden?String(value).replace('.',','):money.format(Number(value));
   disposalForm={...disposalForm,async submit(){
     if(saving)return;
     const scope=workspace, sequence=managementRequest;
     const valid=()=>current(sequence)&&choice.value===(payout?'payout-new':'investment-exit')&&fields.isConnected;
     const values=Object.fromEntries(Object.entries(inputs).map(([name,input])=>[name,input.value.trim()]));
     if(!payout)values.quantity=decimalForPayload(values.quantity);
     if(!payout)for(const key of ['gross','irrf','iof','other_costs'])values[key]=decimalForPayload(values[key]);
     values.proceeds=decimalForPayload(values.proceeds);
     const address='/api/workspaces/'+scope+(payout?'/investment-payout':'/investment-disposal');
     lock(true);
     try{
       if(!preview){
         const next=await api(address+'-preview',values);
         if(!valid())return;
         preview=next;
         if(!payout)position.textContent='Posição na data · '+formatQuantity(next.held)+' → '+formatQuantity(next.remaining);
         summary.textContent=[next.cash_name,noteDay(next.settlement_day),money.format(next.cents/100)].join(' · ');
         options.replaceChildren(make('legend',payout?'Crédito do provento':'Crédito da '+(operation.value==='sale'?'venda':'operação')));
         for(const match of next.matches.length?next.matches:[null]){
           const row=make('label'),radio=make('input');radio.type='radio';radio.name='disposal_credit';
           radio.value=match?.id||'create';radio.checked=!match||next.matches.length===1;radio.onchange=sync;
           row.append(radio,document.createTextNode(match?
             'Vincular · '+match.description+' · '+(match.state==='planned'?'Previsto':'Realizado'):
             next.future?'Criar crédito previsto no Extrato':'Criar crédito no Extrato'));
           options.append(row);
         }
         // r44: sem crédito existente para vincular, a única opção é criar; grava direto, sem segunda aprovação.
         // r65: um único crédito compatível já no Extrato é vinculado direto (Wilson: etapa desnecessária); só pergunta com mais de um.
         if(next.matches.length>1){cashPanel.hidden=false;options.disabled=false;status.textContent='';
           options.querySelector('input')?.focus();return;}
         // 1.0089 r2: provável duplicidade (outro provento do mesmo ativo, conta e pagamento) — avisa e pede um segundo clique.
         if(next.warnings?.length){cashPanel.hidden=false;options.disabled=false;
           for(const text of next.warnings){const warn=make('p','⚠ '+text);warn.className='investment-date-warning';options.append(warn);}
           status.textContent='Confira o aviso e clique de novo para registrar.';return;}
       }
       const target=options.querySelector('input:checked')?.value;
       if(!target)return;
       const command={...values,cash_choice:target==='create'?'create':'link',settlement_revision:preview.revision,
         ...(target==='create'?{}:{cash_candidate:target})};
       const file=receiptFile.files?.[0];
       if(file){if(file.size>2*1024*1024)throw new Error('Selecione um comprovante de até 2 MB.');command.attachment=await encodeReceipt(file);}
       const serialized=JSON.stringify(command);
       if(serialized!==lastCommand){lastCommand=serialized;requestKey=crypto.randomUUID();}
       const saved=await api(address,{...command,request_key:requestKey});
       if(!valid())return;
       // 1.0089 r20 (P_LOTE19_19/20): resumo do que foi gravado (ativo, valor, conta e data de crédito).
       const savedSummary=(()=>{const pick=node=>node?.selectedOptions?.[0]?.value?node.selectedOptions[0].text:'';
         const dayText=v=>v?v.split('-').reverse().join('/'):'';
         const parts=[pick(asset),proceeds.value?'R$ '+proceeds.value:'',pick(cash)||pick(account),dayText(settlement.value)?'crédito em '+dayText(settlement.value):''].filter(Boolean);
         return parts.length?' '+parts.join(' · ')+'.':'';})();
       if(quantity)quantity.value='';
       proceeds.value='';inputs.receipt.value='';receiptFile.value='';lastCommand='';reset();
       if(costs){for(const node of Object.values(costs))node.value='';quoteNote.textContent='';quoteNote.reset?.();}
       // 1.0089 r14 (P_LOTE18_30): avisos e dicas limpos depois de salvar.
       for(const note of fields.querySelectorAll('.investment-unit-note')){note.textContent='';note.classList.remove('negative');}
       status.textContent=(payout?'Provento registrado. ':operation.value==='redeem'?'Resgate registrado. ':'Venda registrada. ')+
         (saved.cash_choice==='link'?'Crédito existente vinculado.':
           saved.cash_state==='planned'?'Crédito previsto no Extrato.':'Crédito lançado no Extrato.')+savedSummary;
       if(disposalForm.refresh)await disposalForm.refresh();
       // r72: depois de salvar o provento, pergunta o próximo passo: novo lançamento ou encerrar (volta a Proventos).
       if(payout){
         const box=document.createElement('dialog');box.className='saved-choice-dialog';box.setAttribute('aria-labelledby','saved-choice-title');
         const title=document.createElement('h2');title.id='saved-choice-title';title.textContent='Lançamento realizado';
         const text=document.createElement('p');text.textContent=status.textContent;
         const row=document.createElement('div');row.className='saved-choice-actions';
         const again=document.createElement('button');again.type='button';again.textContent='Novo lançamento';again.className='primary';
         const done=document.createElement('button');done.type='button';done.textContent='Encerrar';done.className='investment-secondary-button';
         row.append(done,again);box.append(title,text,row);document.body.append(box);
         const finish=()=>{box.close();box.remove();};
         again.onclick=()=>{finish();status.textContent='';(inputs.asset||disposalForm.querySelector('select,input'))?.focus();};
         done.onclick=()=>{finish();
           // r72: o formulário fica no painel de Investimentos; fechá-lo e abrir a área Proventos.
           document.getElementById('invest-close')?.click();
           [...document.querySelectorAll('nav button')].find(b=>b.textContent.trim()==='Proventos')?.click();};
         box.addEventListener('cancel',event=>{event.preventDefault();finish();});
         box.showModal();again.focus();
       }
     }catch(error){if(valid()){
       reset();status.textContent=error.message;
       if(inputs[error.field]){lock(false);inputs[error.field].focus();}
     }}
     finally{if(valid())lock(false);}
   }};
   quantityLabel();sync();
 }
 // 08/12/2026: posição inicial com busca, ativo novo no próprio formulário e posição por valor para títulos privados.
 const positionByValueKinds=new Set(['CDB','RDB','LCA','LCI','LC','LIG','CRA','CRI','LF','Debênture','COE']);
 const positionFold=value=>String(value||'').normalize('NFD').replace(/\p{M}/gu,'').toLowerCase();
 const plainDecimal=value=>{const s=String(value||'').trim().replace(/\s/g,'');return s.includes(',')?s.replace(/\./g,'').replace(',','.'):s;};
 function enhancePositionAdd(box,classes){
   const select=form.elements.asset,assetLabel=select.closest('label');
   const quantity=form.elements.quantity,average=form.elements.average_price;
   const search=document.createElement('input');
   search.type='search';search.className='position-asset-search';search.placeholder='Digite o código ou o nome do ativo';
   search.setAttribute('aria-label','Buscar ativo');search.autocomplete='off';
   assetLabel.insertBefore(search,select);
   select.add(new Option('+ Cadastrar ativo novo','__new'));
   const note=document.createElement('small');note.className='position-asset-note';note.setAttribute('aria-live','polite');
   assetLabel.append(note);
   const field=(text,name,options)=>{
     const label=document.createElement('label'),input=document.createElement(options?'select':'input');
     label.textContent=text;input.name='position_'+name;
     if(options){input.add(new Option('Selecione',''));for(const v of options)input.add(new Option(v,v));}
     else if(name.endsWith('value')){input.inputMode='decimal';input.placeholder='0,00';}
     label.append(input);return [label,input];
   };
   const fresh=document.createElement('fieldset');fresh.className='position-new-asset';fresh.hidden=true;
   const legend=document.createElement('legend');legend.textContent='Ativo novo';
   const [nameLabel,nameInput]=field('Nome do ativo (como aparece na corretora)','name');
   const [classLabel,classInput]=field('Classe','class',classes);
   const [tickerLabel,tickerInput]=field('Código de negociação (opcional)','ticker');tickerInput.maxLength=20;
   const [issuerLabel,issuerInput]=field('Emissor','issuer');
   const [cnpjLabel,cnpjInput]=field('CNPJ do emissor (opcional)','cnpj');cnpjInput.maxLength=18;
   const rateLabel=document.createElement('label'),rateType=document.createElement('select');
   rateLabel.textContent='Indexador';rateType.name='position_rate_type';rateType.add(new Option('Selecione',''));
   for(const [id,text] of [['ipca','IPCA + taxa'],['cdi','% do CDI'],['cdi-plus','CDI + taxa'],['fixed','Prefixado'],['selic','% da Selic'],['igpm','IGP-M + taxa'],['tr','TR + taxa']])rateType.add(new Option(text,id));
   rateLabel.append(rateType);
   const [rateValueLabel,rateInput]=field('Taxa (% a.a. ou % do índice)','rate');rateInput.inputMode='decimal';rateInput.setAttribute('data-investment-decimal','');rateInput.placeholder='8,81';
   const [expiryLabel,expiryInput]=field('Vencimento','expiry');expiryInput.type='date';
   const [codeLabel,codeInput]=field('Código do título (CETIP/B3, opcional)','code');codeInput.maxLength=40;codeInput.placeholder='CRA0220073P';
   const titleFields=[issuerLabel,cnpjLabel,rateLabel,rateValueLabel,expiryLabel,codeLabel];
   fresh.append(legend,nameLabel,classLabel,tickerLabel,...titleFields);assetLabel.after(fresh);
   const [valueLabel,valueInput]=field('Valor da posição na data em R$','value');
   const [appliedLabel,appliedInput]=field('Valor aplicado em R$ (opcional)','applied_value');
   const valueHint=document.createElement('small');valueHint.className='position-asset-note';
   valueHint.textContent='Para CRA, CDB e outros títulos sem quantidade: informe o valor da posição. Nada é lançado no Extrato.';
   valueLabel.append(valueHint);
   average.closest('label').after(valueLabel,appliedLabel);
   const kind=()=>select.value==='__new'?classInput.value:data.assets.find(a=>String(a.id)===select.value)?.kind;
   let created=null,autoName='';
   function sync(){
     const isNew=select.value==='__new',byValue=positionByValueKinds.has(kind());
     const title=isNew&&byValue&&classInput.value!=='COE';
     fresh.hidden=!isNew;nameInput.required=isNew&&!title;classInput.required=isNew;
     nameLabel.hidden=tickerLabel.hidden=title;
     for(const label of titleFields)label.hidden=!title;
     issuerInput.required=rateType.required=rateInput.required=expiryInput.required=title;
     for(const input of [quantity,average]){input.closest('label').hidden=byValue;input.disabled=byValue;}
     quantity.required=!byValue;
     valueLabel.hidden=appliedLabel.hidden=!byValue;valueInput.required=byValue;valueInput.disabled=appliedInput.disabled=!byValue;
   }
   search.addEventListener('input',()=>{
     const words=positionFold(search.value).split(/\s+/).filter(Boolean);let shown=0,last=null;
     for(const option of select.options){
       if(!option.value||option.value==='__new'){option.hidden=false;continue;}
       const hit=words.every(w=>positionFold(option.text+' '+(option.dataset.nickname||'')).includes(w));option.hidden=!hit;
       if(hit){shown++;last=option;}
     }
     const target=!words.length?null:shown===1?last.value:!shown?'__new':select.selectedOptions[0]?.hidden?'':null;
     if(target!==null&&select.value!==target){
       select.value=target;select.dispatchEvent(new Event('change',{bubbles:true}));
     }
     if(select.value==='__new'&&!shown&&nameInput.value===autoName)nameInput.value=autoName=search.value.trim();
     note.textContent=!words.length?'':shown?shown+(shown===1?' ativo encontrado.':' ativos encontrados.'):'Nenhum ativo encontrado: complete o cadastro do ativo novo abaixo.';
   });
   search.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();select.focus();}});
   select.addEventListener('change',()=>{
     if(select.value==='__new'&&!nameInput.value&&search.value.trim())nameInput.value=autoName=search.value.trim();
     sync();
   });
   classInput.addEventListener('change',sync);
   sync();
   return {
     title:()=>select.value==='__new'&&positionByValueKinds.has(classInput.value)&&classInput.value!=='COE'?{product:classInput.value,issuer:issuerInput.value.trim(),cnpj:cnpjInput.value.trim(),rate_type:rateType.value,rate:plainDecimal(rateInput.value),expiry:expiryInput.value,code:codeInput.value.trim().toUpperCase()}:null,
     newAsset:()=>select.value==='__new'?{name:nameInput.value.trim(),asset_class:classInput.value,ticker:tickerInput.value.trim().toUpperCase()}:null,
     byValue:()=>positionByValueKinds.has(kind())?{value:plainDecimal(valueInput.value),applied:plainDecimal(appliedInput.value)}:null,
     created:(signature,id)=>{if(id!==undefined)created={signature,id};return created&&created.signature===signature?created.id:null;},
     focusName:()=>nameInput.focus()
   };
 }
 // 1.0088 r31: importar posições iniciais de uma planilha (XLSX ou CSV). O servidor só lê e confere;
 // o registro usa as mesmas operações da posição inicial (ativo, posição e valor), linha a linha.
 function renderPositionsImport(box){
   const element=(tag,text)=>{const node=document.createElement(tag);node.textContent=text;return node;};
   const day=form.elements.day,account=form.elements.account;
   const fieldset=document.createElement('fieldset');fieldset.className='positions-import';
   const legend=document.createElement('legend');legend.textContent='Planilha de posições';
   const file=document.createElement('input');file.type='file';file.accept='.xlsx,.csv';file.name='positions_file';
   const fileLabel=document.createElement('label');fileLabel.textContent='Arquivo .xlsx ou .csv';fileLabel.append(file);
   const help=element('p','Use colunas como Ativo, Classe, Código, Quantidade, Preço médio, Valor de aquisição e Saldo. O quadro “Posição em 31/12” do relatório de IR exportado para planilha também é aceito.');
   help.className='positions-import-help';
   const summary=element('p','');summary.className='positions-import-summary';summary.setAttribute('aria-live','polite');
   const wrap=document.createElement('div');wrap.className='positions-import-table';
   fieldset.append(legend,fileLabel,help,summary,wrap);box.append(fieldset);
   const submit=form.querySelector('.primary');submit.textContent='Registrar posições marcadas';submit.disabled=true;
   let preview=null,content=null,reading=0,touched=false;
   day.addEventListener('input',()=>{touched=true;});
   const fmt=value=>value===''?'—':Number(value).toLocaleString('pt-BR',{maximumFractionDigits:8});
   const moneyCell=value=>{const cell=document.createElement('td');if(value==='')cell.textContent='—';else balanceText(Math.round(Number(value)*100),cell);return cell;};
   function draw(){
     wrap.replaceChildren();if(!preview)return;
     const table=document.createElement('table'),head=document.createElement('tr');
     for(const title of ['','Ativo','Classe','Quantidade','Preço médio','Saldo na data','Situação'])head.append(element('th',title));
     const thead=document.createElement('thead');thead.append(head);const body=document.createElement('tbody');
     for(const row of preview.rows){
       const line=document.createElement('tr');line.dataset.status=row.status;
       const pick=document.createElement('input');pick.type='checkbox';pick.checked=row.status==='pronta';pick.disabled=row.status!=='pronta';
       pick.setAttribute('aria-label','Registrar '+row.name);pick.onchange=()=>{row.selected=pick.checked;count();};row.selected=pick.checked;
       const first=document.createElement('td');first.append(pick);
       const name=document.createElement('td');name.textContent=row.name;
       if(row.asset_id)appendSecondary(name,'positions-import-note','Ativo já cadastrado');
       // r47: nome igual ou parecido com um ativo já cadastrado: pergunta se é o mesmo antes de criar outro.
       if(!row.asset_id&&row.status==='pronta'){
         const pair=likelyAssetDuplicates([{id:-1,name:row.name,ticker:row.ticker,active:true},...(data.assets||[]).filter(a=>a.active)],[]).find(p=>p.some(a=>a.id===-1));
         const known=pair&&pair.find(a=>a.id!==-1);
         if(known){row.suggested=known.id;if(row.useExisting===undefined)row.useExisting=true;
           const ask=document.createElement('select');ask.className='positions-import-same';ask.setAttribute('aria-label','É o mesmo ativo que '+known.name+'?');
           ask.add(new Option('Mesmo ativo que '+known.name,'same'));ask.add(new Option('Ativo diferente: criar novo','new'));
           ask.value=row.useExisting?'same':'new';ask.onchange=()=>{row.useExisting=ask.value==='same';};
           const wrapAsk=document.createElement('div');wrapAsk.append(ask);name.append(wrapAsk);}
       }
       const situation=document.createElement('td');
       situation.textContent={pronta:'Pronta',conferir:'Conferir',registrada:'Já registrada',ignorada:'Fora da importação',gravada:'Registrada',falhou:'Não registrada'}[row.status]||row.status;
       for(const note of [...row.notes,...(row.computed?[row.computed]:[]),...(row.error?[row.error]:[])])appendSecondary(situation,'positions-import-note',note);
       line.append(first,name,element('td',row.kind),element('td',row.by_value?'Por valor':fmt(row.quantity)),moneyCell(row.average_price),moneyCell(row.value),situation);
       body.append(line);
     }
     table.append(thead,body);wrap.append(table);count();
   }
   function count(){
     if(!preview)return;
     const chosen=preview.rows.filter(r=>r.selected&&r.status==='pronta').length,t=preview.totals;
     summary.textContent=`${preview.rows.length} linhas lidas: ${t.pronta} prontas, ${t.conferir} para conferir, ${t.registrada} já registradas, ${t.ignorada||0} fora da importação. ${chosen} marcadas.`;
     submit.disabled=!chosen;
   }
   async function read(){
     // r42: com o arquivo escolhido e sem conta, destaca o campo em vez de parecer travado; conta única já vem escolhida.
     if(content&&!account.value&&account.options.length===2)account.value=account.options[1].value;
     account.toggleAttribute('aria-invalid',Boolean(content&&!account.value));day.toggleAttribute('aria-invalid',Boolean(content&&!day.value));
     summary.classList.toggle('positions-import-warning',Boolean(content&&(!account.value||!day.value)));
     if(!content||!account.value||!day.value){
       summary.textContent=content?(!account.value?'Arquivo recebido. Escolha a Conta de investimento acima para ler a planilha.':'Arquivo recebido. Informe a data da posição para ler a planilha.'):'';
       if(content)(!account.value?account:day).focus();
       return;
     }
     const mine=++reading;summary.textContent='Lendo a planilha…';submit.disabled=true;
     try{
       const result=await api('/api/workspaces/'+owner+'/imports/positions-preview',{filename:content.name,content:content.content,account_id:Number(account.value),day:day.value});
       if(mine!==reading||choice.value!=='positions-import')return;
       if(result.detected_day&&!touched&&result.detected_day!==day.value){day.value=result.detected_day;touched=true;return read();}
       preview=result;draw();
     }catch(error){if(mine===reading){preview=null;wrap.replaceChildren();summary.textContent=error.message;}}
   }
   file.addEventListener('change',async()=>{
     preview=null;wrap.replaceChildren();content=null;
     if(!file.files[0])return;
     try{content=await encodeReceipt(file.files[0]);}catch{summary.textContent='Não foi possível ler o arquivo selecionado.';return;}
     await read();
   });
   account.addEventListener('change',read);day.addEventListener('change',read);
   return {async submit(){
     if(!preview)return;
     const path='/api/workspaces/'+owner+'/',rows=preview.rows.filter(r=>r.selected&&r.status==='pronta');
     const source='Posição importada de '+content.name.slice(0,60);
     submit.disabled=true;choice.disabled=true;let done=0;
     for(const row of rows){
       summary.textContent=`Registrando ${done+1} de ${rows.length}: ${row.name}`;
       const key=crypto.randomUUID();
       try{
         let asset=row.asset_id?String(row.asset_id):row.useExisting&&row.suggested?String(row.suggested):null;
         if(!asset){
           const body={name:row.name,asset_class:row.kind,request_key:key+'-ativo'};
           if(row.ticker)body.ticker=row.ticker;if(row.cnpj)body.cnpj=row.cnpj;
           asset=String((await api(path+'asset-add',body)).asset_id);row.asset_id=Number(asset);
         }
         const position={account:account.value,asset,day:day.value,quantity:row.quantity,request_key:key+'-posicao'};
         if(row.average_price)position.average_price=row.average_price;
         await api(path+'position-add',position);
         if(row.quote){
           try{await api(path+'quote-add',{asset,day:day.value,price:row.quote,source,request_key:key+'-valor'});}
           catch(error){if(!/Já existe cotação/.test(error.message))throw error;}
         }
         row.status='gravada';done++;
       }catch(error){row.status='falhou';row.error=error.message;}
     }
     choice.disabled=false;draw();
     const failed=rows.filter(r=>r.status==='falhou');
     const message=`${done} posições registradas, sem lançamento no Extrato.`+(failed.length?` Não registradas: ${failed.map(r=>r.name+' ('+r.error+')').join('; ')}.`:' Confira em Carteira.');
     summary.textContent=message;submit.disabled=true;
     try{await load(managementRequest);}catch{}
     const status=byId('invest-result');if(status)status.textContent=message;
   }};
 }
 function render(){
   const mode=choice.value,box=byId('invest-fields');box.replaceChildren();
   dialog.querySelector('.fund-registration-stages')?.remove();
   dialog.classList.toggle('investment-new-page',mode==='fund-new');
   // 1.0089 r10: aberto por uma ação (pop-up), o título mantém o nome da operação.
   byId('invest-title').textContent=mode==='fund-new'?'Novo investimento':choice.closest('label').hidden?(choice.selectedOptions[0]?.text||'Investimentos'):'Investimentos';
   byId('investment-cancel-application').hidden=mode!=='fund-new';
   const submit=form.querySelector('.primary');submit.hidden=false;submit.disabled=false;
   if(!submit.dataset.label)submit.dataset.label=submit.textContent;
   submit.textContent=submit.dataset.label;positionsImport=null;
   if(mode==='fund-new'){renderFundRegistration(box);return;}
   if(mode==='investment-exit'){renderDisposal(box);return;}
   if(mode==='payout-new'){renderDisposal(box,true);return;}
   const cashAccounts=new Set(mode==='cash'?data.portfolios.flatMap(p=>[p.account,p.bank]):[]);
   const eligible=a=>(['investment','brokerage'].includes(a.account_type)||
     a.account_type==='checking'&&(directAccountModes.has(mode)||cashAccounts.has(a.id)))&&
     (mode==='account-archive'||mode==='cash'||a.active);
   const classes=['Fundo','Fundo de renda fixa','Fundo multimercado','Fundo de ações','Fundo cambial','FMP-FGTS','Ação','BDR','FII','FIAGRO','FI-Infra','FIP',
       'ETF','ETF de renda fixa','Tesouro Direto','CDB','RDB','LCA','LCI','LC','LIG','CRA','CRI','LF','Debênture',
       'Derivativo','Opção','Direito de subscrição','Contrato a termo','Mercado futuro','Criptomoeda','Moeda','Imóvel','Outros ativos','PGBL','VGBL','COE','Ação no exterior'];
   for(const field of actions[mode][1]){
     const label=document.createElement('label');label.textContent=labels[field];
     const options={account:accounts.filter(eligible).map(a=>[a.id,a.name]),bank:accounts.filter(a=>a.active&&a.account_type==='checking').map(a=>[a.id,a.name]),asset:data.assets.filter(a=>a.active).map(a=>[a.id,a.name]),asset_class:classes.map(v=>[v,v])}[field];
     const input=document.createElement(options?'select':'input');input.name=field; input.required=!['bank','average_price'].includes(field);
     if(options){input.add(new Option(field==='bank'?'Sem vínculo':'Selecione',''));for(const [id,name] of options)input.add(new Option(name,id));}
     else if(field==='day'||field==='month'){input.type=field==='day'?'date':'month';input.value=field==='day'?currentFinanceDay():currentFinanceDay().slice(0,7);}
     else if(['price','quantity','average_price'].includes(field)){
       input.inputMode='decimal';
       input.setAttribute('data-investment-decimal','');
     }
     label.append(input);box.append(label);
   }
   if(mode==='quote-add')addFundLookup(box);
   if(mode==='event-add'){addCorporateEventFields(box,eligible);addEventAttachment(box);}
   positionExtra=mode==='position-add'?enhancePositionAdd(box,classes):null;
   if(mode==='positions-import')positionsImport=renderPositionsImport(box);
   if(mode==='asset-add'||mode==='asset-edit'){
     const identifiers=document.createElement('fieldset'),title=document.createElement('legend');
     const fields=document.createElement('div');fields.className='portfolio-valuation-filters';
     title.textContent='Identificadores opcionais';identifiers.append(title,fields);
     for(const [name,text,maxLength] of identifierFields){
       const label=document.createElement('label'), input=document.createElement('input');
       label.textContent=text;input.name=name;input.maxLength=maxLength;
       label.append(input);fields.append(label);
     }
     box.append(identifiers);
     addAssetNickname(box);
   }
   if(mode==='asset-add')addInitialPosition(box,accounts.filter(eligible));
   submit.textContent=mode==='positions-import'?'Registrar posições marcadas':mode==='cash'?'Consultar':mode.startsWith('account-')?'Abrir cadastro':mode==='asset-archive'?'Inativar ativo':'Salvar';
   if(mode==='positions-import')submit.disabled=true;
   function prefill(){
     if(mode==='asset-edit'){
       const asset=data.assets.find(a=>String(a.id)===form.elements.asset.value);
       form.elements.asset_class.value=asset?.kind||'';form.elements.asset_class.required=false;
       for(const field of ['name',...identifierFields.map(([name])=>name)]){
         form.elements[field].value=asset?.[field]||'';
       }
       form.elements.nickname?.terakronNickname?.(asset);
     }
     if(mode==='portfolio-link'){
       const id=form.elements.account.value,bank=form.elements.bank;
       const p=data.portfolios.find(p=>String(p.account)===id);
       form.elements.name.value=p?.name||'';
       for(const option of bank.options)option.disabled=Boolean(id&&option.value===id);
       bank.value=p?.bank&&String(p.bank)!==id?p.bank:'';
     }
   }
   box.querySelector('select')?.addEventListener('change',prefill);prefill();
 }
 // 1.0089 r7: clipe para anexar o comprovante do evento corporativo.
 function addEventAttachment(box){
   const label=document.createElement('label'),input=document.createElement('input');
   label.className='investment-event-attachment';label.textContent='📎 Comprovante (PDF ou JPG, opcional)';
   input.type='file';input.name='event_file';input.accept='application/pdf,image/jpeg,.pdf,.jpg,.jpeg';
   label.append(input);(form.elements.description?.closest('label')||box.lastElementChild)?.after(label);
   // 1.0089 r14 (P_LOTE18_19): tipo e tamanho conferidos ao escolher.
   const note=document.createElement('small');note.className='investment-unit-note';note.setAttribute('aria-live','polite');label.append(note);
   input.addEventListener('change',()=>{const file=input.files[0];note.textContent='';note.classList.remove('negative');if(!file)return;
     const okType=/\.(pdf|jpe?g)$/i.test(file.name)||['application/pdf','image/jpeg'].includes(file.type);
     const problem=!okType?'Use um arquivo PDF ou JPG.':file.size>2*1024*1024?'O comprovante deve ter até 2 MB.':'';
     if(problem){input.value='';note.textContent=problem;note.classList.add('negative');}else note.textContent='Será anexado: '+file.name;});
 }
 // 1.0089 r5: apelido do ativo — nome prático de duas ou três palavras, sugerido a partir do nome e editável.
 const nicknameNoise=new Set('FUNDO FUNDOS DE DO DA DOS DAS E EM INVESTIMENTO INVESTIMENTOS COTAS COTA FI FIC FICFI FIF FIM FIA FIRF FII CLASSE SUBCLASSE UNICA ÚNICA RESPONSABILIDADE LIMITADA LTDA S.A. SA S/A LP CP IE RL MULTIMERCADO RENDA FIXA VARIAVEL VARIÁVEL CREDITO CRÉDITO PRIVADO LONGO PRAZO REFERENCIADO DI ACOES AÇÕES IMOBILIARIO IMOBILIÁRIO NO NA EXTERIOR INVESTIDOR QUALIFICADO PROFISSIONAL MASTER PREVIDENCIARIO PREVIDENCIÁRIO ABERTO FECHADO - – /'.split(' '));
 function suggestAssetNickname(name){
   name=String(name||'').trim();if(name.length<=24)return '';
   const kept=name.split(/\s+/).filter(w=>w&&!nicknameNoise.has(w.toUpperCase().replace(/[.,]+$/,''))&&!/^[\d.,\/-]+$/.test(w));
   const picked=kept.slice(0,3).map(w=>w===w.toUpperCase()&&w.length>3?w[0]+w.slice(1).toLowerCase():w).join(' ').slice(0,40);
   return picked&&picked.toLowerCase()!==name.toLowerCase()?picked:'';
 }
 function addAssetNickname(box){
   const nameLabel=form.elements.name?.closest('label');if(!nameLabel)return;
   const label=document.createElement('label'),input=document.createElement('input'),hint=document.createElement('small');
   label.textContent='Apelido (opcional)';input.name='nickname';input.maxLength=40;input.autocomplete='off';
   input.placeholder='Duas ou três palavras';hint.className='investment-event-hint investment-nickname-hint';
   label.append(input,hint);nameLabel.after(label);
   let typed=false;
   const offer=()=>{if(typed)return;const s=suggestAssetNickname(form.elements.name.value);input.value=s;hint.textContent=s?'Sugestão a partir do nome; pode editar ou apagar.':'';};
   // 1.0089 r12 (P_LOTE16_12): depois de editar, Usar sugestão devolve o apelido sugerido.
   const use=document.createElement('button');use.type='button';use.className='investment-review-link investment-nickname-use';use.textContent='Usar sugestão';use.hidden=true;label.append(use);
   // 1.0089 r13 (P_LOTE17_10): contador de caracteres do apelido.
   const counter=document.createElement('small');counter.className='investment-unit-note investment-nickname-counter';label.append(counter);
   const count=()=>{counter.textContent=input.value.length?input.value.length+'/40':'';};
   // 1.0089 r14 (P_LOTE18_11/12/29): apelido igual ao nome, espaços extras e apelido já usado por outro ativo.
   const nickNote=document.createElement('small');nickNote.className='investment-unit-note';nickNote.setAttribute('aria-live','polite');label.append(nickNote);
   const checkNick=()=>{
     const value=input.value.trim().toLowerCase(),full=String(form.elements.name.value||'').trim().toLowerCase();
     const assets=(typeof data!=='undefined'&&data&&Array.isArray(data.assets))?data.assets:[];
     const other=value?assets.find(a=>a.nickname&&a.nickname.trim().toLowerCase()===value&&String(a.name||'').trim().toLowerCase()!==full):null;
     nickNote.textContent=!value?'':value===full?'O apelido é igual ao nome completo; ele não encurta a exibição.':other?'Apelido já usado por '+other.name+'.':'';
   };
   input.addEventListener('input',()=>setTimeout(checkNick,0));form.elements.name.addEventListener('input',()=>setTimeout(checkNick,0));
   input.addEventListener('blur',()=>{const clean=input.value.replace(/\s+/g,' ').trim();if(clean!==input.value){input.value=clean;count();checkNick();}});
   input.addEventListener('input',count);form.elements.name.addEventListener('input',()=>setTimeout(count,0));
   use.onclick=()=>{const s=suggestAssetNickname(form.elements.name.value);if(s){input.value=s;typed=false;use.hidden=true;input.focus();}};
   input.addEventListener('input',()=>{typed=true;hint.textContent='';const s=suggestAssetNickname(form.elements.name.value);use.hidden=!s||s===input.value;});
   form.elements.name.addEventListener('input',offer);
   input.terakronNickname=asset=>{typed=Boolean(asset?.nickname);input.value=asset?.nickname||asset?.nickname_suggestion||'';
     hint.textContent=!asset?.nickname&&asset?.nickname_suggestion?'Sugestão a partir do nome; salve para usar ou apague.':'';};
 }
 // 1.0088 r41: Novo ativo já registra a posição inicial (quantidade 0 por padrão) na conta escolhida.
 function addInitialPosition(box,options){
   const set=document.createElement('fieldset'),legend=document.createElement('legend');
   set.className='investment-initial-position';legend.textContent='Posição inicial';set.append(legend);
   const grid=document.createElement('div');grid.className='portfolio-valuation-filters';set.append(grid);
   const make=(name,text,node)=>{const label=document.createElement('label');label.textContent=text;node.name=name;label.append(node);grid.append(label);return node;};
   const account=make('pos_account',labels.account,document.createElement('select'));
   account.add(new Option(options.length?'Selecione':'Nenhuma conta de investimento',''));
   for(const a of options)account.add(new Option(a.name,a.id));
   if(options.length===1)account.value=String(options[0].id);
   account.required=options.length>0;
   const day=make('pos_day',labels.day,document.createElement('input'));day.type='date';day.value=currentFinanceDay();day.required=true;
   const quantity=make('pos_quantity',labels.quantity,document.createElement('input'));quantity.value='0';quantity.required=true;
   const average=make('pos_average_price',labels.average_price+' (opcional)',document.createElement('input'));
   for(const node of [quantity,average]){node.inputMode='decimal';node.setAttribute('data-investment-decimal','');node.autocomplete='off';}
   const hint=document.createElement('p');hint.className='investment-event-hint';
   hint.textContent=options.length?'O ativo entra na conta com esta posição, mesmo que seja zero. Compras e vendas depois disso entram pelas notas ou por Novo investimento.':'Cadastre uma conta de investimento em Cadastros → Contas para registrar a posição inicial.';
   set.append(hint);box.append(set);
 }
 const corporateEventTypes=[
   ['note','Somente anotação','Guarda uma anotação. Não muda quantidade nem custo.'],
   ['split','Desdobramento','Multiplica a quantidade em todas as contas e mantém o custo total. Ex.: 1 para 2 — cada ação vira duas.'],
   ['reverse-split','Grupamento','Reduz a quantidade em todas as contas e mantém o custo total. Ex.: 10 para 1 — cada dez ações viram uma. Frações saem da posição com o custo proporcional; lance no Extrato o crédito do leilão.'],
   ['bonus','Bonificação','Acrescenta ações em todas as contas. Ex.: 10 para 1 — uma ação nova para cada dez. O custo atribuído pela empresa soma ao custo. Frações não entram na posição.'],
   ['subscription','Subscrição exercida','Consome os direitos exercidos e acrescenta o ativo recebido com o preço de emissão. Proporção em branco = 1 para 1. Depois de salvar, use o atalho para lançar o pagamento no Extrato.'],
   ['merger','Incorporação ou conversão','Troca toda a posição do ativo de origem pelo ativo recebido, em todas as contas, levando o custo. Ex.: 2 para 1 — duas antigas viram uma nova.'],
   ['transfer','Transferência de custódia','Move o ativo para outra conta com o custo proporcional. Quantidade em branco = toda a posição.'],
   ['conversion','Conversão','Converte, nesta conta, a quantidade informada do ativo de origem na quantidade recebida do novo ativo, levando o custo proporcional. Ex.: FII convertido em outro FII.']
 ];
 function addCorporateEventFields(box,eligible){
   const fields=form.elements,make=(tag,text)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;return node;};
   const typeLabel=make('label','Tipo de evento'),type=make('select');type.name='event_type';
   for(const [value,name] of corporateEventTypes)type.add(new Option(name,value));
   typeLabel.append(type);box.prepend(typeLabel);
   const hint=make('p');hint.className='investment-event-hint';hint.setAttribute('aria-live','polite');typeLabel.after(hint);
   const extra=make('div');extra.className='fund-registration-fields investment-event-fields';
   const input=(name,title,options)=>{
     const label=make('label',title),node=make(options?'select':'input');node.name=name;
     if(options){node.add(new Option('Selecione',''));for(const [id,text] of options)node.add(new Option(text,id));}
     else{node.inputMode='decimal';node.setAttribute('data-investment-decimal','');node.autocomplete='off';}
     label.append(node);extra.append(label);return node;
   };
   const ratioFrom=input('ratio_from','Proporção: de'),ratioTo=input('ratio_to','para');
   const targetAsset=input('target_asset','Ativo recebido',data.assets.filter(a=>a.active).map(a=>[a.id,a.name]));
   const targetAccount=input('target_account','Conta de destino',accounts.filter(eligible).map(a=>[a.id,a.name]));
   const quantity=input('quantity','Quantidade'),unitCost=input('unit_cost','Custo por unidade recebida (R$)');
   // 1.0089 r7: na Conversão, o novo código pode ser cadastrado na hora.
   const targetNew=input('target_new','Ou novo código (cadastra na hora)');targetNew.inputMode='text';targetNew.removeAttribute('data-investment-decimal');targetNew.maxLength=12;targetNew.placeholder='Ex.: XPTO11';targetNew.style.textTransform='uppercase';
   targetAsset.closest('label').after(targetNew.closest('label'));
   fields.description.closest('label').before(extra);
   const groups={split:[ratioFrom,ratioTo],'reverse-split':[ratioFrom,ratioTo],bonus:[ratioFrom,ratioTo,unitCost],
     subscription:[targetAsset,quantity,ratioFrom,ratioTo,unitCost],merger:[targetAsset,ratioFrom,ratioTo],
     transfer:[targetAccount,quantity],conversion:[targetAsset,targetNew,quantity,ratioTo]};
   const allAccounts=new Set(['split','reverse-split','bonus','merger']);
   const accountLabel=fields.account.closest('label'),descriptionLabel=fields.description.closest('label');
   targetNew.addEventListener('input',()=>{if(targetNew.value.trim())targetAsset.value='';targetAsset.required=type.value!=='conversion'||!targetNew.value.trim();});
   targetAsset.addEventListener('change',()=>{if(targetAsset.value)targetNew.value='';});
   function sync(){
     const kind=type.value,shown=new Set(groups[kind]||[]);
     hint.textContent=corporateEventTypes.find(([value])=>value===kind)[2];
     for(const node of [ratioFrom,ratioTo,targetAsset,targetNew,targetAccount,quantity,unitCost]){
       const visible=shown.has(node);node.closest('label').hidden=!visible;node.disabled=!visible;
       node.required=visible&&((node===targetAsset&&!(kind==='conversion'&&targetNew.value.trim()))||node===targetAccount||(kind!=='subscription'&&(node===ratioFrom||node===ratioTo))||
         (kind==='subscription'&&(node===quantity||node===unitCost))||(kind==='conversion'&&(node===quantity||node===ratioTo)));
     }
     const every=allAccounts.has(kind);
     accountLabel.hidden=every;fields.account.required=!every;if(every)fields.account.value='';
     accountLabel.firstChild.textContent=kind==='transfer'?'Conta de origem':labels.account;
     fields.asset.closest('label').firstChild.textContent=kind==='subscription'?'Direito de subscrição exercido':
       kind==='merger'||kind==='conversion'?'Ativo de origem':labels.asset;
     ratioTo.closest('label').firstChild.textContent=kind==='conversion'?'Quantidade recebida':'para';
     // 1.0089 r7: na Conversão, a ordem fica Ativo recebido | Novo código, Quantidade convertida | Quantidade recebida.
     if(kind==='conversion')targetNew.closest('label').after(quantity.closest('label'));else targetAccount.closest('label').after(quantity.closest('label'));
     if(kind==='conversion')quantity.closest('label').after(ratioTo.closest('label'));else ratioFrom.closest('label').after(ratioTo.closest('label'));
     quantity.closest('label').firstChild.textContent=kind==='subscription'?'Quantidade de direitos exercidos':kind==='conversion'?'Quantidade convertida':'Quantidade (opcional)';
     unitCost.closest('label').firstChild.textContent=kind==='subscription'?'Preço de emissão por ação recebida (R$)':'Custo atribuído por ação recebida (R$, opcional)';
     descriptionLabel.firstChild.textContent=kind==='note'?labels.description:'Observação (opcional)';
     fields.description.required=kind==='note';
   }
   type.onchange=sync;sync();
   // 1.0089 r11 (P_LOTE15_14): prévia da Conversão antes de salvar (sai do ativo de origem, entra no recebido).
   const conversionPreview=make('p');conversionPreview.className='investment-conversion-preview';conversionPreview.setAttribute('aria-live','polite');
   ratioTo.closest('label').after(conversionPreview);
   const readNumber=value=>{const c=String(value||'').trim();if(!c)return NaN;return Number(c.replace(/\.(?=\d{3}(\D|$))/g,'').replace(',','.'));};
   const shownNumber=n=>n.toLocaleString('pt-BR',{maximumFractionDigits:8});
   let conversionRun=0;
   function previewConversion(){
     conversionPreview.hidden=type.value!=='conversion';if(conversionPreview.hidden)return;
     const from=readNumber(quantity.value),to=readNumber(ratioTo.value);
     // 1.0089 r12 (P_LOTE16_01): o seletor do ativo é lido direto (form.elements.asset pode ser uma lista).
     const originSelect=form.querySelector('select[name=asset]'),originOption=originSelect?.selectedOptions[0];
     const origin=originOption?.value?originOption.text:'ativo de origem';
     const target=targetNew.value.trim()?targetNew.value.trim().toUpperCase()+' (novo)':targetAsset.selectedOptions[0]?.value?targetAsset.selectedOptions[0].text:'ativo recebido';
     const previewAccount=form.querySelector('select[name=account]')?.selectedOptions[0];
     conversionPreview.textContent=from>0&&to>0?'Prévia'+(previewAccount?.value?' em '+previewAccount.text:'')+': sai '+shownNumber(from)+' de '+origin+' e entra '+shownNumber(to)+' de '+target+
       ' (1 para '+shownNumber(to/from)+'). O custo é levado na mesma proporção.':'Informe a quantidade convertida e a recebida para ver a prévia.';
     // P_LOTE16_15: avisa quando a quantidade convertida passa da posição disponível na conta e na data.
     const accountSelect=form.querySelector('select[name=account]'),daySelect=form.querySelector('input[name=day]'),run=++conversionRun;
     if(from>0&&accountSelect?.value&&originSelect?.value&&daySelect?.value)api('/api/workspaces/'+workspace+'/investment-disposal-available',{account:accountSelect.value,asset:originSelect.value,day:daySelect.value}).then(r=>{
       if(run!==conversionRun||conversionPreview.hidden)return;
       if(Number(r.available)<from)conversionPreview.textContent+=' Atenção: a posição disponível na data é '+shownNumber(Number(r.available))+'; só essa parte será convertida.';
     }).catch(()=>{});
   }
   for(const node of [quantity,ratioTo,targetNew,targetAsset,type,...form.querySelectorAll('select[name=asset],select[name=account],input[name=day]')])for(const kind of ['change'])node.addEventListener(kind,()=>setTimeout(previewConversion,0));
   for(const node of [quantity,ratioTo,targetNew])node.addEventListener('input',()=>setTimeout(previewConversion,250));
   // P_LOTE16_06: o evento lembra a última conta usada (neste navegador e espaço).
   // 1.0089 r14 (P_LOTE18_07-10/22/23/25/26): avisos e dicas do evento, na hora (não bloqueiam).
   {const eventNote=make('p');eventNote.className='investment-event-hint investment-event-check';eventNote.setAttribute('aria-live','polite');hint.after(eventNote);
    const num=value=>{const c=String(value||'').trim();if(!c)return NaN;return Number(c.replace(/\.(?=\d{3}(\D|$))/g,'').replace(',','.'));};
    const todayIso=()=>{const d=new Date();return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');};
    const check=()=>{
      const kind=type.value,from=num(ratioFrom.value),to=num(ratioTo.value),warn=[],tips=[];
      const origin=form.querySelector('select[name=asset]'),acc=form.querySelector('select[name=account]'),when=form.querySelector('input[name=day]');
      if(['split','reverse-split','bonus','merger'].includes(kind)&&from>0&&to>0&&from===to)warn.push('Proporção 1 para 1 não muda a quantidade.');
      if(kind==='split'&&from>0&&to>0&&to<from)warn.push('No desdobramento a quantidade aumenta: confira a ordem de "de" e "para".');
      if(kind==='reverse-split'&&from>0&&to>0&&to>from)warn.push('No grupamento a quantidade diminui: confira a ordem de "de" e "para".');
      if(when?.value&&when.value>todayIso())warn.push('A data do evento está no futuro.');
      if(kind==='conversion'&&ratioTo.value.trim()&&!(to>0))warn.push('A quantidade recebida está zerada.');
      if(['conversion','merger','subscription'].includes(kind)&&targetAsset.value&&origin?.value===targetAsset.value)warn.push('O ativo recebido é o próprio ativo de origem.');
      if(kind==='transfer'&&targetAccount.value&&acc?.value===targetAccount.value)warn.push('A conta de destino é a mesma de origem.');
      if(kind==='bonus'&&!unitCost.value.trim())tips.push('Sem custo atribuído, o custo total não muda e o preço médio cai.');
      if(kind==='subscription'){const q=num(quantity.value),price=num(unitCost.value),ratio=from>0&&to>0?to/from:1;
        if(q>0&&price>0)tips.push('Total a pagar: '+(q*ratio*price).toLocaleString('pt-BR',{style:'currency',currency:'BRL'})+' ('+(q*ratio).toLocaleString('pt-BR',{maximumFractionDigits:8})+' ações recebidas).');}
      eventNote.textContent=[...warn,...tips].join(' ');eventNote.classList.toggle('negative',warn.length>0);
    };
    // 1.0089 r16 (P_LOTE19_47/48): prévia do efeito na quantidade e no custo da posição da conta (sem gravar).
    const effect=make('p');effect.className='investment-event-hint investment-event-effect';effect.setAttribute('aria-live','polite');eventNote.after(effect);
    let effectRun=0;
    const preview=async()=>{const run=++effectRun;effect.textContent='';
      const kind=type.value,acc=form.querySelector('select[name=account]'),origin=form.querySelector('select[name=asset]'),when=form.querySelector('input[name=day]');
      if(!['split','reverse-split','bonus','transfer'].includes(kind)||!origin?.value||!when?.value||(kind==='transfer'&&!acc?.value))return;
      try{const ids=acc?.value?[acc.value]:[...(acc?.options||[])].map(o=>o.value).filter(Boolean).slice(0,20);const r={held:0,cost_cents:0};
        for(const id of ids){const one=await api('/api/workspaces/'+workspace+'/investment-disposal-available',{account:id,asset:origin.value,day:when.value});
          r.held+=Number(one.held)||0;if(Number(one.held)>0)r.cost_cents=one.cost_cents===undefined||r.cost_cents===undefined?undefined:r.cost_cents+Number(one.cost_cents);}
        const scope=acc?.value?'nesta conta':'em todas as contas';
        if(run!==effectRun)return;const held=Number(r.held),cost=r.cost_cents!==undefined?Number(r.cost_cents)/100:null;if(!(held>0))return;
        const q=v=>v.toLocaleString('pt-BR',{maximumFractionDigits:8}),brl=v=>v.toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
        const from=num(ratioFrom.value),to=num(ratioTo.value);
        if(kind==='transfer'){const moved=num(quantity.value)>0?Math.min(num(quantity.value),held):held;
          effect.textContent='Prévia nesta conta: sai '+q(moved)+' de '+q(held)+(cost!==null?' com custo de '+brl(cost*moved/held):'')+'.';return;}
        if(!(from>0&&to>0))return;
        if(kind==='bonus'){const extra=Math.floor(held*to/from),price=num(unitCost.value)>0?num(unitCost.value):0;
          effect.textContent='Prévia '+scope+': '+q(held)+' → '+q(held+extra)+(cost!==null?'; custo '+brl(cost)+' → '+brl(cost+extra*price)+(held+extra>0?' (preço médio '+brl((cost+extra*price)/(held+extra))+')':''):'')+'.';return;}
        const after=kind==='split'||kind==='reverse-split'?held*to/from:held,whole=Math.floor(after+1e-9);
        effect.textContent='Prévia '+scope+': '+q(held)+' → '+q(whole)+(after-whole>1e-9?' (fração de '+q(after-whole)+' sai da posição)':'')+(cost!==null?'; custo total '+brl(cost)+(whole>0?' (preço médio '+brl(cost/whole)+')':''):'')+'.';
      }catch(error){}};
    for(const node of [type,ratioFrom,ratioTo,quantity,unitCost,...form.querySelectorAll('select[name=asset],select[name=account],input[name=day]')])
      node.addEventListener('change',()=>setTimeout(preview,50));
    for(const node of [type,ratioFrom,ratioTo,targetAsset,targetAccount,quantity,unitCost,...form.querySelectorAll('select[name=asset],select[name=account],input[name=day]')])
      for(const kind of ['input','change'])node.addEventListener(kind,()=>setTimeout(check,0));
    check();}
   // 1.0089 r13 (P_LOTE17_07): observação sugerida pelo tipo e pela proporção, enquanto não for editada.
   {const note=form.querySelector('[name=description]');let auto=true;
    note?.addEventListener('input',event=>{if(event.isTrusted)auto=!note.value.trim();});
    const suggest=()=>{
      if(!note||!auto||type.value==='note')return;
      const name=type.selectedOptions[0]?.text||'',from=ratioFrom.value.trim(),to=ratioTo.value.trim();
      note.value=type.value==='conversion'?(quantity.value.trim()&&to?name+' de '+quantity.value.trim()+' em '+to:name):from&&to&&!ratioFrom.disabled?name+' '+from+':'+to:name;
    };
    for(const node of [type,ratioFrom,ratioTo,quantity])node.addEventListener('change',()=>setTimeout(suggest,0));
    type.addEventListener('change',()=>{if(type.value==='note'&&auto&&note)note.value='';});}
   // P_LOTE17_08: Tudo na quantidade convertida (posição disponível na conta e na data).
   {const all=document.createElement('button');all.type='button';all.className='investment-quantity-all';all.textContent='Tudo';
    all.title='Preencher com toda a posição disponível na data';all.setAttribute('aria-label','Converter toda a posição disponível');
    quantity.closest('label').append(all);
    // 1.0089 r14 (P_LOTE18_27): Tudo também na transferência de custódia.
    const syncAll=()=>{all.hidden=!['conversion','transfer'].includes(type.value);};type.addEventListener('change',syncAll);syncAll();
    all.onclick=async()=>{
      const acc=form.querySelector('select[name=account]'),origin=form.querySelector('select[name=asset]'),when=form.querySelector('input[name=day]');
      if(!acc?.value||!origin?.value||!when?.value){conversionPreview.textContent='Escolha a conta, o ativo de origem e a data para usar Tudo.';return;}
      try{const r=await api('/api/workspaces/'+workspace+'/investment-disposal-available',{account:acc.value,asset:origin.value,day:when.value});
        quantity.value=String(r.available||'0').replace('.',',');quantity.dispatchEvent(new Event('change',{bubbles:true}));}catch(error){conversionPreview.textContent=error.message;}
    };}
   // P_LOTE17_09/20: novo código validado ao digitar; código de ativo já cadastrado seleciona esse ativo.
   {const codeNote=document.createElement('small');codeNote.className='investment-unit-note';codeNote.setAttribute('aria-live','polite');targetNew.closest('label').append(codeNote);
    targetNew.addEventListener('input',()=>{
      const code=targetNew.value.trim().toUpperCase();codeNote.textContent='';codeNote.classList.remove('negative');if(!code)return;
      const existing=data.assets.find(a=>a.active&&[a.name,a.ticker].filter(Boolean).some(v=>String(v).trim().toUpperCase()===code||String(v).trim().toUpperCase().split(/\s+/)[0]===code));
      if(existing&&code.length>=4){targetAsset.value=String(existing.id);targetNew.value='';targetAsset.dispatchEvent(new Event('change',{bubbles:true}));codeNote.textContent='Já cadastrado: selecionei '+existing.name+'.';return;}
      if(!/^[A-Z0-9]{4,12}$/.test(code)){codeNote.textContent='Use de 4 a 12 letras ou números, sem espaços.';codeNote.classList.add('negative');}
    });}
   {const accountSelect=form.querySelector('select[name=account]'),key='terakron.event-account.'+workspace;
    if(accountSelect){accountSelect.addEventListener('change',event=>{if(event.isTrusted&&accountSelect.value){try{localStorage.setItem(key,accountSelect.value);}catch{}}});
     let saved='';try{saved=localStorage.getItem(key)||'';}catch{}
     if(!accountSelect.value&&saved&&[...accountSelect.options].some(o=>o.value===saved))accountSelect.value=saved;}}
   previewConversion();
 }
 function offerSubscriptionPayment(v,status){
   const number=value=>Number(String(value||'').trim().replace(/\.(?=\d{3}(\D|$))/g,'').replace(',','.'));
   const ratio=v.ratio_from&&v.ratio_to?number(v.ratio_to)/number(v.ratio_from):1;
   const total=Math.round(number(v.quantity)*ratio*number(v.unit_cost)*100)/100;
   const name=data.assets.find(a=>String(a.id)===String(v.target_asset))?.name||'ativo recebido';
   status.replaceChildren('Subscrição registrada. ');
   if(!(total>0))return;
   const open=document.createElement('button');open.type='button';open.className='investment-review-link';
   open.textContent='Lançar o pagamento de '+money.format(total)+' no Extrato';
   open.onclick=()=>{
     dialog.close();openEntry();
     const fields=byId('entry-form').elements,set=(name,value)=>{const field=fields.namedItem(name);if(!field)return;
       field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}));field.dispatchEvent(new Event('change',{bubbles:true}));};
     set('kind','expense');
     if(v.account&&Array.from(fields.account_id?.options||[]).some(o=>o.value===String(v.account)))set('account_id',String(v.account));
     set('description','Subscrição · '+name);set('day',v.day);set('amount',money.format(total));
   };
   status.append(open);
 }
 async function removeCorporateEvent(row,button){
   if(!confirm('Excluir o evento de '+row.day.split('-').reverse().join('/')+'? A quantidade e o custo voltam a ser calculados sem ele.'))return;
   const owner=workspace,request=managementRequest;button.disabled=true;
   try{
     await api('/api/workspaces/'+owner+'/corporate-event-remove',{event:String(row.id),request_key:crypto.randomUUID()});
     if(current(request)&&owner===workspace){homeDirty=true;await load(request,()=>false);}
   }catch(error){if(current(request))byId('invest-result').textContent=error.message;button.disabled=false;}
 }
 // 1.0089 r11 (P_LOTE15_12): anexar ou trocar o comprovante (PDF ou JPG) de um evento já registrado.
 function eventAttachButton(kind,id,has){
   const wrap=document.createElement('span'),pick=document.createElement('input'),button=document.createElement('button');
   pick.type='file';pick.accept='application/pdf,image/jpeg,.pdf,.jpg,.jpeg';pick.hidden=true;
   button.type='button';button.className='investment-review-link investment-event-attach';button.textContent=has?'Trocar 📎':'Anexar 📎';
   button.title=has?'Trocar o comprovante deste evento':'Anexar comprovante (PDF ou JPG) a este evento';button.setAttribute('aria-label',button.title);
   // 1.0089 r12 (P_LOTE16_14): trocar um comprovante já anexado pede confirmação.
   button.onclick=()=>{if(has&&!confirm('Substituir o comprovante já anexado a este evento?'))return;pick.click();};
   pick.onchange=async()=>{
     const file=pick.files[0];if(!file)return;
     if(file.size>2*1024*1024){byId('invest-result').textContent='O comprovante deve ter até 2 MB.';pick.value='';return;}
     const owner=workspace,request=managementRequest;button.disabled=true;
     try{
       await api('/api/workspaces/'+owner+'/event-attachment',{event_kind:kind,event_id:String(id),attachment:await encodeReceipt(file),request_key:crypto.randomUUID()});
       if(current(request)&&owner===workspace){byId('invest-result').textContent='Comprovante '+file.name+' anexado.';await load(request,()=>false);}
     }catch(error){if(current(request))byId('invest-result').textContent=error.message;button.disabled=false;}
     pick.value='';
   };
   wrap.append(button,pick);return wrap;
 }
 function history(box,records,accountList){box.replaceChildren();
   const assetNames=new Map(records.assets.map(item=>[item.id,item.name]));
   const accountsById=new Map(accountList.map(item=>[item.id,item]));
   const asset=id=>assetNames.get(id)||records.historical_asset_names?.[id]||id;
   const account=id=>{
     const found=accountsById.get(id);
     return found?accountBankIdentity(found,found.name):id;
   };
   const day=s=>s.split('-').reverse().join('/'),num=s=>String(s).replace('.',',');
   // 1.0089 r7: clipe que abre o comprovante anexado ao evento.
   const clip=file=>{if(!file)return '';const link=document.createElement('a');link.textContent='📎';link.className='investment-event-clip';link.href='/api/workspaces/'+workspace+'/attachments/'+file[0];link.target='_blank';link.rel='noopener noreferrer';link.title='Abrir comprovante '+file[1];link.setAttribute('aria-label','Abrir comprovante '+file[1]);return link;};
   for(const [title,rows] of [
     ['Carteiras',records.portfolios.map(r=>[r.name,account(r.account),r.bank?account(r.bank):'Sem conta corrente'])],
     // 1.0089 r11 (P_LOTE15_10): ativo com apelido mostra o apelido e o nome completo.
     ['Ativos',records.assets.map(r=>[r.nickname?r.nickname+' — '+r.name:r.name,r.kind,r.active?'Ativo':'Inativo'])],
     ['Posições por data',records.positions.map(r=>[day(r.day),account(r.account),asset(r.asset),num(r.quantity)])],
     ['Cotações manuais',records.quotes.map(r=>[day(r.day),asset(r.asset),'R$ '+num(r.price),r.source])],
     ['Eventos',records.events.map(r=>[day(r.day),account(r.account),asset(r.asset),r.description,...(r.attachment?[clip(r.attachment)]:[]),...(r.id!=null?[eventAttachButton('note',r.id,!!r.attachment)]:[])])]]){
     if(!rows.length&&title!=='Posições por data')continue;
     const section=document.createElement('details'),header=document.createElement('summary');
     header.textContent=title;
     if(title==='Posições por data'){
       section.className='investment-advanced-positions';
       const add=document.createElement('button');add.type='button';add.textContent='Adicionar posição por data';
       add.onclick=()=>{choice.value='position-add';choice.onchange();form.elements.day?.focus();};
       section.append(header,add);
     }else section.append(header);
     for(const row of rows){
       const p=document.createElement('p');
       row.forEach((value,index)=>{if(index)p.append(' · ');p.append(value);});
       section.append(p);
     }
     box.append(section);
   }
   // 1.0089 r11 (P_LOTE15_11): sugerir apelidos em lote para nomes longos sem apelido; a pessoa revisa antes de salvar.
   // 1.0089 r14 (P_LOTE18_13): sugestões em ordem alfabética.
   const suggestible=records.assets.filter(r=>r.active&&!r.nickname&&r.nickname_suggestion).sort((a,b)=>String(a.name).localeCompare(String(b.name),'pt-BR'));
   if(suggestible.length){
     const section=document.createElement('details'),header=document.createElement('summary');
     header.textContent='Sugestões de apelido · '+suggestible.length;section.className='investment-nickname-batch';section.append(header);
     const note=document.createElement('p');note.className='investment-event-hint';note.textContent='Revise cada apelido (até 40 caracteres). Desmarque os que não quiser. O nome completo continua gravado.';section.append(note);
     const lines=[];
     // 1.0089 r12 (P_LOTE16_13): marcar ou desmarcar todos.
     const toggle=document.createElement('button');toggle.type='button';toggle.className='investment-review-link';toggle.textContent='Desmarcar todos';
     toggle.onclick=()=>{const on=toggle.textContent==='Marcar todos';for(const [,check] of lines)check.checked=on;toggle.textContent=on?'Desmarcar todos':'Marcar todos';};
     section.append(toggle);
     for(const r of suggestible){
       const p=document.createElement('p'),check=document.createElement('input'),text=document.createElement('input');
       check.type='checkbox';check.checked=true;check.setAttribute('aria-label','Usar apelido para '+r.name);
       text.type='text';text.maxLength=40;text.value=r.nickname_suggestion;text.setAttribute('aria-label','Apelido de '+r.name);
       const full=document.createElement('small');full.textContent=r.name;p.append(check,' ',text,' ',full);section.append(p);lines.push([r,check,text]);
     }
     // 1.0089 r13 (P_LOTE17_11/18): contador de marcados e aviso de apelido repetido.
     const status=document.createElement('p');status.className='investment-event-hint';status.setAttribute('aria-live','polite');section.append(status);
     const taken=new Map(records.assets.filter(r=>r.nickname).map(r=>[r.nickname.trim().toLowerCase(),r.name]));
     const review=()=>{
       const chosen=lines.filter(([,check,text])=>check.checked&&text.value.trim());
       const seen=new Map(),repeated=new Set();
       for(const [r,,text] of chosen){const key=text.value.trim().toLowerCase();if(seen.has(key)||taken.has(key))repeated.add(text.value.trim());seen.set(key,r.name);}
       for(const [,,text] of lines)text.classList.toggle('negative',repeated.has(text.value.trim()));
       status.textContent=chosen.length+' de '+lines.length+' marcado'+(lines.length===1?'':'s')+(repeated.size?' · Apelido repetido: '+[...repeated].join(', ')+' (pode salvar, mas fica difícil distinguir).':'');
     };
     for(const [,check,text] of lines){check.addEventListener('change',review);text.addEventListener('input',review);}
     toggle.addEventListener('click',()=>setTimeout(review,0));review();
     const save=document.createElement('button');save.type='button';save.className='primary';save.textContent='Salvar apelidos marcados';
     save.onclick=async()=>{
       const owner=workspace,request=managementRequest;save.disabled=true;let done=0;
       try{
         for(const [r,check,text] of lines){
           if(!check.checked||!text.value.trim())continue;
           await api('/api/workspaces/'+owner+'/asset-nickname',{asset:String(r.id),nickname:text.value.trim(),request_key:crypto.randomUUID()});done++;
         }
         if(current(request)&&owner===workspace){byId('invest-result').textContent=done+' apelido'+(done===1?' salvo.':'s salvos.');homeDirty=true;await load(request,()=>false);}
       }catch(error){if(current(request))byId('invest-result').textContent=error.message;save.disabled=false;}
     };
     section.append(save);box.append(section);
   }
   const corporate=records.corporate_events||[];
   if(corporate.length){
     const section=document.createElement('details'),header=document.createElement('summary');
     header.textContent='Eventos de quantidade e custo';section.append(header);
     for(const row of corporate){
       const p=document.createElement('p'),remove=document.createElement('button');
       p.append(day(row.day),' · ');
       if(row.account==null)p.append('Todas as contas');
       else{p.append(account(row.account));if(row.target_account)p.append(' → ',account(row.target_account));}
       p.append(' · ',asset(row.asset),' · ',row.description,' ');if(row.attachment)p.append(clip(row.attachment),' ');p.append(eventAttachButton('corporate',row.id,!!row.attachment),' ');
       remove.type='button';remove.className='investment-review-link';remove.textContent='Excluir';
       remove.title='Excluir este evento';remove.setAttribute('aria-label','Excluir o evento de '+day(row.day)+' · '+asset(row.asset));
       remove.onclick=()=>removeCorporateEvent(row,remove);
       p.append(remove);section.append(p);
     }
     box.append(section);
   }
 }
 async function load(request,shouldRender=()=>true){
   const id=workspace;const result=await Promise.all(['accounts','investments'].map(path=>api('/api/workspaces/'+id+'/'+path)));
   if(!current(request)||id!==workspace)return;
   [accounts,data]=result;portfolioAccounts=accounts;
   if(shouldRender())render();
   history(byId('invest-history'),data,accounts);syncInvestHistory();form.hidden=false;
 }
 // r69 (aprovado pelo Wilson): Ativos, Posições por data e Cotações manuais ficam em Cadastros e na Carteira;
  // nos formulários de operação (provento, compra, venda) a janela mostra só o formulário.
  function syncInvestHistory(){byId('invest-history').hidden=!['position-add','quote-add','asset-add','asset-edit','event-add','portfolio-link','positions-import','title-position-add'].includes(choice.value);}
  choice.onchange=()=>{fundForm=disposalForm=null;byId('invest-result').textContent='';render();syncInvestHistory();};
 form.addEventListener('input',()=>{
   if(choice.value==='cash')byId('invest-result').textContent='';
 });
 let homeDirty=false;
 function refreshChangedHome(){
   if(homeDirty && workspace && !byId('investments-view').hidden){
     homeDirty=false;byId('invest-open').click();
   }
 }
 const hub=byId('investment-home');
 let homeGeneration=0;
 function resetHome(){
   homeGeneration++;
   hub.replaceChildren();
 }
 async function openInvestmentCorrection(row,action,base,refresh){
   const scope=workspace;
   const node=(tag,label)=>{
     const item=document.createElement(tag);
     if(label!==undefined)item.textContent=label;
     return item;
   };
   const modal=node('dialog');modal.className='investment-operation-correction';
   const title=action==='edit'?'Editar operação de investimento':action==='delete'?'Excluir operação de investimento':'Estornar operação de investimento';
   modal.setAttribute('aria-label',title);
   const form=node('form'),fields=node('div'),review=node('section'),buttons=node('div'),message=node('p');
   fields.className='fund-registration-fields';buttons.className='investment-position-actions';
   message.setAttribute('role','status');review.hidden=true;
   const cancel=node('button','Voltar'),submit=node('button','Conferir alteração');cancel.type='button';cancel.dataset.confirmBack='';
   submit.type='submit';submit.className='primary';submit.disabled=true;
   cancel.onclick=()=>modal.close();
   buttons.append(cancel,submit);form.append(fields,review,message,buttons);
   modal.append(node('h2',title),node('p',row.label+' · '+row.name),form);
   document.body.append(modal);modal.addEventListener('close',()=>modal.remove(),{once:true});modal.showModal();
   const active=()=>modal.open&&scope===workspace;
   const endpoint=base+'investment-operation-change';
   const entry_id=row.entry_id;
   const inputs={};
   function field(name,label,type,value,maxLength){
     const title=node('label',label),input=node('input');
     input.name=name;input.type=type;input.value=value;input.required=name!=='receipt'&&name!=='reason';
     if(maxLength)input.maxLength=maxLength;
     title.append(input);fields.append(title);inputs[name]=input;
     return input;
   }
   let original;
   try{
     original=await api(endpoint+'-preview',{entry_id,action:'open'});
     if(!active())return;
   }catch(error){if(active())message.textContent=error.message;return;}
   const principal=original.principal, application=original.operation==='application', payout=original.operation==='payout';
   const quantityLabel=principal?'Principal (R$)':'Quantidade';
   if(action==='edit'){
     field('day',payout?'Data do evento':'Data da operação','date',original.day);
     field('settlement',payout?'Data do pagamento':'Data da liquidação','date',original.settlement);
     if(payout){
       const label=node('label','Tipo de provento'),type=node('select');type.name='payout_type';
       for(const [value,name] of payoutKinds)type.add(new Option(name,value));
       type.value=original.payout_type;inputs.payout_type=type;label.append(type);fields.append(label);
     }
     if(!payout&&(!principal||!application))field('quantity',quantityLabel,'text',original.quantity.replace('.',','));
     field('amount',application?'Valor aplicado (R$)':'Valor líquido (R$)','text',
       ((row.suggested_cents??original.cents)/100).toFixed(2).replace('.',','));
     inputs.amount.inputMode='decimal';
     for(const input of [inputs.quantity].filter(Boolean)){
       input.inputMode='decimal';input.setAttribute('data-investment-decimal','');
     }
     // r49: na aplicação, mudar o valor recalcula a quantidade pelo mesmo preço unitário; a pessoa pode digitar outra quantidade.
     if(application&&inputs.quantity&&Number(original.quantity)>0){
       const unit=original.cents/100/Number(original.quantity);let typed=false;
       inputs.quantity.addEventListener('input',event=>{if(event.isTrusted)typed=true;});
       const parse=text=>Number(String(text).trim().replace(/\.(?=\d{3}(\D|$))/g,'').replace(',','.'));
       inputs.amount.addEventListener('input',()=>{
         const amount=parse(inputs.amount.value);if(typed||!(amount>0)||!(unit>0))return;
         inputs.quantity.value=String(Number((amount/unit).toFixed(8))).replace('.',',');
         inputs.quantity.dispatchEvent(new Event('change',{bubbles:true}));
       });
     }
     if(!application)field('receipt','Referência do comprovante (opcional)','text',original.receipt,80);
   }
   field('reason','Motivo (opcional)','text','',200);
   const normalize=value=>{
     const compact=value.trim();
     return (/^\d{1,3}(?:\.\d{3})+(?:,\d+)?$/.test(compact)?compact.replaceAll('.',''):compact).replace(',','.');
   };
   const qty=value=>principal?money.format(Number(value)):String(value).replace('.',',');
   const signed=value=>money.format((application?-value:value)/100);
   const confirmation=node('input');confirmation.type='checkbox';
   let plan=null,requestKey='',commandText='',balanceToken='',done=false,saving=false;
   function sync(){
     submit.disabled=saving||done||Boolean(plan?.needs_reconciliation&&!confirmation.checked);
     submit.textContent=plan?(action==='edit'?'Salvar edição':action==='delete'?'Confirmar exclusão':'Confirmar estorno'):action==='delete'?'Conferir exclusão':'Conferir alteração';
   }
   function invalidate(){
     plan=null;review.hidden=true;balanceToken='';confirmation.checked=false;message.textContent='';sync();
   }
   fields.addEventListener('input',invalidate);fields.addEventListener('change',invalidate);
   confirmation.onchange=()=>{balanceToken='';sync();};
   function show(plan){
     const cash=plan.cash;
     const effects={
       keep:'Manter o lançamento vinculado',update:'Atualizar o lançamento vinculado',
       reverse:'Lançar o estorno no Extrato','cancel-forecast':'Cancelar a previsão no Extrato',
       'already-deleted':'O lançamento vinculado já foi excluído',
       'already-reversed':'O lançamento vinculado já tem estorno integral',
       delete:'Excluir o lançamento vinculado do Extrato (fica na lixeira)'
     };
     review.replaceChildren(node('h3',action==='delete'?'Será apagado':'Efeito da alteração'));
     if(action==='delete')review.append(node('p','A operação sai do Histórico e da posição do ativo.'));
     if(plan.position)review.append(node('p','Posição atual · '+qty(plan.position.before)+' → '+qty(plan.position.after)));
     review.append(node('p',effects[cash.effect]+' · '+cash.description));
     if(cash.effect==='update'){
       review.append(node('p',(cash.day?noteDay(cash.day):'Sem data')+' · '+signed(cash.cents)+' → '+
         noteDay(plan.target.settlement)+' · '+signed(plan.target.cents)));
       if(plan.target.settlement>plan.today)review.append(node('p','O lançamento ficará previsto no Extrato.'));
       if(cash.realize)review.append(node('p','A previsão será realizada em '+noteDay(plan.target.settlement)+', a data de liquidação informada.'));
     }
     if(cash.effect==='reverse'){
       review.append(node('p','Contrapartida · '+noteDay(plan.today)+' · '+signed(-cash.reversal_cents)));
     }
     for(const text of plan.warnings||[]){const warn=node('p','⚠ '+text);warn.className='investment-date-warning';review.append(warn);}
     if(plan.needs_reconciliation){
       const choice=node('label');choice.append(confirmation,document.createTextNode(' Desfazer a conciliação deste lançamento'));
       review.append(choice);
     }
     review.hidden=false;
   }
   form.onsubmit=async event=>{
     event.preventDefault();
     if(saving||done||!active())return;
     const values=action==='edit'?{day:inputs.day.value,settlement:inputs.settlement.value,
       amount:normalize(inputs.amount.value),quantity:inputs.quantity?normalize(inputs.quantity.value):original.quantity,
       receipt:inputs.receipt?.value||'',...(payout?{payout_type:inputs.payout_type.value}:{})}:null;
     const selection={entry_id,action,...(values?{values}:{})};
     saving=true;cancel.disabled=true;
     for(const input of Object.values(inputs))input.disabled=true;
     sync();
     try{
       if(!plan){
         const result=await api(endpoint+'-preview',selection);
         if(!active())return;
         plan=result;show(plan);message.textContent='';return;
       }
       const command={...selection,revision:plan.revision,reason:inputs.reason.value,
         confirm_reconciled:confirmation.checked};
       const serialized=JSON.stringify(command);
       if(serialized!==commandText){commandText=serialized;requestKey=crypto.randomUUID();}
       await api(endpoint,{...command,request_key:requestKey,...(balanceToken?{balance_confirmation:balanceToken}:{})});
       if(!active())return;
       done=true;cancel.textContent='Fechar';message.textContent=action==='edit'?'Edição salva.':'Estorno registrado.';
       await refresh();
     }catch(error){if(active()){
       if(error.balanceConfirmation)balanceToken=error.balanceConfirmation;else invalidate();
       message.textContent=error.message;
     }}
     finally{if(active()){
       saving=false;cancel.disabled=false;
       for(const input of Object.values(inputs))input.disabled=done;
       if(done)submit.hidden=true;sync();
     }}
   };
   modal.addEventListener('cancel',event=>{if(saving)event.preventDefault();});
   sync();
 }
 // 1.0089 r2: o Extrato corrige ou exclui o lançamento gerado por investimento pela própria operação de origem, em pop-up.
 window.terakronInvestmentChange=(row,action,done)=>openInvestmentCorrection(row,action,'/api/workspaces/'+workspace+'/',done||(async()=>{}));
 async function portfolioHome(records,base,latest){
   resetHome();
   function element(tag,label){
     const node=document.createElement(tag);
     if(label!==undefined)node.textContent=label;
     return node;
   }
   function action(label,run){
     const node=element('button',label);node.type='button';node.onclick=run;return node;
   }
   const filters=element('div');filters.className='toolbar';
   const account=element('select'), period=element('select');
   const now=currentFinanceDay().slice(0,7);
   account.add(new Option('Todas as contas',''));
   for(const p of records.portfolios)account.add(new Option(p.name,p.account));
   function filter(label,input){
     input.setAttribute('aria-label',label);
     const wrap=element('label',label+' ');wrap.append(input);filters.append(wrap);
   }
   filter('Conta',account);filter('Período',period);
   const body=element('div');
   const workspaceLayout=element('div');workspaceLayout.className='invest-home-layout';
   const side=element('nav');side.className='invest-home-nav';side.setAttribute('aria-label','Carteira e consultas');
   const content=element('div');
   const mobilePortfolio={accounts:null,masked:false};
   let activeTab='Visão geral';
   let carteiraSearch='',carteiraObserver=null;
   let incomeTab='future';
   async function manage(mode,prefill){
     // 1.0089 r10: lançamentos abrem em pop-up sobre a página (cadastros seguem como página).
     window.terakronInvestPopup=['fund-new','investment-exit','payout-new','event-add','custody','event'].includes(mode);
     const opening=byId('portfolio-manage').onclick();
     const request=managementRequest;
     await opening;
     if(!current(request)||!data||choice.disabled)return;
     choice.value=mode;choice.onchange();
     // r41: aberto por uma ação específica, o pop-up mostra só aquela operação, com o nome no título.
     choice.closest('label').hidden=true;byId('invest-title').textContent=choice.selectedOptions[0]?.text||'Investimentos';
     if(mode==='fund-new'||mode==='investment-exit'||mode==='payout-new'){
       const context={account:account.value,...prefill,async refresh(){
         const updated=await api(base+'investments').catch(()=>null);
         if(!latest())return;
         if(updated)records=updated;
         // r44: lançamento começado na página do ativo volta para ela.
         if(prefill?.asset){dialog.close?.();await refresh(Number(prefill.asset));return;}
         await refresh();
       }};
       if(mode==='fund-new')fundForm=context;else disposalForm=context;
       render();
     }
     if(account.value&&form.elements.account&&Array.from(form.elements.account.options).some(o=>o.value===account.value)){
       form.elements.account.value=account.value;form.elements.account.dispatchEvent(new Event('change'));
     }
     if(prefill&&!['fund-new','investment-exit','payout-new'].includes(mode)){
       for(const [name,value] of Object.entries(prefill)){
         const field=form.elements.namedItem(name);
         if(field&&(field.tagName!=='SELECT'||Array.from(field.options).some(o=>o.value===String(value)))){
           field.value=String(value);field.dispatchEvent(new Event('change',{bubbles:true}));
         }
       }
       form.querySelector('input:not([hidden]):not([disabled]),select:not([disabled])')?.focus();
     }
   }
   function portfolioPending(positions,r,point,showMarket){
     const names=new Map(r.assets.map(x=>[x.id,x.nickname||x.name])),accountNames=new Map(r.portfolios.map(x=>[x.id,x.name]));
     const items=[];
     for(const pos of positions){
       const reasons=[];
       if(pos.value_reason)reasons.push(['value',pos.value_reason]);
       else if(pos.cents==null)reasons.push(['quote',point.missing?.[pos.asset]||'Sem cotação até a data']);
       if(showMarket&&pos.cost_reason)reasons.push(['cost',pos.cost_reason]);
       if(reasons.length)items.push([pos,reasons]);
     }
     if(!items.length)return null;
     const panel=element('details');panel.className='investment-portfolio-pending';
     panel.append(element('summary','Pendências da carteira · '+items.length));
     panel.append(element('p','Complete o histórico destes ativos para que quantidade, valor e custo entrem nos totais.'));
     const list=element('ul');
     for(const [pos,reasons] of items){
       const item=element('li'),name=names.get(pos.asset)||String(pos.asset);
       item.append(element('strong',name+' · '+(accountNames.get(pos.account)||'')+' · '+String(pos.quantity).replace('.',',')));
       for(const [,text] of reasons)item.append(element('p',text));
       const links=element('div');links.className='investment-pending-actions';
       const link=(label,run)=>Object.assign(action(label,run),{className:'investment-review-link'});
       const target={account:pos.account,asset:pos.asset};
       if(reasons.some(([kind])=>kind!=='quote'))links.append(
         link('Informar posição inicial com custo',()=>manage('position-add',target)),' · ',
         link('Registrar evento (desdobramento, transferência…)',()=>manage('event-add',target)),' · ',
         link('Consultar notas',()=>{byId('note-history-open').click();historySearch.value=records.assets.find(a=>a.id===pos.asset)?.ticker||name;queueNoteHistory()}));
       if(reasons.some(([kind])=>kind==='quote'))links.append(link('Registrar cotação manual',()=>manage('quote-add',{asset:pos.asset})));
       item.append(links);list.append(item);
     }
     panel.append(list);return panel;
   }
   for(const text of ['Visão geral','Carteira','Análise por período','Resultados financeiros','Índices','Proventos','Imposto de renda','Apuração mensal','Declaração anual','GCAP','Automações','Evolução','Balanço patrimonial','Histórico de notas','Histórico de operações','Documentos','Estratégias','Extrato da conta','Ativos','Cotações','Contas']){
     side.append(action(text,async()=>{
       if(text==='Histórico de notas'||text==='Documentos'){byId('note-history-open').click();return}
       if(text==='Evolução'){byId('portfolio-history-open').click();return}
       if(text==='Balanço patrimonial'){byId('portfolio-balance-open').click();return}
       if(text==='Extrato da conta'){await manage('cash');return}
       activeTab=text;await refresh();
     }));
   }
   workspaceLayout.append(side,content);content.append(filters,body);hub.append(workspaceLayout);
   // r35: Contas e Ativos e cotações são consultas na área principal; o cadastro abre no pop-up de Investimentos.
   const catalogTabs=new Set(['Contas','Ativos','Cotações']);
   let catalogSearch='';
   function catalogButton(glyph,icon,label,run){
     const node=action('',run);node.className='icon';
     if(icon)setUiGlyph(node,icon,glyph);else node.textContent=glyph;
     node.title=label;node.setAttribute('aria-label',label);return node;
   }
   async function reloadCatalog(){
     if(!latest()||!catalogTabs.has(activeTab))return;
     const [accountsNow,recordsNow]=await Promise.all([api(base+'accounts').catch(()=>null),api(base+'investments').catch(()=>null)]);
     if(!latest())return;
     if(accountsNow)portfolioAccounts=accountsNow;
     if(recordsNow)records=recordsNow;
     if(catalogTabs.has(activeTab))renderCatalog();
   }
   async function catalogManage(mode,prefill){
     await manage(mode,prefill);
     byId('invest-dialog').addEventListener('close',()=>{
       const accountDialog=byId('account-form').closest('dialog');
       if(accountDialog?.open)accountDialog.addEventListener('close',reloadCatalog,{once:true});
       else reloadCatalog();
     },{once:true});
   }
   // r47: janela única de Juntar ativos (Cadastros → Ativos e aviso da Carteira).
   let pendingAssetMerge=null,mergeReturn=null;
   function openAssetMerge(preset){
     const dialog=element('dialog'),box=element('form');dialog.className='investment-operation-correction investment-merge-dialog';
     const live=[...records.assets].filter(a=>a.active).sort((x,y)=>x.name.localeCompare(y.name,'pt-BR'));
     const pick=text=>{const label=element('label',text),select=element('select');select.required=true;select.add(new Option('Selecione',''));
       for(const a of live)select.add(new Option(a.name+' · '+a.kind+' · #'+a.id,a.id));label.append(select);return [label,select];};
     const [sourceLabel,source]=pick('Cadastro duplicado (sai)'),[targetLabel,target]=pick('Cadastro que fica');
     box.append(element('h2','Juntar ativos'),element('p','Escolha o cadastro duplicado e o que vai ficar. Posições, operações, proventos e cotações passam para o que fica; o duplicado é inativado. A junção fica no histórico e pode ser desfeita.'));
     const pairs=likelyAssetDuplicates(records.assets,records.asset_not_duplicates);
     const hints=element('div');hints.className='investment-merge-hints';
     const drawHints=()=>{hints.replaceChildren();if(!pairs.length)return;hints.append(element('p','Possíveis duplicados ('+pairs.length+'):'));
       for(const pair of pairs){const [out,stay]=pair;const row=element('div');
         const use=element('button',out.name+' → '+stay.name);use.type='button';use.className='investment-review-link';
         use.onclick=()=>{source.value=String(out.id);target.value=String(stay.id);reset();};
         const differ=element('button','Não são o mesmo');differ.type='button';differ.className='investment-review-link';
         differ.onclick=async()=>{differ.disabled=true;try{await api(base+'asset-not-duplicate',{source:String(out.id),target:String(stay.id),request_key:crypto.randomUUID()});
           records.asset_not_duplicates=[...(records.asset_not_duplicates||[]),[out.id,stay.id].sort((x,y)=>x-y)];pairs.splice(pairs.indexOf(pair),1);drawHints();}
           catch(error){message.textContent=error.message;differ.disabled=false;}};
         row.append(use,document.createTextNode(' · '),differ);hints.append(row);}};
     const compare=element('table');compare.className='investment-merge-compare';compare.hidden=true;
     const message=element('p');message.setAttribute('role','status');message.style.whiteSpace='pre-line';
     const buttons=element('div');buttons.className='investment-position-actions';
     const cancel=element('button','Cancelar'),submit=element('button','Conferir');cancel.type='button';submit.type='submit';submit.className='primary';
     buttons.append(cancel,submit);
     const past=element('details');past.className='investment-merge-history';
     const merges=records.asset_merges||[];
     if(merges.length){past.append(element('summary','Junções feitas ('+merges.length+')'));
       for(const item of merges){const row=element('p',noteDay(item.day)+' · '+item.source_name+' → #'+item.target+(item.undone_day?' · desfeita em '+noteDay(item.undone_day):''));
         if(!item.undone_day){const back=element('button','Desfazer');back.type='button';back.className='investment-review-link';
           back.onclick=async()=>{if(!confirm('Desfazer a junção de '+item.source_name+'? As linhas voltam para o cadastro original.'))return;
             back.disabled=true;try{await api(base+'asset-merge-undo',{merge:String(item.id),request_key:crypto.randomUUID()});dialog.close();await reloadCatalog();alert('Junção desfeita: '+item.source_name+' voltou a ser um cadastro separado.');}
             catch(error){message.textContent=error.message;back.disabled=false;}};
           row.append(document.createTextNode(' '),back);}
         past.append(row);}}
     box.append(hints,sourceLabel,targetLabel,compare,message,buttons);if(merges.length)box.append(past);dialog.append(box);document.body.append(dialog);
     let checked=null;
     function reset(){checked=null;submit.textContent='Conferir';message.textContent='';compare.hidden=true;}
     source.onchange=target.onchange=reset;cancel.onclick=()=>dialog.close();
     // r49: ao fechar (juntando ou não), volta para a tela de onde veio o Revisar duplicados.
     dialog.addEventListener('close',()=>{dialog.remove();if(mergeReturn){const origin=mergeReturn;mergeReturn=null;activeTab=origin;refresh();}},{once:true});
     const line=(title,a,b,c)=>{const tr=element('tr');for(const v of [title,a,b,c]){const td=element(tr.childElementCount?'td':'th',String(v));tr.append(td);}return tr;};
     const fmtStats=(s,key)=>key==='cost_cents'?money.format(s[key]/100):key==='fixed_terms'?(s[key]?'Sim':'Não'):key==='quantity'?String(s[key]).replace('.',','):s[key];
     box.onsubmit=async event=>{event.preventDefault();submit.disabled=true;
       try{
         const values={source:source.value,target:target.value};
         if(!checked){const r=await api(base+'asset-merge',{...values,confirm:'',request_key:crypto.randomUUID()});
           checked=values;submit.textContent='Juntar';
           compare.replaceChildren(line('',r.source.name+' (sai)',r.target.name+' (fica)','Depois'));
           for(const [key,title] of [['quantity','Quantidade atual'],['cost_cents','Custo aplicado'],['positions','Registros de posição'],['applications','Aplicações'],
             ['disposals','Vendas e resgates'],['payouts','Proventos'],['quotes','Cotações'],['fixed_terms','Condições do título']])
             compare.append(line(title,fmtStats(r.before.source,key),fmtStats(r.before.target,key),fmtStats(r.after,key)));
           compare.hidden=false;
           message.textContent=r.total+' registro(s) passam para '+r.target.name+'.'+(r.source.kind!==r.target.kind?'\nAtenção: as classes são diferentes ('+r.source.kind+' e '+r.target.kind+'); fica a do cadastro que fica.':'')+(r.position_overlap?'\nAtenção: os dois cadastros têm posição informada na mesma conta. A posição informada mais recente substitui as anteriores, por isso o Depois mostra '+fmtStats(r.after,'quantity')+'. Se a quantidade certa for outra, ajuste depois em Editar ativo → Posições informadas.':'')+'\nConfira e clique em Juntar.';}
         else{const r=await api(base+'asset-merge',{...checked,confirm:'sim',request_key:crypto.randomUUID()});
           const returning=Boolean(mergeReturn);dialog.close();if(!returning)await reloadCatalog();alert('Ativos juntados: '+r.total+' registro(s) agora estão em '+r.target.name+'. Para voltar, use Desfazer em Juntar ativos.');}
       }catch(error){message.textContent=error.message;checked=null;submit.textContent='Conferir';compare.hidden=true;}
       finally{submit.disabled=false;}};
     drawHints();
     if(preset){source.value=String(preset[0]);target.value=String(preset[1]);}
     dialog.showModal();(preset?submit:source).focus();
   }
   // r68: proventos publicados pela B3 desde jan/26, calculados pela posição na data-com; a pessoa escolhe o que registrar.
   async function openB3Payouts(assetId){
     const dialog=element('dialog'),box=element('form');dialog.className='investment-operation-correction investment-b3-payouts';
     const status=element('p','Consultando a B3…');status.setAttribute('role','status');status.style.whiteSpace='pre-line';
     const table=element('table');table.className='investment-merge-compare';const wrap=element('div');wrap.className='table-wrap';wrap.append(table);
     const buttons=element('div');buttons.className='investment-position-actions';
     const cancel=element('button','Fechar'),submit=element('button','Registrar selecionados');cancel.type='button';submit.type='submit';submit.className='primary';submit.disabled=true;
     buttons.append(cancel,submit);
     window.terakronB3Payouts=openB3Payouts;
     box.append(element('h2','Proventos publicados pela B3'),element('p','Dividendos, JCP e rendimentos de ações e FIIs pagos desde 01/01/2026. A quantidade é a sua posição ao fim da data-com; JCP já sai com 15% de IR retido. Ajuste depois, se precisar.'),status,wrap,buttons);
     dialog.append(box);document.body.append(dialog);
     let changed=false;
     cancel.onclick=()=>dialog.close();
     dialog.addEventListener('close',()=>{dialog.remove();if(changed)refresh();},{once:true});
     dialog.showModal();
     let rows=[];
     try{rows=(await api(base+'investment-review/proventos-b3/'+new Date().toLocaleDateString('sv-SE').slice(0,7)+(assetId?'?asset='+encodeURIComponent(assetId):'')))||{};}
     catch(error){status.textContent=error.message;return;}
     const list=rows.rows||[],skipped=rows.skipped||[];
     const labels={dividend:'Dividendo',jcp:'JCP',yield:'Rendimento'};
     const head=element('tr');for(const t of ['','Ativo','Tipo','Data-com','Pagamento','Qtd.','Valor/ação','Líquido','Conta','Situação'])head.append(element('th',t));table.append(head);
     const checks=[];
     for(const row of list){
       const tr=element('tr'),cell=element('td'),check=element('input');check.type='checkbox';check.checked=!row.registered;check.disabled=row.registered;
       check.setAttribute('aria-label','Registrar '+labels[row.payout_type]+' de '+row.ticker+' pago em '+noteDay(row.payment_day));
       cell.append(check);tr.append(cell);
       for(const t of [row.ticker,labels[row.payout_type],noteDay(row.com_day),noteDay(row.payment_day),row.quantity.replace('.',','),
         Number(row.rate).toLocaleString('pt-BR',{maximumFractionDigits:6}),money.format(Number(row.net)),row.account_name,row.registered?'Já registrado':''])tr.append(element('td',t));
       table.append(tr);checks.push([check,row,tr]);
     }
     const pending=checks.filter(([c])=>!c.disabled).length;
     status.textContent=list.length?list.length+' provento(s) encontrados · '+pending+' a registrar.':'Nenhum provento publicado para as ações e FIIs da carteira desde 01/01/2026.';
     if(skipped.length)status.textContent+='\nNão consultados: '+skipped.map(s=>s.issuer+' ('+s.reason+')').join(', ')+'.';
     submit.disabled=!pending;
     box.onsubmit=async event=>{
       event.preventDefault();submit.disabled=true;
       const chosen=checks.filter(([c])=>c.checked&&!c.disabled);let done=0;const failed=[];
       for(const [check,row,tr] of chosen){
         status.textContent='Registrando '+(done+failed.length+1)+' de '+chosen.length+': '+row.ticker+'…';
         const values={payout_type:row.payout_type,asset:String(row.asset),cash_account:String(row.account),day:row.com_day,
           settlement_day:row.payment_day,proceeds:String(row.net),receipt:'B3 '+row.ticker+' '+row.com_day};
         try{
           const preview=await api(base+'investment-payout-preview',values);
           if(preview.matches.length>1)throw new Error('mais de um crédito compatível no Extrato; registre pelo Registrar provento');
           const one=preview.matches[0];
           await api(base+'investment-payout',{...values,cash_choice:one?'link':'create',settlement_revision:preview.revision,
             ...(one?{cash_candidate:one.id}:{}),request_key:crypto.randomUUID()});
           done++;changed=true;check.checked=false;check.disabled=true;tr.lastChild.textContent=one?'Registrado · crédito vinculado':'Registrado';
         }catch(error){failed.push(row.ticker+' '+noteDay(row.payment_day)+': '+error.message);tr.lastChild.textContent='Não registrado';}
       }
       status.textContent=done+' provento(s) registrados.'+(failed.length?'\nNão registrados:\n'+failed.join('\n'):'');
       submit.disabled=!checks.some(([c])=>c.checked&&!c.disabled);
     };
   }
   window.terakronB3Payouts=openB3Payouts;
   // r69: a aba Eventos corporativos registra os selecionados e atualiza proventos divergentes pela edição já existente.
   window.terakronPayoutTools={
     api:(path,body)=>api(base+path,body),
     correct:row=>openInvestmentCorrection(row,'edit',base,async()=>{}),
   };
   function renderCatalog(){
     body.replaceChildren();
     const head=element('div');head.className='investment-catalog-head';
     const tools=element('div');tools.className='catalog-actions';
     head.append(element('h3',activeTab),tools);body.append(head);
     const list=element('ul');list.className='investment-catalog';
     const line=(title,detail,inactive,buttons)=>{
       const item=element('li');item.className='catalog-item'+(inactive?' is-inactive':'');
       const text=element('span');text.className='investment-catalog-text';
       text.append(element('strong',title));if(detail)text.append(element('small',detail));
       const actions=element('span');actions.className='catalog-actions';actions.append(...buttons);
       item.append(text,actions);list.append(item);
     };
     if(activeTab==='Contas'){
       const add=action('＋ Nova conta',()=>catalogManage('account-new'));add.className='primary';tools.append(add);
       const names=new Map((portfolioAccounts||[]).map(a=>[a.id,a.name]));
       const links=new Map(records.portfolios.map(p=>[p.account,p]));
       const holding=new Set((records.positions||[]).map(p=>p.account));
       const rows=(portfolioAccounts||[]).filter(a=>['investment','brokerage'].includes(a.account_type)||links.has(a.id)||holding.has(a.id))
         .sort((a,b)=>Number(b.active)-Number(a.active)||a.name.localeCompare(b.name,'pt-BR'));
       for(const a of rows){
         const bank=links.get(a.id)?.bank;
         const own=['investment','brokerage'].includes(a.account_type);
         const detail=(!own?'Conta corrente com posições':bank?'Conta corrente: '+(names.get(bank)||'conta '+bank):'Sem conta corrente vinculada')+(a.active?'':' · Inativa');
         const buttons=[];
         if(a.active&&own)buttons.push(catalogButton('✎','edit','Editar '+a.name,()=>catalogManage('account-edit',{account:a.id})));
         if(a.active){
           buttons.push(catalogButton('⇄',null,'Vincular '+a.name+' à conta corrente',()=>catalogManage('portfolio-link',{account:a.id})));
         }
         if(own){
         const toggle=catalogButton(a.active?'▣':'↶',null,(a.active?'Inativar ':'Reativar ')+a.name,()=>catalogManage('account-archive',{account:a.id}));
         if(a.active){toggle.replaceChildren();addUiIcon(toggle,'archive-drawers');}
         buttons.push(toggle);
         }
         line(a.name,detail,!a.active,buttons);
       }
       if(!rows.length)body.append(element('p','Nenhuma conta de investimento cadastrada.'));
     }else if(activeTab==='Cotações'){
       // r41: cotações manuais numa aba própria de Cadastros.
       const add=action('＋ Nova cotação',()=>catalogManage('quote-add'));add.className='primary';tools.append(add);
       const names=new Map(records.assets.map(a=>[a.id,a.name]));
       const price=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',maximumFractionDigits:8});
       const rows=[...(records.quotes||[])].sort((a,b)=>b.day.localeCompare(a.day)||String(names.get(a.asset)||'').localeCompare(String(names.get(b.asset)||''),'pt-BR'));
       for(const q of rows)line(names.get(q.asset)||records.historical_asset_names?.[q.asset]||String(q.asset),noteDay(q.day)+' · '+price.format(Number(q.price))+(q.source?' · '+q.source:''),false,[]);
       if(!rows.length)body.append(element('p','Nenhuma cotação manual registrada.'));
     }else{
       const add=action('＋ Novo ativo',()=>catalogManage('asset-add'));add.className='primary';
       const importer=action('Importar posições',()=>catalogManage('positions-import'));
       const search=element('input');search.type='search';search.placeholder='Buscar ativo';search.value=catalogSearch;
       search.setAttribute('aria-label','Buscar ativo por nome ou código');
       // r41: corrige a classe pela B3 (FII, FIAGRO, ETF, BDR) depois de mostrar a lista e pedir confirmação.
       const reclassify=action('Corrigir classes',async()=>{
         reclassify.disabled=true;
         try{
           const preview=await api(base+'asset-reclassify',{confirm:'',request_key:crypto.randomUUID()});
           const rows=preview.suggestions||[];
           if(!rows.length){alert('As classes dos ativos já estão de acordo com a B3.');return;}
           const text=rows.map(r=>r.ticker+': '+r.current+' → '+r.suggested).join('\n');
           if(!confirm('Corrigir a classe de '+rows.length+' ativo(s)?\n\n'+text+'\n\nA quantidade, o custo e o histórico não mudam.'))return;
           const saved=await api(base+'asset-reclassify',{confirm:'sim',request_key:crypto.randomUUID()});
           await reloadCatalog();
           alert(saved.changed+' classe(s) corrigida(s).');
         }catch(error){alert(error.message);}
         finally{reclassify.disabled=false;}
       });
       reclassify.title='Separar FII, FIAGRO, ETF e BDR pelos dados da B3';
       // r45/r47: juntar cadastros duplicados sem perder lançamentos; prévia com antes e depois, histórico e desfazer.
       const merger=action('Juntar ativos',()=>openAssetMerge());
       merger.title='Unir dois cadastros do mesmo ativo sem perder lançamentos';
       {const count=likelyAssetDuplicates(records.assets,records.asset_not_duplicates).length;if(count)merger.textContent='Juntar ativos ('+count+' possíve'+(count>1?'is duplicados':'l duplicado')+')';}
       if(pendingAssetMerge){const pair=pendingAssetMerge;pendingAssetMerge=null;setTimeout(()=>openAssetMerge(pair),0);}
       // r69: junta uma vez as execuções do mesmo ativo e operação nas notas gravadas (com backup e desfazer).
       const consolidateNotes=action('Juntar execuções das notas',async()=>{
         consolidateNotes.disabled=true;
         try{
           const preview=await api(base+'note-consolidate',{confirm:'',request_key:crypto.randomUUID()});
           if(!preview.pending){
             if(confirm('Nenhuma nota com execuções a juntar. Deseja desfazer uma junção anterior?')){
               const undone=await api(base+'note-consolidate',{confirm:'desfazer',request_key:crypto.randomUUID()});
               alert(undone.changed?undone.changed+' nota(s) voltaram às execuções originais.':'Não há junção para desfazer.');
             }
             return;
           }
           const sample=preview.rows.slice(0,15).map(r=>'Nota '+r.note+' · '+noteDay(r.day)+' · '+r.before+' → '+r.after+' linhas').join('\n');
           if(!confirm('Juntar as execuções de '+preview.pending+' nota(s)?\n\n'+sample+(preview.pending>15?'\n…':'')+'\n\nQuantidade, valor e taxas totais não mudam. Notas com day trade ficam como estão. Um backup é feito antes, e dá para desfazer por este mesmo botão.'))return;
           const saved=await api(base+'note-consolidate',{confirm:'sim',request_key:crypto.randomUUID()});
           alert(saved.changed+' nota(s) gravadas com as execuções juntas.');
         }catch(error){alert(error.message);}
         finally{consolidateNotes.disabled=false;}
       });
       consolidateNotes.title='Grava as notas com as execuções do mesmo ativo e operação somadas (uma vez, com backup e desfazer)';
       tools.append(search,reclassify,merger,consolidateNotes,importer,add);
       const quotes=new Map();
       for(const q of records.quotes||[])if(!quotes.has(q.asset))quotes.set(q.asset,q);
       const price=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',maximumFractionDigits:8});
       const rows=[...records.assets].sort((a,b)=>Number(b.active)-Number(a.active)||a.name.localeCompare(b.name,'pt-BR'));
       const draw=()=>{
         list.replaceChildren();
         const term=catalogSearch.trim().toLocaleLowerCase('pt-BR');
         let shown=0;
         for(const a of rows){
           const code=[a.ticker,a.isin,a.cnpj].filter(Boolean).join(' · ');
           if(term&&!(a.name+' '+(a.nickname||'')+' '+code).toLocaleLowerCase('pt-BR').includes(term))continue; // r21: apelido
           const q=quotes.get(a.id);
           const quote=q?'Cotação '+noteDay(q.day)+' · '+price.format(Number(q.price)):'Sem cotação registrada';
           const detail=[a.kind,code,quote,a.active?'':'Inativo'].filter(Boolean).join(' · ');
           const buttons=[];
           if(a.active){
             buttons.push(catalogButton('✎','edit','Editar '+a.name,()=>catalogManage('asset-edit',{asset:a.id})));
             buttons.push(catalogButton('▤',null,'Posições de '+a.name+' (posição inicial ou por data)',()=>catalogManage('position-add',{asset:a.id})));
             buttons.push(catalogButton('$',null,'Registrar cotação de '+a.name,()=>catalogManage('quote-add',{asset:a.id})));
             buttons.push(catalogButton('⚡',null,'Registrar evento de '+a.name+' (desdobramento, transferência…)',()=>catalogManage('event-add',{asset:a.id})));
             const off=catalogButton('▣',null,'Inativar '+a.name,()=>catalogManage('asset-archive',{asset:a.id}));
             off.replaceChildren();addUiIcon(off,'archive-drawers');buttons.push(off);
           }
           line(a.name,detail,!a.active,buttons);shown++;
         }
         if(!shown)list.append(Object.assign(element('li',rows.length?'Nenhum ativo encontrado.':'Nenhum ativo cadastrado.'),{className:'catalog-item'}));
       };
       search.oninput=()=>{catalogSearch=search.value;draw();};
       draw();
       // r41: a consulta Posições por data continua acessível abaixo da lista de ativos.
       const byDate=element('details');byDate.className='investment-advanced-positions';
       const names=new Map(records.assets.map(a=>[a.id,a.name])),accountNames=new Map((portfolioAccounts||[]).map(a=>[a.id,a.name]));
       byDate.append(element('summary','Posições por data ('+(records.positions||[]).length+')'));
       for(const p of [...(records.positions||[])].sort((a,b)=>b.day.localeCompare(a.day)))byDate.append(element('p',noteDay(p.day)+' · '+(accountNames.get(p.account)||p.account)+' · '+(names.get(p.asset)||records.historical_asset_names?.[p.asset]||p.asset)+' · '+String(p.quantity).replace('.',',')));
       body.append(list,byDate);return;
     }
     body.append(list);
   }
   async function refresh(){
     const generation=++homeGeneration;
     filters.hidden=catalogTabs.has(activeTab);
     if(filters.hidden){renderCatalog();return}
     const end=period.value||now;
     const params=new URLSearchParams({start:end,end});
     if(account.value)params.set('account',account.value);
     const showMarket=activeTab==='Carteira'||activeTab==='Visão geral';
     if(showMarket)params.set('market','1');
     body.replaceChildren(element('p','Consultando posições…'));
     try{
       const r=await api(base+'investment-history?'+params);
       if(!latest()||generation!==homeGeneration)return;
       if(!period.length){
         const first=r.first_position_month||now;
         for(let m=now, i=0;(m>=first||i<12)&&i<1200;i++){
           period.add(new Option(monthLabel.format(new Date(m+'-01T12:00:00Z')).replace(' de ',' '),m));
           const d=new Date(m+'-01T12:00:00Z');d.setUTCMonth(d.getUTCMonth()-1);m=d.toISOString().slice(0,7);
         }
       }
       for(const p of r.portfolios){
         if(!Array.from(account.options).some(o=>o.value===String(p.id)))account.add(new Option(p.name,p.id));
       }
       // r79: Apuração mensal e Declaração anual (Em teste) carregam imposto-ui.js sob demanda.
       if(activeTab==='Apuração mensal'||activeTab==='Declaração anual'||activeTab==='GCAP'){
         if(!window.TeraKronTax)await new Promise((ok,ko)=>{const s=document.createElement('script');s.src='/imposto-ui.js';s.onload=ok;s.onerror=()=>ko(new Error('Não foi possível carregar o Imposto de renda. Recarregue a página.'));document.head.append(s)});
         if(!latest()||generation!==homeGeneration)return;
         const glyphs={edit:['✎','edit'],trash:['🗑','delete'],search:['⌕',null],close:['✕',null]};
         const ctx={body,base,account,api,signed,noteDay,refresh,latest:()=>latest()&&generation===homeGeneration,
           icon:(name,label,run)=>catalogButton(...(glyphs[name]||[name,null]),label,run),
           openNote:id=>{byId('note-history-open').click();showNoteDetail(id)}};
         await (activeTab==='Apuração mensal'?window.TeraKronTax.monthly(ctx):activeTab==='GCAP'?window.TeraKronTax.gcap(ctx):window.TeraKronTax.annual(ctx));
         return;
       }
       const sections={'Índices':'indices','Proventos':'proventos','Imposto de renda':'ir','Automações':'automacoes'};
       if(sections[activeTab]){
         const detail=await api(base+'investment-review/'+sections[activeTab]+'/'+end+(account.value?'?account='+encodeURIComponent(account.value):''));
         if(!latest()||generation!==homeGeneration)return;
         body.replaceChildren();
         if(activeTab!=='Proventos')body.append(element('h3',activeTab));
         const notice=element('p');notice.setAttribute('role','status');
         async function saveReview(button,mode,values){
           if(!latest()||generation!==homeGeneration)return;
           button.disabled=true;
           try{
             await api(base+mode,{...values,request_key:crypto.randomUUID()});
             if(latest()&&generation===homeGeneration)await refresh();
           }catch(error){notice.textContent=error.message;button.disabled=false}
         }
         function appendReviewTotals(entries){
           const totals=element('dl');totals.className='investment-review-totals';
           for(const [label,cents] of entries){
             const field=element('div'),value=element('dd');
             signed(cents,value);field.append(element('dt',label),value);totals.append(field);
           }
           body.append(totals);
         }
         function grid(headers,rows,target=body){
           const table=element('table'),head=table.createTHead().insertRow();
           for(const title of headers){const th=element('th',title);th.scope='col';head.append(th)}
           const tbody=table.createTBody();
           for(const values of rows){const row=tbody.insertRow();for(const value of values)row.insertCell().append(value)}
           target.append(table);
         }
         function currency(cents){const value=element('span');signed(cents,value);return value}
         function creditFields(row,asset){
           return {movement:row.movement,account:row.account,day:row.day,cents:row.cents,memo:row.memo,asset:Number(asset)};
         }
         if(activeTab==='Índices'){
           body.append(element('p','Variação mensal · Banco Central do Brasil (SGS)'));
           const result=detail.portfolio;
           if(result?.value!=null){
             const value=element('strong',result.value.toLocaleString('pt-BR',{maximumFractionDigits:2})+'%');value.classList.toggle('negative',result.value<0);
             const line=element('p','Retorno da carteira no período (Dietz modificado) · ');line.append(value);body.append(line);
             grid(['Posição inicial','Posição final','Fluxo líquido de compras, vendas e proventos','Resultado'],[[currency(result.start),currency(result.end),currency(result.flow),currency(result.gain)]]);
           }else body.append(element('p',result.reason));
           grid(['Índice','Variação','Série'],detail.series.map(s=>{
             const rate=element('span',s.value==null?s.status:s.value.toLocaleString('pt-BR',{maximumFractionDigits:4})+'%');
             rate.classList.toggle('negative',s.value<0);return [s.name,rate,String(s.code)];
           }));
         }else if(activeTab==='Automações'){
           const check=element('input');check.type='checkbox';check.checked=detail.enabled;
           const label=element('label');label.className='investment-automation-check';
           label.append(check,'Sugerir créditos de proventos');
           const description=element('p','As sugestões usam a descrição dos créditos do extrato. Em Proventos, escolha o ativo e confirme o vínculo.');
           description.id='investment-suggestions-help';
           check.setAttribute('aria-describedby',description.id);
           check.onchange=()=>saveReview(check,'invest-suggestions',{enabled:check.checked});
           const setting=element('section');setting.className='investment-review-setting';
           setting.append(label,description);body.append(setting);
         }else if(activeTab==='Imposto de renda'){
           // r78: apuração mensal e relatório anual (Em teste). Os totais das notas do mês continuam abaixo.
           body.firstElementChild?.append(' ',Object.assign(element('span','Em teste'),{className:'badge-test',title:'Função em teste: confira os valores no programa da Receita Federal'}));
           const tax=await api(base+'investment-review/ir-apuracao/'+end+(account.value?'?account='+encodeURIComponent(account.value):'')).catch(error=>({error:error.message}));
           if(!latest()||generation!==homeGeneration)return;
           const taxBox=element('section');taxBox.className='investment-tax';body.append(taxBox);
           if(tax.error)taxBox.append(element('p',tax.error));
           else{
             taxBox.append(Object.assign(element('p',tax.notice),{className:'investment-tax-notice'}));
             const date=day=>day?noteDay(day):'—';
             const qty=value=>Number(value).toLocaleString('pt-BR',{maximumFractionDigits:8});
             appendReviewTotals([['DARF 6015 no ano',tax.darf_total],['Prejuízo a compensar · comum',-tax.losses.comum],
               ['Prejuízo a compensar · FII',-tax.losses.fii],['Prejuízo a compensar · day trade',-tax.losses.daytrade]]);
             taxBox.append(body.lastElementChild);
             taxBox.append(element('h3','Apuração mensal · '+tax.year));
             const months=tax.months.filter(m=>m.operations||m.due||m.accumulated||m.carried_in);
             if(months.length){
               grid(['Mês','Vendas de ações','Comum','FII','Day trade','IRRF','DARF 6015','Vencimento'],months.map(m=>{
                 const sales=currency(m.stock_sales);if(m.exempt&&m.stock_sales)sales.title='Até R$ 20 mil: ganho em ações isento no mês';
                 const due=m.due?currency(m.due):element('span',m.accumulated?'Acumula '+money.format(m.accumulated/100):'—');
                 if(!m.due&&m.accumulated)due.title='Abaixo de R$ 10,00: soma ao imposto do mês seguinte';
                 return [m.label,sales,currency(m.pools.comum.result),currency(m.pools.fii.result),currency(m.pools.daytrade.result),
                   currency(m.irrf),due,element('span',m.darf?date(m.darf.due_day):'—')];
               }),taxBox);
               const pending=months.flatMap(m=>m.uncovered.map(u=>date(u.day)+' · '+u.name+' · '+u.reason).concat(m.outside.map(o=>date(o.day)+' · '+o.name+' · '+o.kind+' fica fora da apuração automática')));
               if(pending.length||tax.warnings.length){
                 const list=element('details');list.className='investment-tax-pending';
                 list.append(element('summary','Conferir '+(pending.length+tax.warnings.length)+' operação(ões) fora do cálculo'));
                 for(const text of [...pending,...tax.warnings])list.append(element('p',text));
                 taxBox.append(list);
               }
             }else taxBox.append(element('p','Nenhuma venda de renda variável no ano.'));
             taxBox.append(element('h3','Relatório anual · '+tax.year));
             taxBox.append(element('h4','Bens e direitos'));
             const accountName=id=>Array.from(account.options).find(o=>o.value===String(id))?.textContent||'';
             if(tax.goods.length)grid(['Ativo','Conta','Classe','Código','Quantidade em 31/12','Situação em 31/12/'+(tax.year-1),'Situação em 31/12/'+tax.year],tax.goods.map(g=>[
               g.name,accountName(g.account),g.kind,element('span',g.code||'Confira'),qty(g.quantity),
               g.previous==null?element('span','Sem custo'):currency(g.previous),
               g.current==null?element('span','Sem custo'):currency(g.current)]),taxBox);
             else taxBox.append(element('p','Nenhuma posição no período.'));
             for(const [title,rows] of [['Rendimentos isentos e não tributáveis',tax.exempt],['Rendimentos sujeitos à tributação exclusiva',tax.exclusive],['Outros recebimentos',tax.other]]){
               if(!rows.length&&title==='Outros recebimentos')continue;
               taxBox.append(element('h4',title));
               if(rows.length)grid(['Tipo','Valor no ano','Ativos'],rows.map(r=>[r.label,currency(r.cents),element('span',r.assets.map(a=>a.name).join(', ')||'—')]),taxBox);
               else taxBox.append(element('p','Nenhum valor no ano.'));
             }
           }
           body.append(element('h3','Notas do mês'));
           const notes=detail.notes;
           const sum=field=>notes.reduce((total,n)=>total+n[field],0);
           appendReviewTotals([
             ['Compras',sum('buys')],['Vendas',sum('sales')],['Custos',sum('fees')],
             ['IRRF normal',sum('regular')],['IRRF day trade',sum('day_trade')],
             ['Proventos vinculados',detail.payouts.reduce((total,p)=>total+p.cents,0)],
           ]);
           body.append(element('h3','Notas por data do pregão'));
           if(notes.length)grid(['Pregão','Nota','Vendas','Custos'],notes.map(n=>[noteDay(n.day),Object.assign(action(n.number,()=>{byId('note-history-open').click();showNoteDetail(n.id)}),{className:'investment-review-link',title:'Abrir a nota '+n.number}),currency(n.sales),currency(n.fees)]));
           else body.append(element('p','Nenhuma nota confirmada no período.'));
           body.append(action('Consultar proventos',()=>{activeTab='Proventos';refresh()}),element('small',' A apuração mensal acima usa o custo médio das notas, posições e resgates registrados.'));
         }else{
           const confirmed=detail.payouts;
           const registered=detail.registered_payouts||[];
           const received=registered.filter(p=>p.status==='recebido');
           const planned=registered.filter(p=>p.status==='previsto');
           const registrar=action('Registrar provento',()=>manage('payout-new'));
           registrar.className='primary investment-context-actions';
           const incomeTitle=element('h2','Proventos');
           incomeTitle.className='investment-income-title';
           filters.prepend(incomeTitle);
           const fromB3=action('Buscar na B3',()=>openB3Payouts());fromB3.className='investment-secondary-button';fromB3.title='Proventos publicados pela B3 desde 01/01/2026';
           // r69: completa uma vez categoria, contato e meio dos proventos antigos (só o que estiver vazio), com prévia e backup.
           const backfill=action('Completar proventos e notas antigos',async()=>{
             backfill.disabled=true;
             try{
               const preview=await api(base+'payout-backfill',{confirm:'',request_key:crypto.randomUUID()});
               if(!preview.pending){alert('Todos os proventos já têm categoria, contato e meio de pagamento.');return;}
               const sample=preview.rows.slice(0,15).map(r=>noteDay(r.day)+' · '+r.asset+' · '+r.kind+' (falta: '+r.missing.join(', ')+')').join('\n');
               if(!confirm('Completar '+preview.pending+' provento(s)?\n\n'+sample+(preview.pending>15?'\n…':'')+'\n\nCategoria Investimento pelo tipo, contato = emissor e meio Crédito em conta. Só os campos vazios mudam; um backup é feito antes.'))return;
               const saved=await api(base+'payout-backfill',{confirm:'sim',request_key:crypto.randomUUID()});
               alert(saved.changed+' provento(s) completados.');refresh();
             }catch(error){alert(error.message);}
             finally{backfill.disabled=false;}
           });
           backfill.className='investment-secondary-button';backfill.title='Preenche categoria, contato e meio de pagamento vazios nos proventos já registrados';
           // r69: os atalhos entram uma vez só (na r68 se repetiam a cada troca de conta ou mês).
           for(const stale of filters.querySelectorAll('.investment-income-actions'))stale.remove();
           // r72: os atalhos de Proventos não podem ficar na barra compartilhada ao abrir outra área ou um ativo.
           if(!window.terakronIncomeActionsGuard){
             window.terakronIncomeActionsGuard=true;
             const clear=()=>{for(const node of document.querySelectorAll('.investment-income-actions'))node.remove();};
             document.addEventListener('click',event=>{
               const button=event.target.closest?.('button,a');if(!button)return;
               const area=button.closest('nav');
               if(area&&/Investimentos/.test(area.getAttribute('aria-label')||'')&&button.textContent.trim()!=='Proventos')clear();
               if(button.matches('a[href^="#ativo-"]'))clear();
             },true);
             window.addEventListener('hashchange',()=>{if(/^#ativo-/.test(location.hash))clear();});
           }
           const incomeActions=element('div');incomeActions.className='investment-income-actions';
           // r70: nota de aluguel de ações (BTC) da XP: lê o PDF, mostra os valores por papel e registra pelo fluxo de provento.
           const btcNote=action('Importar nota de BTC',()=>{
             const picker=element('input');picker.type='file';picker.accept='application/pdf';
             picker.onchange=async()=>{
               const file=picker.files[0];if(!file)return;
               const cash=account.value||'';
               if(!cash){alert('Escolha a conta da corretora no filtro Conta antes de importar a nota de BTC.');return;}
               try{
                 const content=await new Promise((ok,fail)=>{const r=new FileReader();r.onload=()=>ok(String(r.result).split(',')[1]);r.onerror=fail;r.readAsDataURL(file);});
                 const result=await api(base+'btc-note-preview',{content,account:cash});
                 const rows=result.notes.flatMap(n=>n.rows.map(r=>({...r,number:n.number,settlement:n.settlement})));
                 const todo=rows.filter(r=>!r.registered&&r.asset);
                 const lines=rows.map(r=>'Nota '+r.number+' · '+noteDay(r.settlement)+' · '+r.ticker+' · '+(r.payout_type==='btc'?'crédito ':'débito ')+money.format(Number(r.net))+
                   (r.registered?' (já registrado)':r.asset?'':' (ativo não cadastrado)')).join('\n');
                 if(!todo.length){alert('Nada a registrar:\n\n'+lines);return;}
                 if(!confirm('Registrar '+todo.length+' lançamento(s) de aluguel (BTC)?\n\n'+lines))return;
                 let done=0;const failed=[];
                 for(const r of todo){
                   const values={payout_type:r.payout_type,asset:String(r.asset),cash_account:cash,day:r.settlement,settlement_day:r.settlement,proceeds:r.net,receipt:r.receipt};
                   try{
                     const p=await api(base+'investment-payout-preview',values);
                     if(p.matches.length>1)throw new Error('mais de um lançamento compatível no Extrato');
                     const one=p.matches[0];
                     await api(base+'investment-payout',{...values,cash_choice:one?'link':'create',settlement_revision:p.revision,...(one?{cash_candidate:one.id}:{}),request_key:crypto.randomUUID()});
                     done++;
                   }catch(error){failed.push(r.ticker+' '+noteDay(r.settlement)+': '+error.message);}
                 }
                 alert(done+' registrado(s).'+(failed.length?'\n\nNão registrados:\n'+failed.join('\n'):''));refresh();
               }catch(error){alert(error.message);}
             };
             picker.click();
           });
           btcNote.className='investment-secondary-button';btcNote.title='Lê a nota de empréstimo de ativos (BTC) da XP e registra o aluguel recebido ou pago';
           // r73: a importação da nota de BTC fica na aba própria em Movimentações; aqui o botão só serve de ponte.
           btcNote.classList.add('investment-btc-note-bridge');btcNote.hidden=true;
           if(matchMedia('(max-width:600px)').matches){
             const more=element('details');more.className='investment-income-more';
             const trigger=element('summary','⋮');trigger.setAttribute('aria-label','Mais ações de Proventos');
             const menu=element('div');menu.className='investment-income-more-menu';menu.append(backfill);
             more.append(trigger,menu);incomeActions.append(registrar,fromB3,btcNote,more);
           }else incomeActions.append(registrar,fromB3,btcNote,backfill);
           filters.append(incomeActions);
           const incomeTabs=element('nav');
           incomeTabs.className='investment-area-tabs';
           incomeTabs.setAttribute('aria-label','Consultas de proventos');
           const incoming=element('section'), paid=element('section');
           const incomingButton=action('A receber',()=>showIncome('future'));
           const paidButton=action('Recebidos',()=>showIncome('paid'));
           const chart=element('section');
           chart.className='investment-payout-chart investment-detail-panel';
           paid.append(chart);
           let chartRequested=false;
           async function showPayoutChart(){
             if(chartRequested)return;
             chartRequested=true;
             const requestedAccount=account.value;
             try{
               const query=requestedAccount?'?account='+encodeURIComponent(requestedAccount):'';
               const history=await api(base+'investment-review/proventos-historico/'+end+query);
               if(!latest()||generation!==homeGeneration||!chart.isConnected)return;
               const select=element('select');
               for(const size of [12,6])select.add(new Option('Últimos '+size+' meses',String(size)));
               const label=element('label','Período do gráfico '),content=element('div'),details=element('details');
               label.append(select);details.append(element('summary','Valores por mês'));
               chart.replaceChildren(element('h3','Proventos recebidos por tipo'),label,content,details);
               const format=new Intl.DateTimeFormat('pt-BR',{month:'short',year:'2-digit',timeZone:'UTC'});
               function drawChart(){
                 const points=history.points.slice(-Number(select.value));
                 const labels=points.map(p=>format.format(new Date(p.month+'-01T12:00:00Z')));
                 content.replaceChildren(levePayoutChart(points,labels));
                 const table=element('table'), headings=table.createTHead().insertRow();
                 for(const name of ['Mês','Dividendos','JCP','Rendimentos','Cupons de juros','Amortização']){
                   const heading=element('th',name);heading.scope='col';headings.append(heading);
                 }
                 const tableBody=table.createTBody();
                 for(const [i,point] of points.entries()){
                   const row=tableBody.insertRow(),month=element('th',labels[i]);month.scope='row';row.append(month);
                   for(const kind of ['dividend','jcp','yield','coupon','amortization'])row.insertCell().append(currency(point.values[kind]));
                 }
                 details.querySelector('table')?.remove();
                 details.append(table);
               }
               select.onchange=drawChart;
               drawChart();
             }catch(error){
               if(latest()&&generation===homeGeneration&&chart.isConnected)chart.textContent=error.message;
             }
           }
           function showIncome(section){
             incomeTab=section;
             incoming.hidden=section!=='future';
             paid.hidden=section!=='paid';
             incomingButton.setAttribute('aria-pressed',String(section==='future'));
             paidButton.setAttribute('aria-pressed',String(section==='paid'));
             if(section==='paid')showPayoutChart();
           }
           incomeTabs.append(paidButton,incomingButton);
           body.append(incomeTabs);
           const totals=[['Recebido e vinculado no mês',[...confirmed,...received].reduce((total,p)=>total+p.cents,0)]];

           appendReviewTotals(totals);
           const projection=element('dl');projection.className='investment-review-totals investment-income-projection';
           const card=element('div'),knownTotal=element('dd','Consultando…');
           const totalsHelp=element('small');
           card.append(element('dt','A receber · bruto estimado'),knownTotal,totalsHelp);
           projection.append(card);
           const incomeMetrics=element('div');incomeMetrics.className='investment-income-metrics';
           incomeMetrics.append(body.lastElementChild,projection);
           body.append(incomeMetrics,incoming,paid);
           showIncome(incomeTab);
           const discovery=element('details');discovery.open=true;
           const searchStatus=element('p');searchStatus.setAttribute('role','status');
           const suggestions=element('div');suggestions.className='investment-income-suggestions';
           const lookup=action('Atualizar busca',findIncome);
           discovery.append(element('summary','Sugestões de proventos'),lookup,searchStatus,suggestions);
           paid.append(discovery);
           async function findIncome(){
             const current=()=>latest()&&generation===homeGeneration&&discovery.isConnected;
             lookup.disabled=true;searchStatus.textContent='Consultando os boletins da B3 e os créditos do Extrato…';
             suggestions.replaceChildren();
             try{
               const result=await api(base+'investment-income-suggestions/'+end+(account.value?'?account='+account.value:''));
               if(!current())return;
               const counts=result.requested?result.scanned+' de '+result.requested+' boletins disponíveis no período. ':'';
               const busy=result.busy?'A consulta à B3 está ocupada. Atualize para tentar novamente. ':'';
               searchStatus.textContent=busy+counts+(result.suggestions.length?'Confira os eventos antes de registrar.':
                 'Nenhum provento novo foi identificado para os ativos cadastrados.');
               if(result.remaining)searchStatus.textContent+=' Há mais '+result.remaining+' resultado(s). Use o filtro de conta para refinar.';
               for(const item of result.suggestions){
                 const card=element('article');card.className='investment-operation-card';
                 const kind=payoutKinds.find(([key])=>key===item.payout_type)?.[1];
                 for(const [label,value] of [['Pagamento',noteDay(item.payment)],['Tipo',kind],
                   ['Ativo',item.asset_name+' · '+item.asset_class],['Fonte',item.source?'Boletim da B3':'Extrato']]){
                   const cell=element('div');cell.append(element('small',label),element('strong',value));card.append(cell);
                 }
                 if(item.unit){
                   const price=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',
                     minimumFractionDigits:2,maximumFractionDigits:12}).format(Number(item.unit));
                   const cell=element('div');cell.append(element('small','Por unidade no boletim'),element('strong',price));card.append(cell);
                 }
                 if(item.credit){
                   const cell=element('div');cell.append(element('small','Crédito identificado'),
                     element('strong',money.format(item.credit.cents/100)+' · '+item.credit.memo));card.append(cell);
                 }
                 const controls=element('div');controls.className='investment-position-actions';
                 controls.append(action('Conferir provento',()=>manage('payout-new',{
                   asset:String(item.asset),account:item.credit?String(item.credit.account):account.value,
                   payment:item.payment,eventDay:item.event_day,payoutType:item.payout_type,receipt:item.receipt,cents:item.credit?.cents
                 })));
                 if(item.source){
                   const link=element('a','Ver boletim');link.href=item.source;link.target='_blank';link.rel='noopener noreferrer';
                   controls.append(link);
                 }
                 card.append(controls);suggestions.append(card);
               }
             }catch(error){if(current())searchStatus.textContent=error.message;}
             finally{if(current())lookup.disabled=false;}
           }
           findIncome();
           const calendar=element('section');calendar.className='investment-detail-panel investment-income-calendar';
           const forecastStatus=element('p');forecastStatus.setAttribute('role','status');
           const forecasts=element('div');forecasts.className='investment-income-table';
           forecasts.tabIndex=0;
           forecasts.setAttribute('role','region');
           forecasts.setAttribute('aria-label','Tabela de próximos pagamentos');
           const reload=action('Atualizar',loadIncomeForecast);
           reload.setAttribute('aria-label','Atualizar próximos pagamentos');
           const calendarHeader=element('header');
           const calendarTitle=element('div');
           calendarTitle.append(element('h3','Próximos pagamentos · 90 dias'),forecastStatus);
           calendarHeader.append(calendarTitle,reload);
           calendar.append(calendarHeader,forecasts);
           const privateForm=element('form');
           const privatePanel=element('details');
           privatePanel.hidden=true;
           privatePanel.append(element('summary','Prever pagamento de renda fixa'),privateForm);
           calendar.append(privatePanel);
           const paymentStatus=element('p');
           paymentStatus.setAttribute('role','status');
           let privateOptionsSignature='';
           function renderPrivatePayments(titles){
             const eligible=titles.filter(item=>!account.value||String(item.account)===account.value);
             privatePanel.hidden=!eligible.length;
             const signature=JSON.stringify(eligible);
             if(signature===privateOptionsSignature)return;
             privateOptionsSignature=signature;
             privateForm.replaceChildren();
             if(!eligible.length)return;
             const controls=element('div');controls.className='fund-registration-fields';
             function field(label,node){
               const wrap=element('label');wrap.append(element('span',label),node);controls.append(wrap);
               return wrap;
             }
             const title=element('select');title.name='private_title';
             for(const [index,item] of eligible.entries())title.add(new Option(item.name+' · '+item.account_name,index));
             field('Título e conta',title);
             const kind=element('select');kind.name='private_kind';
             const kinds=field('Pagamento do título',kind);
             const payment=element('input');payment.type='date';payment.name='private_date';payment.required=true;
             const dateField=field('Data do pagamento',payment);
             const notice=element('select');notice.name='private_event';notice.required=true;
             const agendaField=field('Evento da ANBIMA',notice);
             const amount=element('input');amount.name='private_net';amount.inputMode='decimal';amount.required=true;
             field('Valor líquido total (R$)',amount);
             const basis=element('select');basis.name='private_basis';
             basis.add(new Option('252 dias úteis','252'));basis.add(new Option('360 dias corridos','360'));
             basis.add(new Option('365 dias corridos','365'));
             const basisField=field('Base de juros',basis);
             const accrual=element('input');accrual.type='date';accrual.name='private_accrual';
             const accrualField=field('Início do período de juros',accrual);
             const tax=element('select');tax.name='private_tax';
             tax.add(new Option('Pessoa física · estimar tributos','person'));
             tax.add(new Option('Sem desconto no cálculo','gross'));
             const taxField=field('Tributação',tax);
             const lag=element('select');lag.name='private_lag';
             for(const n of [0,1,2,3])lag.add(new Option(n===0?'Mês corrente':n===1?'1 mês':n+' meses',n));
             lag.value='1';
             const lagField=field('Defasagem do índice mensal',lag);
             const nominal=element('input');nominal.name='private_nominal';nominal.inputMode='decimal';
             const nominalField=field('Saldo nominal da posição (R$)',nominal);
             const amort=element('input');amort.name='private_amort';amort.setAttribute('data-investment-decimal','');amort.inputMode='decimal';
             const amortField=field('Amortização sobre o saldo (%)',amort);
             const units=element('input');units.inputMode='decimal';units.name='private_units';
             const unitsField=field('Quantidade da posição em títulos',units);
             const confirmUnits=action('Guardar quantidade',async()=>{
               const selected=eligible[Number(title.value)];
               try{
                 const answer=await api(base+'investment-payment-units',{asset:String(selected.asset),cash_account:String(selected.account),
                   quantity:units.value,request_key:crypto.randomUUID()});
                 error.textContent='Quantidade registrada: '+answer.quantity;
                 await loadIncomeForecast();
               }catch(failure){error.textContent=failure.message;}
             });
             unitsField.append(confirmUnits);
             const estimateStatus=element('p');estimateStatus.setAttribute('role','status');
             let estimateVersion=0,manualAmount=false,lastEstimate='';
             const referenceStatus=element('p');
             referenceStatus.setAttribute('role','status');
             let referenceKey='',referenceTarget=null,referenceTouched=false,referenceVersion=0;
             function referenceEdited(e){
               if(e.target===referenceTarget){
                 referenceTouched=true;
                 referenceStatus.textContent='Valor informado manualmente.';
               }
             }
             for(const input of [nominal,amort])input.addEventListener('input',referenceEdited);
             function lookupReference(selected,event){
               const target=!nominalField.hidden&&selected.kind==='Tesouro Direto'?nominal:
                 event&&['amortization','combined'].includes(event.kind)?amort:null;
               const key=event&&target&&event.settlement_day?[event.asset,event.kind,event.settlement_day].join('|'):'';
               if(referenceKey===key)return;
               if(referenceTarget)referenceTarget.value='';
               const version=++referenceVersion;
               referenceKey=key;
               referenceTarget=target;
               referenceTouched=false;
               referenceStatus.textContent='';
               if(!key)return;
               referenceStatus.textContent='Buscando referência publicada…';
               api(base+'investment-payment-reference',{asset:event.asset,kind:event.kind,settlement_day:event.settlement_day,
                 request_key:crypto.randomUUID()}).then(result=>{
                 if(referenceVersion!==version||referenceTouched||!privateForm.isConnected)return;
                 if(!result.value){referenceStatus.textContent='Referência indisponível para este evento. Preencha o campo manualmente.';return;}
                 target.value=result.value.replace('.',',');
                 const link=element('a',result.source);
                 link.href=result.url;link.target='_blank';link.rel='noopener noreferrer';
                 referenceStatus.replaceChildren(link,document.createTextNode(' · '+noteDay(result.reference_day)+
                   (result.indicative?' · Último VNA publicado, usado como estimativa para o pagamento futuro.':'')));
                 calculate();
               }).catch(()=>{
                 if(referenceVersion===version&&!referenceTouched&&privateForm.isConnected)
                   referenceStatus.textContent='Consulta indisponível. Preencha o campo manualmente.';
               });
             }
             const recalculate=action('Calcular previsão',()=>calculate(true));
             const help=element('p');
             const error=paymentStatus;
             const submit=element('button','Registrar previsão');submit.type='submit';
             const candidate=element('select');candidate.name='private_candidate';
             const candidatesField=field('Crédito no Extrato',candidate);candidatesField.hidden=true;
             const findCredit=action('Buscar crédito recebido',async()=>{
               if(!privateForm.reportValidity())return;
               const data=contractData();
               if(!data)return;
               findCredit.disabled=true;
               error.textContent='Buscando créditos no Extrato…';
               try{
                 const result=await api(base+'investment-private-payment-preview',data);
                 if(!privateForm.isConnected)return;
                 if(JSON.stringify({...data,request_key:''})!==JSON.stringify({...contractData(),request_key:''}))return;
                 candidate.replaceChildren(new Option('Escolha um crédito',''),
                   ...result.matches.map(item=>new Option(item.description+' · '+money.format(item.cents/100),item.id)));
                 candidatesField.hidden=!result.matches.length;
                 error.textContent=result.matches.length?'Selecione o crédito que corresponde a este pagamento.':'Nenhum crédito disponível para essa conta e data.';
               }catch(failure){if(privateForm.isConnected)error.textContent=failure.message;}
               finally{findCredit.disabled=false;}
             });
             const source=element('a','Consultar agenda da ANBIMA');
             source.href='https://debentures.prd.anbima.com.br/exploreosnd/consultaadados/eventosfinanceiros/agenda_f.asp';
             source.target='_blank';source.rel='noopener noreferrer';
             const privateActions=element('div');privateActions.className='investment-position-actions';
             privateActions.append(submit,recalculate,findCredit);
             privateForm.append(controls,help,referenceStatus,estimateStatus,source,error,privateActions);
             function clearCredit(){
               candidate.replaceChildren();
               candidatesField.hidden=true;
               submit.textContent='Registrar previsão';
               error.textContent='';
             }
             async function calculate(force=false){
               const selected=eligible[Number(title.value)];
               const generation=++estimateVersion;
               const event=contractData();
               lookupReference(selected,event);
               const periodic=event&&['interest','combined'].includes(event.kind)&&selected.kind!=='Tesouro Direto';
               amortField.hidden=!event||!['amortization','combined'].includes(event.kind);
               if(!manualAmount&&amount.value===lastEstimate)amount.value='';
               if(!event||!event.settlement_day||(referenceTarget===nominal&&!nominal.value)||(periodic&&!accrual.value)||(!amortField.hidden&&!amort.value)){
                 estimateStatus.textContent=periodic&&!accrual.value?'Informe o início do período dos juros.':
                    !amortField.hidden?'Informe o percentual da amortização previsto na emissão.':'';
                 return;
               }
               estimateStatus.textContent='Calculando com as condições do título…';
               if(force)manualAmount=false;
               if(!manualAmount&&amount.value===lastEstimate)amount.value='';
               try{
                 const result=await api(base+'investment-private-estimate-preview',{
                   asset:String(selected.asset),cash_account:String(selected.account),kind:event.kind,nominal:MoneyInput.canonical(nominal.value),amortization:amort.value,
                   settlement_day:event.settlement_day,basis:basis.value,accrual_start:accrual.value,
                   tax_mode:tax.value,lag:lag.value,request_key:crypto.randomUUID()
                 });
                 if(generation!==estimateVersion||!privateForm.isConnected)return;
                 if(!manualAmount){
                   lastEstimate=(result.cents/100).toFixed(2).replace('.',',');
                   amount.value=lastEstimate;
                   clearCredit();
                 }
                 const moneyText=cents=>money.format(cents/100);
                 estimateStatus.textContent='Aplicado '+moneyText(result.principal)+' · Juros brutos '+moneyText(result.gross_interest)+
                   ' · IR estimado '+moneyText(result.ir)+' · IOF estimado '+moneyText(result.iof)+
                   (result.projected?' · Índice futuro estimado pela última publicação do Banco Central.':'')+
                   (result.monthly?' · Índice mensal aproximado por competência.':'')+
                   (manualAmount?' · O valor digitado foi mantido.':'');
               }catch(failure){
                 if(generation===estimateVersion&&privateForm.isConnected){
                   if(!manualAmount&&amount.value===lastEstimate)amount.value='';
                   estimateStatus.textContent=failure.message;
                 }
               }
             }
             function updateTitle(){
               const item=eligible[Number(title.value)];
               const bond=item.kind==='Debênture'&&item.events.length>0;
               kinds.hidden=dateField.hidden=bond;
               source.hidden=!bond;
               agendaField.hidden=!bond;
               payment.disabled=bond;notice.disabled=!bond;
               const treasury=item.kind==='Tesouro Direto';
               const issue=['Debênture','CRI','CRA'].includes(item.kind);
               unitsField.hidden=!issue;units.value=item.units||'';
               nominalField.hidden=!issue&&!(treasury&&!item.treasury_fixed);
               nominalField.firstChild.textContent=treasury?'Valor nominal atualizado por título (R$)':'Saldo nominal da posição (R$, se diferente do aplicado)';
               basisField.hidden=accrualField.hidden=treasury;
               taxField.hidden=recalculate.hidden=false;
               lagField.hidden=!['ipca','igpm','tr'].includes(item.rate_type);
               basis.disabled=['cdi','cdi-plus','selic'].includes(item.rate_type);
               if(basis.disabled)basis.value='252';
               kind.replaceChildren(new Option('Resgate no vencimento','principal'),new Option('Juros periódicos','interest'));
               if(issue&&!bond)kind.append(new Option('Amortização','amortization'),new Option('Juros e amortização','combined'));
               notice.replaceChildren(...item.events.map((event,index)=>new Option(noteDay(event.payment)+' · '+event.label,index)));
               notice.disabled=!bond||!item.events.length;
               submit.disabled=findCredit.disabled=bond&&!item.events.length;
               payment.value=item.payment_expiry;payment.readOnly=true;
               accrual.value='';
               help.textContent=bond
                 ?item.events.length?'Confira o evento da agenda, a base nominal e os juros da escritura. Para debênture incentivada isenta, escolha Sem desconto.'
                   :'Nenhum evento encontrado para este código. Confira o código CETIP e a agenda da ANBIMA.'
                 :'A previsão usa o valor aplicado e a taxa registrada. Confira a base do contrato e ajuste o valor líquido se necessário.';
               if(!manualAmount&&amount.value===lastEstimate)amount.value='';
               clearCredit();
               calculate();
             }
             title.addEventListener('change',()=>{manualAmount=false;amount.value=lastEstimate=nominal.value=amort.value='';updateTitle();});
             kind.addEventListener('change',()=>{
               payment.readOnly=kind.value==='principal';
               payment.value=payment.readOnly?eligible[Number(title.value)].payment_expiry:'';
               clearCredit();
               calculate();
             });
             for(const node of [notice,payment,amount])node.addEventListener('input',clearCredit);
             amount.addEventListener('input',()=>{manualAmount=true;});
             for(const node of [notice,payment,basis,accrual,tax,lag,nominal,amort])node.addEventListener('change',()=>calculate());
             candidate.addEventListener('change',()=>{submit.textContent=candidate.value?'Vincular crédito':'Registrar previsão';});
             function contractData(){
               const selected=eligible[Number(title.value)];
               const bond=selected.kind==='Debênture'&&selected.events.length>0;
               const scheduled=bond?selected.events[Number(notice.value)]:{kind:kind.value,payment:payment.value};
               return scheduled?{asset:String(selected.asset),cash_account:String(selected.account),kind:scheduled.kind,
                 settlement_day:scheduled.payment,proceeds:MoneyInput.canonical(amount.value),request_key:crypto.randomUUID()}:null;
             }
             privateForm.onsubmit=async event=>{
               event.preventDefault();
               const data=contractData();
               if(!data)return;
               submit.disabled=true;error.textContent='';
               const owner=workspace;
               try{
                 if(candidate.value)data.cash_candidate=candidate.value;
                 const result=await api(base+'investment-private-payment',data);
                 if(owner!==workspace||!privateForm.isConnected)return;
                 markLedgerBalancesChanged(owner);
                 amount.value='';
                 manualAmount=false;lastEstimate='';
                 clearCredit();
                 await loadIncomeForecast();
                 error.textContent=result.state==='received'?'Crédito existente vinculado.':
                   result.updated_amount?'Valor da previsão atualizado no Extrato.':
                   result.created?'Previsão registrada no Extrato.':'Esse pagamento já consta no Extrato.';
               }catch(failure){if(privateForm.isConnected)error.textContent=failure.message;}
               finally{submit.disabled=false;}
             };
             updateTitle();
           }
           incoming.append(calendar);
           async function loadIncomeForecast(){
             const current=()=>latest()&&generation===homeGeneration&&calendar.isConnected;
             const owner=workspace;
             reload.disabled=true;
             forecastStatus.textContent='Consultando o calendário de proventos…';
             knownTotal.textContent='Consultando…';
             totalsHelp.textContent='';
             try{
               const result=await api(base+'investment-income-forecast',{request_key:crypto.randomUUID()});
               if(owner===workspace&&(result.payments_changed||result.forecasts.some(item=>item.created)))markLedgerBalancesChanged(owner);
               if(!current())return;
               const rows=result.forecasts.filter(item=>!account.value||String(item.cash_account)===account.value);
               const coverage=result.personal
                 ?'Calendário de ações, fundos e debêntures, estimativas de cupons do Tesouro e previsões pelo contrato do CDB. '
                 :result.configured?'':'Sem chave habilitada, a fonte oferece consulta pública apenas para MXRF11 e HGLG11. ';
               const unavailable=result.unavailable?'Parte do calendário está indisponível. ':'';
               const anbima=result.anbima_unavailable?'Agenda da ANBIMA indisponível no momento. ':'';
               const remaining=result.remaining?' Há outros pagamentos no período.':'';
               forecastStatus.textContent=coverage+unavailable+anbima+(rows.length?'':'Nenhum pagamento encontrado para esta seleção.')+remaining;
               renderPrivatePayments(result.private_titles);
               const grossRows=rows.filter(item=>!item.net&&item.status!=='Recebido');
               const known=grossRows.filter(item=>item.cents!==null);
               knownTotal.textContent=known.length?money.format(known.reduce((sum,item)=>sum+item.cents,0)/100):'Indisponível';
               totalsHelp.textContent=grossRows.length?known.length+' de '+grossRows.length+' pagamentos brutos com valor':'Nenhuma estimativa bruta nesta seleção.';
               forecasts.replaceChildren();
               if(!rows.length)return;
               const table=element('table'),head=table.createTHead().insertRow(),list=table.createTBody();
               for(const label of ['Ativo','Provento','Data-com','Pagamento','Conta',rows.some(item=>item.net||item.status==='Recebido')?'Valor':'Bruto estimado']){
                 const column=element('th',label);column.scope='col';head.append(column);
               }
               forecasts.append(table);
               for(const item of rows){
                 const row=list.insertRow();
                 const details=list.insertRow();details.hidden=true;
                 details.className='investment-income-row-details';
                 const expand=action(item.name,()=>{
                   details.hidden=!details.hidden;
                   expand.setAttribute('aria-expanded',String(!details.hidden));
                 });
                 expand.setAttribute('aria-expanded','false');
                 const name=element('th');name.scope='row';name.append(expand);row.append(name);
                 for(const text of [item.label,item.dates.map(noteDay).join(', ')||'—',noteDay(item.payment),
                   item.account_name,item.cents===null?'A estimar':money.format(item.cents/100)]){
                   row.insertCell().textContent=text;
                 }
                 const more=details.insertCell();more.colSpan=6;
                 const values=element('div');
                 values.append(element('span','Situação · '+item.status));
                 if(item.cents!==null)values.append(element('span',item.net?'Valor líquido':item.status==='Recebido'?'Valor recebido':'Valor bruto estimado'));
                 if(item.source){
                   const source=element('a',item.source_name||'Consultar fonte');
                   source.href=item.source;source.target='_blank';source.rel='noopener noreferrer';
                   values.append(source);
                 }
                 more.append(values);
               }
             }catch(error){if(current()){
               forecastStatus.textContent=error.message;
               knownTotal.textContent='Indisponível';
             }}
             finally{if(current())reload.disabled=false;}
           }
           loadIncomeForecast();
           const refreshTimer=setInterval(()=>{
             if(!calendar.isConnected||generation!==homeGeneration){clearInterval(refreshTimer);return;}
             if(!document.hidden&&!reload.disabled&&!calendar.contains(document.activeElement)&&!calendar.querySelector('details[open] details[open]'))loadIncomeForecast();
           },3600000);
           if(registered.length){
             const futureList=element('div'), receivedList=element('div');
             futureList.className=receivedList.className='investment-operation-list';
             for(const payout of registered){
               const card=element('article');card.className='investment-operation-card investment-payout-card';
               for(const [label,value] of [['Pagamento',noteDay(payout.settlement)],['Tipo',payout.label],
                 ['Ativo',payout.name],['Crédito',money.format(payout.cents/100)],['Status',payout.status]]){
                 const item=element('div');item.append(element('small',label),element('strong',value));card.append(item);
               }
               if(!payout.reversed){
                 const controls=element('div');controls.className='investment-position-actions';
                 controls.append(action('Editar',()=>openInvestmentCorrection(payout,'edit',base,refresh)),
                   action('Excluir',()=>openInvestmentCorrection(payout,'delete',base,refresh)));
                 card.append(controls);
               }
               (payout.status==='previsto'?futureList:receivedList).append(card);
             }
             if(futureList.children.length){
               const plannedList=element('details');
               const amount=planned.reduce((sum,item)=>sum+item.cents,0);
               plannedList.className='investment-detail-panel';
               plannedList.append(element('summary','Proventos previstos no Extrato · '+money.format(amount/100)),futureList);
               incoming.append(plannedList);
             }
             if(receivedList.children.length)paid.append(element('h3','Proventos registrados'),receivedList);
           }
           if(confirmed.length)grid(['Data','Descrição','Ativo','Crédito','Ação'],confirmed.map(p=>{
             const undo=action('Desvincular',()=>saveReview(undo,'payout-unlink',creditFields(p,p.asset)));
             const classify=action('Classificar provento',()=>manage('payout-new',{
               account:String(p.account),asset:String(p.asset),payment:p.day,cents:p.cents
             }));
             const controls=element('div');controls.className='investment-position-actions';
             controls.append(classify,undo);
             return [noteDay(p.day),p.memo,p.name,currency(p.cents),controls];
           }),paid);
           const rows=detail.credits;
           const showAll=element('input');showAll.type='checkbox';showAll.checked=!detail.enabled;
           const label=element('label');label.append(showAll,' Mostrar todos os créditos do período');
           paid.append(label);
           const credit=element('select'),asset=element('select');
           credit.setAttribute('aria-label','Crédito no extrato');asset.setAttribute('aria-label','Ativo do provento');
           function fill(){
             credit.replaceChildren(new Option('Selecione o crédito',''));
             for(const p of rows.filter(r=>showAll.checked||r.suggested))credit.add(new Option(noteDay(p.day)+' · '+p.memo+' · '+money.format(p.cents/100),p.movement));
           }
           showAll.onchange=fill;fill();
           asset.add(new Option('Selecione o ativo',''));
           for(const a of records.assets.filter(a=>a.active))asset.add(new Option(a.name,a.id));
           const link=action('Vincular crédito ao ativo',()=>{
             const p=rows.find(r=>String(r.movement)===credit.value);
             if(!p||!asset.value){notice.textContent='Escolha um crédito e um ativo.';return}
             saveReview(link,'payout-link',creditFields(p,asset.value));
           });
           paid.append(credit,asset,link);
         }
         body.append(notice);return;
       }

       const mobileList=activeTab==='Carteira'&&matchMedia('(max-width:600px)').matches;
       const point=mobileList?mobilePortfolioPoint(r.points.at(-1),mobilePortfolio.accounts):r.points.at(-1);
       body.replaceChildren();
       const count=r.portfolios.length;
       const summary=byId('portfolio-summary');
       summary.textContent=count===0?'Nenhuma conta com posições ou carteira cadastrada.':count===1?'1 conta de investimento':count+' contas de investimento';
       if(count)summary.textContent+=' · '+records.active_asset_count+' ativos cadastrados';
       const metrics=element('div');metrics.className='invest-home-metrics';
       function metric(label,value,negative=false){
         const card=element('section');card.className='panel';const amount=element('strong',value);
         if(negative)amount.className='negative';card.append(element('small',label),amount);metrics.append(card);
       }
       const amount=point?.cents;
       const lots=point?.holdings||[];
       const withCost=lots.filter(h=>h.cost_cents!=null);
       const known=withCost.length&&withCost.length===lots.length;
       const subtotal=withCost.length?withCost.reduce((total,h)=>total+h.cost_cents,0):null;
       const cost=known?subtotal:null;
       const coveredValue=Object.keys(point?.quotes||{}).length||point?.estimated_positions?point.covered_cents:null;
       metric(showMarket&&!known&&subtotal!==null?'Custo apurado ('+withCost.length+'/'+lots.length+' posições)':'Valor investido',
              showMarket&&subtotal!==null?money.format(subtotal/100):cost===null?'Custo indisponível':money.format(cost/100));
       const marketValue=showMarket?coveredValue:amount;
       metric(point?.estimated_positions?'Posições com valor apurado':showMarket&&amount==null&&marketValue!=null?'Valor das posições cotadas':'Posições a valor de mercado',marketValue==null?'—':money.format(marketValue/100),marketValue<0);
       const gain=amount!=null&&cost!=null?amount-cost:null;
       metric('Resultado da posição',gain==null?'—':money.format(gain/100),gain<0);
       metric('Variação sobre o custo',gain!=null&&cost>0?(gain/cost).toLocaleString('pt-BR',{style:'percent',maximumFractionDigits:2}):'—',gain<0);
       const compactCoverage=activeTab==='Carteira'||activeTab==='Visão geral';
       if(!compactCoverage){
         metric('Ativos com cotação',Object.keys(point?.quotes||{}).length);
       if(point?.estimated_positions)metric('Posições com estimativa contratual',point.estimated_positions);
         metric('Ativos sem cobertura',Object.keys(point?.missing||{}).length);
       }
       const noQuote=lots.filter(position=>position.cents==null).length;
       const coverage=compactCoverage&&lots.length?element('section'):null;
       const classGroups=[];
       if(coverage){
         coverage.className='investment-coverage';
         // r47: aviso de possíveis duplicados na Carteira, com atalho para Juntar ativos.
         const dupPairs=likelyAssetDuplicates(records.assets,records.asset_not_duplicates);
         if(dupPairs.length)queueMicrotask(()=>coverage.append(element('span',' · '+dupPairs.length+' possíve'+(dupPairs.length>1?'is duplicados':'l duplicado')),action('Revisar duplicados',()=>{pendingAssetMerge=dupPairs[0].map(a=>a.id);mergeReturn=activeTab;activeTab='Ativos';refresh();})));
         const quoted=lots.length-noQuote-(point?.estimated_positions||0);
         coverage.append(element('strong',noQuote?'Cobertura parcial':'Cobertura'),
           element('span',quoted+' com cotação · '+(point?.estimated_positions||0)+' com estimativa · '+noQuote+' sem cobertura'));
         if(noQuote&&activeTab==='Visão geral'){
           coverage.append(action('Conferir na Carteira',()=>side.querySelector('[data-area="Carteira"]').click()));
         }else if(noQuote){
           let onlyMissing=false;
           const check=action('Ver posições sem cobertura',()=>{
             onlyMissing=!onlyMissing;
             check.setAttribute('aria-pressed',String(onlyMissing));
             check.textContent=onlyMissing?'Mostrar todas as posições':'Ver posições sem cobertura';
             for(const item of classGroups){
               const missing=Array.from(item.cards).some(card=>card.dataset.missing==='true');
               if(onlyMissing){item.wasOpen=item.group.open;item.group.open=missing;}
               else item.group.open=item.wasOpen;
               item.group.hidden=onlyMissing&&!missing;
               for(const card of item.cards)card.hidden=onlyMissing&&card.dataset.missing!=='true';
             }
           });
           check.setAttribute('aria-pressed','false');
           coverage.append(check);
         }
         if(activeTab==='Visão geral')body.append(coverage);
       }
       if(mobileList){
         // Resumo compacto: mantém os mesmos indicadores e permite abrir os detalhes.
         const summaryBox=element('details');summaryBox.className='portfolio-mobile-summary';
         const heading=element('summary');heading.setAttribute('aria-label','Resumo da Carteira; toque para ver os demais indicadores');
         const primary=element('div');primary.className='portfolio-mobile-primary';
         const cards=[...metrics.children];primary.append(cards[1],cards[2]);
         const hint=element('span','⌄');hint.setAttribute('aria-hidden','true');heading.append(primary,hint);
         summaryBox.append(heading,metrics);body.append(summaryBox);
       }else body.append(metrics);
       if(activeTab==='Carteira'&&coverage)body.append(coverage);
       if(activeTab==='Análise por período'){
         body.append(action('Comparar rentabilidade com os índices',()=>{activeTab='Índices';refresh()}));
         body.append(element('h3','Fechamento da carteira'));
         if(point)body.append(element('p','Posição em '+noteDay(point.day)));
         if(point?.covered_cents!=null)body.append(element('p','Subtotal com cotação: '+money.format(point.covered_cents/100)));
       }
       if(activeTab==='Visão geral'){
         const shortcuts=element('div');
         shortcuts.className='investment-context-actions';
         shortcuts.append(action('Comparar rentabilidade e índices',()=>{
           investmentNavigation.get(side).navigate('Desempenho','Índices');
         }));
         filters.append(shortcuts);
       }
       const positions=point?.holdings||[];
       if(activeTab==='Carteira'){
         const alerts=element('section');
         alerts.className='investment-expiration-alert';
         alerts.hidden=true;
         alerts.setAttribute('aria-label','Vencimento de opções');
         body.append(alerts);
         const accountFilter=account.value?'?account='+encodeURIComponent(account.value):'';
         api(base+'investment-review/vencimentos/'+currentFinanceDay().slice(0,7)+accountFilter).then(result=>{
           if(!latest()||generation!==homeGeneration||!alerts.isConnected||!result.options.length)return;
           for(const [status,title] of [['hoje','Opções que vencem hoje'],['amanhã','Opções que vencem amanhã']]){
             const rows=result.options.filter(option=>option.status===status);
             if(!rows.length)continue;
             const list=element('ul');
             for(const item of rows){
               const side=item.quantity>0?'Comprada':'Vendida';
               list.append(element('li',[item.ticker,item.account_name,side,Math.abs(item.quantity)+' unidades',noteDay(item.expiration)].join(' · ')));
             }
             alerts.append(element('h3',title),list);
           }
           alerts.hidden=!alerts.childElementCount;
         }).catch(()=>{
           if(!latest()||generation!==homeGeneration||!alerts.isConnected)return;
           alerts.append(element('p','Não foi possível consultar os vencimentos de opções.'));
           alerts.hidden=false;
         });
         const addPosition=action('Adicionar posição inicial',()=>manage('position-add'));
         addPosition.className='investment-add-position';
         const controls=element('div');controls.className='investment-position-actions';
         const headerActions=element('div');
         headerActions.className='investment-context-actions';
         const buy=action('Novo investimento',()=>manage('fund-new'));
         buy.className='primary';
         headerActions.append(action('Vender ou resgatar',()=>manage('investment-exit')),buy);
         // r41: busca de ativo na Carteira; filtra as linhas e cartões enquanto digita.
         const finder=element('input');finder.type='search';finder.className='investment-carteira-search';
         finder.placeholder='Buscar ativo';finder.value=carteiraSearch;finder.setAttribute('aria-label','Buscar ativo na Carteira por nome ou código');
         const applyFinder=()=>{
           const term=carteiraSearch.trim().toLocaleLowerCase('pt-BR');
           // r68: a busca também encontra pelo ticker, ISIN ou CNPJ do cadastro, mesmo quando o nome do ativo não traz o código.
           const aliases=term?(records?.assets||[]).filter(a=>[a.ticker,a.isin,a.cnpj,a.code,a.nickname,a.name].some(v=>v&&String(v).toLocaleLowerCase('pt-BR').includes(term))).flatMap(a=>[a.name,a.nickname].filter(Boolean).map(v=>String(v).toLocaleLowerCase('pt-BR'))):[]; // r21: apelido
           let shown=0;
           for(const row of body.querySelectorAll('.investment-position-items > *, table tbody tr')){const text=row.textContent.toLocaleLowerCase('pt-BR');row.hidden=Boolean(term)&&!text.includes(term)&&!aliases.some(name=>text.includes(name));if(!row.hidden)shown++;}
           let none=body.querySelector(':scope > .investment-finder-empty');
           if(term&&!shown){if(!none){none=element('p');none.className='investment-finder-empty';body.prepend(none);}none.textContent='Nenhum ativo com “'+carteiraSearch.trim()+'” nesta conta e período. Limpe a busca para ver a carteira toda.';}else none?.remove();
           for(const group of body.querySelectorAll(':scope > details')){
             const rows=group.querySelectorAll('.investment-position-items > *, table tbody tr');
             group.hidden=Boolean(term)&&rows.length>0&&[...rows].every(row=>row.hidden);
             if(term&&!group.hidden)group.open=true;
           }
         };
         finder.oninput=()=>{carteiraSearch=finder.value;applyFinder();};
         carteiraObserver?.disconnect();carteiraObserver=new MutationObserver(()=>{if(!finder.isConnected){carteiraObserver.disconnect();return}if(carteiraSearch)applyFinder();});
         carteiraObserver.observe(body,{childList:true});
         // r43: busca no mesmo padrão dos filtros (rótulo acima) e botões alinhados pela base.
         const finderLabel=element('label','Buscar ativo');finderLabel.className='investment-carteira-finder';finderLabel.append(finder);
         headerActions.prepend(finderLabel);
         for(const button of headerActions.querySelectorAll('button'))if(!button.classList.contains('primary'))button.className='investment-secondary-button';
         filters.append(headerActions);
         controls.classList.add('investment-class-heading');
         const importPositions=action('Importar posições',()=>manage('positions-import'));
         importPositions.className='investment-add-position';
         controls.append(element('h3','Por classe'),addPosition,importPositions);
         body.append(controls);
       }
       if(activeTab==='Estratégias'){
         body.append(element('h3','Alocação por classe'));
         const allocation=new Map();
         for(const pos of positions){
           const kind=records.assets.find(a=>a.id===pos.asset)?.kind||'Outros';
           const item=allocation.get(kind)||{value:0,missing:0};
           if(pos.cents==null)item.missing++;else item.value+=pos.cents;
           allocation.set(kind,item);
         }
         for(const [name,item] of allocation){
           const line=element('p',name+' · '),v=element('strong');signed(item.value,v);line.append(v);
           if(item.missing)line.append(' · '+item.missing+' posição(ões) sem cotação');
           else if(amount>0)line.append(' · '+(item.value/amount).toLocaleString('pt-BR',{style:'percent',maximumFractionDigits:2}));
           body.append(line);
         }
         if(!positions.length)body.append(element('p','Sem posições nesta competência.'));
         return;
       }
       if(activeTab==='Histórico de operações'){
         const detail=await api(base+'investment-review/historico/'+end+(account.value?'?account='+account.value:''));
         if(!latest()||generation!==homeGeneration)return;
         body.append(element('h3','Operações e proventos do período'));
         for(const row of detail.operations){
           const line=element('p',noteDay(row.day)+' · '+row.label+' · '+row.name+' · '),v=element('span');
           signed(row.cents,v);line.append(v);
           if(row.note)line.append(' · ',action('Nota '+row.number,()=>{byId('note-history-open').click();showNoteDetail(row.note)}));
           body.append(line);
         }
         if(!detail.operations.length)body.append(element('p','Nenhuma operação no período.'));
         return;
       }
       if(activeTab==='Resultados financeiros'){
         const n=r.activity;
         if(n)body.append(element('h3','Movimentos das notas no mês'),
           element('p',n.count+' nota(s) · custos '+money.format(n.fees/100)));
         if(n){const line=element('p','Líquido das notas pelo pregão: '),v=element('strong');signed(n.net,v);line.append(v);body.append(line);}
       }
       if(r.notes?.length){
         const notes=element('section');notes.append(element('h3','Notas e liquidações do período'));
         for(const n of r.notes.slice(0,50)){
           const line=element('p');
           line.append('Nota ',Object.assign(action(n.number,()=>{byId('note-history-open').click();showNoteDetail(n.id)}),{className:'investment-review-link',title:'Abrir a nota '+n.number}),
             ' · Pregão '+noteDay(n.day)+' · Liquidação '+noteDay(n.settlement)+' · ');
           const net=element('span');signed(n.net,net);line.append(net);notes.append(line);
         }
         if(r.notes.length>50)notes.append(action('Ver histórico completo',()=>byId('note-history-open').click()));
         notes.append(element('small','As operações à vista e fracionárias compõem a posição quando o papel corresponde a um único ativo cadastrado. Confira os demais papéis na nota.'));
         body.append(notes);
       }
       if(!positions.length){
         body.append(element('p','Nenhuma posição registrada para esta seleção.'),action('Informar posição inicial',()=>manage('position-add')),action('Importar notas de corretagem',()=>byId('portfolio-note-open').click()));
         return;
       }
       if(activeTab==='Visão geral'||activeTab==='Carteira'){
         const pending=portfolioPending(positions,r,point,showMarket);
         if(pending)body.append(pending);
       }
       const accountNames=new Map(r.portfolios.map(x=>[x.id,x.name]));
       // 1.0089 r6: a Carteira mostra o apelido do ativo quando houver; o nome completo segue na página do ativo.
       const names=new Map(r.assets.map(x=>[x.id,x.nickname||x.name]));
       const kinds=new Map(records.assets.map(x=>[x.id,x.kind]));
       const groups=new Map();
       for(const pos of positions){
         const kind=kinds.get(pos.asset)||'Outros';
         if(!groups.has(kind))groups.set(kind,[]);
         groups.get(kind).push(pos);
       }
       for(const [kind,list] of groups){
         const group=element('details'),summary=element('summary',kind+' · '+list.length);
         group.open=true;group.append(summary);
         for(const pos of list){
           const row=element('details'),name=names.get(pos.asset)||String(pos.asset);
           const size=['CDB','RDB','LCA','LCI','LC','LIG','CRA','CRI','LF','Debênture'].includes(kind)&&pos.cost_cents!=null?
             'Principal '+money.format(pos.cost_cents/100):
             String(pos.quantity).replace('.',',');
           const heading=element('summary',name+' · '+(accountNames.get(pos.account)||'')+' · '+size);
           const value=element('strong',pos.cents==null?'Sem cobertura':money.format(pos.cents/100));
           if(pos.cents<0)value.className='negative';heading.append(' · ',value);row.append(heading);
           const quote=point.quotes[pos.asset];
           const formatted=pos.unit_price==null?'':new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',maximumFractionDigits:8}).format(pos.unit_price);
           row.append(element('p',quote?(formatted?'Cotação '+formatted+' · ':'Cotação de ')+noteDay(quote.day)+' · '+quote.source:point.missing[pos.asset]));
           if(showMarket){
             const line=element('p','Custo da posição ');
             const price=element('strong');
             if(pos.cost_cents==null)price.textContent='indisponível';else signed(pos.cost_cents,price);
             const result=element('strong');
             if(pos.cost_cents==null||pos.cents==null)result.textContent='indisponível';else signed(pos.cents-pos.cost_cents,result);
             line.append(price,' · Resultado ',result);row.append(line);
             if(pos.cost_reason)row.append(element('p',pos.cost_reason));
           }
           row.append(action('Consultar notas deste ativo',()=>{byId('note-history-open').click();historySearch.value=records.assets.find(a=>a.id===pos.asset)?.ticker||name;queueNoteHistory()}));
           group.append(row);
         }
         body.append(group);
       }
     }catch(error){if(latest()&&generation===homeGeneration)body.replaceChildren(element('p',error.message),action('Tentar novamente',refresh));}
   }
   account.onchange=()=>{mobilePortfolio.accounts=null;return refresh()};period.onchange=refresh;await refresh();
 }

 byId('invest-open').onclick=async event=>{
   if(!useModuleLinkInCurrentTab(event))return;
   resetHome();
   if(byId('invest-open').hidden)return;
   const scope=workspace,request=++portfolioRequest;
   const latest=()=>scope===workspace&&request===portfolioRequest&&!byId('investments-view').hidden;
   showFinanceView('investments');byId('portfolio-title').focus();
   const message=byId('portfolio-summary'),box=byId('portfolio-history');
   box.replaceChildren();message.textContent='Carregando carteira…';byId('portfolio-cash').disabled=true;
   try{
     const base='/api/workspaces/'+scope+'/';
     const accountList=api(base+'accounts').then(rows=>{
       if(latest()){
         portfolioAccounts=rows;
         byId('portfolio-cash').disabled=false;
       }
       return rows;
     });
     const [rows,records]=await Promise.all([accountList,api(base+'investments')]);
     if(!latest())return;
     history(box,records,rows);
     await portfolioHome(records,base,latest);
     if(!latest())return;
     if(pendingInvestmentNote){
       const note=pendingInvestmentNote;pendingInvestmentNote=null;
       byId('note-history-open').click();showNoteDetail(note);
     }
   }catch(error){if(latest())message.textContent=error.message;}
 };
 const wizard=byId('portfolio-wizard'),option=byId('portfolio-option'),label=byId('portfolio-label');
 const valuation=byId('portfolio-valuation'), assetFilter=byId('portfolio-valuation-asset');
 const accountFilter=byId('portfolio-valuation-account'), valuationStart=byId('portfolio-valuation-start'), valuationEnd=byId('portfolio-valuation-end');
 const chart=byId('portfolio-valuation-chart'), valuationRows=byId('portfolio-valuation-rows');
 const valuationStatus=byId('portfolio-valuation-status');
 const monthLabel=new Intl.DateTimeFormat('pt-BR',{month:'long',year:'numeric',timeZone:'UTC'});
 let valuationRequest=0;
 function valuationMonthIndex(month){
   const [year,part]=month.split('-').map(Number);return year*12+part-1;
 }
 function valuationMonths(first,current){
   const last=valuationMonthIndex(current);
   const start=Math.max(12,Math.min(last-11,first?valuationMonthIndex(first):last));
   for(const field of [valuationStart,valuationEnd]){
     const selected=field.value;
     const months=document.createDocumentFragment();
     for(let index=start;index<=last;index++){
       const month=String(Math.floor(index/12)).padStart(4,'0')+'-'+String(index%12+1).padStart(2,'0');
       const name=monthLabel.format(new Date(month+'-01T12:00:00Z')).replace(' de ',' ');
       months.append(new Option(name[0].toUpperCase()+name.slice(1),month));
     }
     field.replaceChildren(months);
     field.value=selected||(field===valuationEnd?current:field.options[Math.max(0,field.length-12)].value);
   }
 }
 async function loadValuation(){
   const scope=workspace, generation=++valuationRequest;
   const asset=assetFilter.value, account=accountFilter.value;
   chart.replaceChildren();
   valuationRows.replaceChildren();
   valuationStatus.textContent='Carregando evolução…';
   if(valuationStart.value&&valuationEnd.value&&
      (valuationStart.value>valuationEnd.value||valuationMonthIndex(valuationEnd.value)-valuationMonthIndex(valuationStart.value)>=120)){
     valuationStatus.textContent='Escolha até 120 meses em ordem, terminando até o mês atual.';return;
   }
   try {
     const query=new URLSearchParams();
     for(const [name,value] of [['asset',asset],['account',account],['start',valuationStart.value],['end',valuationEnd.value]]){
       if(value)query.set(name,value);
     }
     const result=await api('/api/workspaces/'+scope+'/investment-history'+(query.size?'?'+query:''));
     if(scope!==workspace||generation!==valuationRequest||!valuation.open)return;
     if(!valuationEnd.options.length)valuationMonths(result.first_position_month,currentFinanceDay().slice(0,7));
     accountFilter.replaceChildren(new Option('Todas as carteiras',''),...result.portfolios.map(item=>new Option(item.name,item.id)));
     accountFilter.value=account;
     assetFilter.replaceChildren(new Option('Todos os ativos',''),...result.assets.map(item=>new Option(item.name,item.id)));
     assetFilter.value=asset;
     const names=new Map(result.assets.map(item=>[String(item.id),item.nickname||item.name]));
     // 1.0089 r19 (P_EVOLUCAO_VAZIA_01): sem cotação de algum ativo, mostra o subtotal com cobertura (parcial) em vez de só —.
     const max=Math.max(1,...result.points.map(point=>point.cents??(point.covered_cents||point.cost_cents||0)));
     for(const point of result.points){
       const month=monthLabel.format(new Date(point.day+'T12:00:00Z'));
       const row=valuationRows.insertRow();
       row.insertCell().textContent=month;
       const value=row.insertCell();
       const item=document.createElement('li');
       const label=document.createElement('span');
       const bar=document.createElement(point.cents===null?'span':'meter');
       const amount=document.createElement('span');
       label.textContent=month.split(' ')[0];
       const partial=point.cents===null&&point.covered_cents!==null&&(point.covered_cents!==0||point.cost_cents!==null);
       if(partial){
         const missingCount=Object.keys(point.missing||{}).length,byCost=point.covered_cents===0&&point.cost_cents!==null;
         const shown=byCost?point.cost_cents:point.covered_cents;
         const note=byCost?' (custo; sem cotação dos ativos)':' (parcial: '+missingCount+' ativo'+(missingCount===1?'':'s')+' sem cotação)';
         signed(shown,value);value.append(note);
         signed(shown,amount);amount.append(byCost?' custo':' *');amount.title=byCost?'Sem cotação dos ativos: mostra o custo das posições.':'Subtotal dos ativos com cotação; '+missingCount+' sem cotação.';
         const meter=document.createElement('meter');meter.max=max;meter.value=Math.max(0,shown);meter.className='portfolio-valuation-partial';meter.setAttribute('aria-label',month+' · '+amount.textContent);item.append(label,meter,amount);chart.append(item);
       }else if(point.cents===null){
         value.textContent='Sem cobertura';
         amount.textContent='—';
       }else{
         signed(point.cents,value);
         signed(point.cents,amount);
         bar.max=max;bar.value=point.cents;
         bar.setAttribute('aria-label',month+' · '+amount.textContent);
       }
       if(!partial){item.append(label,bar,amount);chart.append(item);}
       const detail=row.insertCell();
       const lines=Object.entries(point.quotes).map(([id,quote])=>names.get(id)+' · '+quote.day.split('-').reverse().join('/')+' · '+quote.source);
       for(const [id,reason] of Object.entries(point.missing))lines.push(names.get(id)+' · '+reason);
       if(point.cents===null&&point.covered_cents!==null&&lines.length)
         lines.push('Subtotal com cobertura: '+money.format(point.covered_cents/100));
       if(point.cost_cents!==null&&point.cost_cents!==undefined)lines.push('Custo das posições: '+money.format(point.cost_cents/100));
       if(!lines.length)lines.push(point.covered_cents===null?'Ainda sem posição registrada':'Posição zerada');
       for(const line of lines){const item=document.createElement('div');item.textContent=line;detail.append(item);}
     }
     valuationStatus.textContent=result.points.length?'':'Nenhuma posição registrada para estes filtros.';
   } catch(error) {
     if(scope===workspace&&generation===valuationRequest&&valuation.open)valuationStatus.textContent=error.message;
   }
 }
 byId('portfolio-history-open').addEventListener('click',()=>{
   accountFilter.replaceChildren(new Option('Todas as carteiras',''));
   assetFilter.replaceChildren(new Option('Todos os ativos',''));
   valuationStart.replaceChildren();valuationEnd.replaceChildren();valuation.showModal();loadValuation();
 });
 for(const field of [accountFilter,assetFilter,valuationStart,valuationEnd])field.addEventListener('change',loadValuation);
 valuation.addEventListener('close',()=>valuationRequest++);
 const historyDialog=byId('note-history'), detailDialog=byId('note-detail');
 const manualDialog=byId('manual-note-dialog'), manualForm=byId('manual-note-form');
 const manualStatus=byId('manual-note-status'), resumeForm=byId('manual-note-resume-form');
 const manualAmounts=['fees_cents','expenses_cents','withholding_cents','net_cents'];
 const manualLabels={settlement_day:'Data de liquidação',fees_cents:'Emolumentos',expenses_cents:'Outros custos',withholding_cents:'IRRF cobrado',net_cents:'Líquido da nota'};
 let manualRecord, manualScope, manualConfirmation;
 const manualLines=byId('manual-note-lines'), manualConfirm=byId('manual-note-confirm');
 const manualAdd=byId('manual-note-add');
 const irrfSearch=byId('manual-irrf-search'), irrfFind=byId('manual-irrf-find');
 const irrfMatches=byId('manual-irrf-matches'), irrfResults=byId('manual-irrf-results');
 let irrfQuote=null, irrfGeneration=0;
 function clearIrrfSelection(){
   irrfGeneration++;
   irrfQuote=null;
   irrfMatches.hidden=true;
   irrfResults.replaceChildren();
 }
 irrfResults.onchange=()=>{
   const submit=manualForm.querySelector('.primary');
   submit.textContent='Vincular e salvar';
   submit.disabled=false;
 };
 irrfFind.onclick=async()=>{
   const record=manualRecord,scope=workspace;
   if(!record?.confirmed||!record.note.manual_can_link_irrf)return;
   clearIrrfSelection();
   const generation=irrfGeneration;
   const current=()=>generation===irrfGeneration&&scope===workspace&&record===manualRecord&&manualDialog.open;
   irrfFind.disabled=true;
   manualForm.querySelector('.primary').disabled=true;
   try{
     const cents=MoneyInput.cents(manualForm.elements.withholding_cents.value);
     if(!cents||cents<0)throw Error('Informe o valor cobrado de IRRF.');
     const result=await saveCommand(manualForm,'investment-manual-open',{note_command:JSON.stringify({
       note_id:record.id,withholding_cents:cents
     })});
     if(!current())return;
     const candidates=result.irrf_candidates;
     manualStatus.textContent=candidates.length?'':'Nenhum débito realizado com esse valor na conta e na data da liquidação.';
     if(!candidates.length)return;
     irrfQuote={amount:cents,candidates};
     for(const candidate of candidates){
       const label=document.createElement('label');label.className='check';
       const option=document.createElement('input');
       option.type='radio';option.name='manual_irrf_entry';option.value=String(candidate.id);
       label.append(option,candidate.description+' · '+noteDay(candidate.day)+' · '+money.format(Math.abs(candidate.cents)/100));
       irrfResults.append(label);
     }
     irrfMatches.hidden=false;
     irrfResults.querySelector('input').focus();
   }catch(error){if(current())manualStatus.textContent=error.message;}
   finally{if(record===manualRecord)irrfFind.disabled=false;}
 };
 const manualDayTrade=byId('manual-note-day-trade'), manualDayTradeList=byId('manual-note-day-trade-rows');
 function renderManualDayTrade(rows=[]){
   const grouped=rows.filter(row=>row.day_trade>0);
   manualDayTrade.hidden=!grouped.length;
   manualDayTradeList.replaceChildren(...grouped.map(row=>{
     const item=document.createElement('li');
     const asset=manualAssets.find(a=>a.id===row.asset_id)?.name||'Ativo';
     const side=row.side==='C'?'Compra':'Venda';
     item.textContent=`${asset} · ${side} (linha ${row.line}) · Day trade: ${row.day_trade} · Operação comum: ${row.regular}`;
     return item;
   }));
   manualConfirm.textContent=grouped.length?'Confirmar nota e day trade':'Confirmar nota';
 }

 let manualAssets=[];
 function addManualOperation(op={}){
   const row=document.createElement('div');row.className='purchase-row';
   const asset=document.createElement('select');
   asset.add(new Option('Selecione',''));
   for(const a of manualAssets)asset.add(new Option(a.name,a.id));
   asset.value=op.asset_id==null?'':String(op.asset_id);
   const side=document.createElement('select');
   side.add(new Option('Compra','C'));side.add(new Option('Venda','V'));side.value=op.side||'C';
   const quantity=document.createElement('input');quantity.inputMode='numeric';quantity.value=op.quantity??'';
   const price=document.createElement('input');price.inputMode='decimal';price.value=(op.price??'').replace('.',',');
   for(const [title,control] of [['Ativo',asset],['Operação',side],['Quantidade',quantity],['Preço unitário',price]]){
     const label=document.createElement('label');label.append(title,control);row.append(label);
   }
   const remove=document.createElement('button');remove.type='button';remove.textContent='Remover operação';
   remove.onclick=()=>{row.remove();manualAdd.disabled=false;manualForm.dispatchEvent(new Event('input'));};
   row.append(remove);manualLines.append(row);manualAdd.disabled=manualLines.children.length>=20;
 }
 manualAdd.onclick=()=>{addManualOperation();manualForm.dispatchEvent(new Event('input'));};
 const missingDialog=byId('manual-missing-dialog');
 const missingCheck=byId('manual-missing-confirm');
 const missingConfirm=missingDialog.querySelector('[value=confirm]');
 missingCheck.onchange=()=>{missingConfirm.disabled=!missingCheck.checked;};
 function confirmManualMissing(record){
   const moneyFields=record.financial_conference;
   const labels=record.missing.map(field=>manualLabels[field]);
   const details=['Em branco: '+labels.join(', ')+'.'];
   if(moneyFields.unclassified_cost_cents){
     details.push('A diferença de '+money.format(moneyFields.unclassified_cost_cents/100)+' será registrada como custo a discriminar.');
   }
   if(record.missing.includes('withholding_cents')){
     details.push('O IRRF permanece pendente até você informar a cobrança.');
   }
   byId('manual-missing-title').textContent='Conferir nota manual '+record.note.number;
   byId('manual-missing-fields').textContent=details.join(' ');
   byId('manual-missing-totals').replaceChildren(detailField('Operações brutas',moneyFields.gross_cents),
     detailField('Custos informados',moneyFields.declared_fees_cents),
     detailField('Custos a discriminar',moneyFields.unclassified_cost_cents),
     detailField('Líquido informado',moneyFields.net_cents));
   missingCheck.checked=false;
   missingConfirm.disabled=true;
   missingDialog.returnValue='back';
   return new Promise(resolve=>{
     missingDialog.addEventListener('close',()=>resolve(missingDialog.returnValue==='confirm'&&missingCheck.checked),{once:true});
     missingDialog.showModal();
   });
 }
 manualConfirm.onclick=async()=>{
   if(!manualRecord?.draft||manualScope!==workspace||manualConfirm.hidden)return;
   const record=manualRecord, scope=workspace;
   manualConfirm.disabled=true;
   try{
     const missing=record.missing||[];
     if(missing.length&&!(await confirmManualMissing(record)))return;
     if(scope!==workspace||record!==manualRecord||!manualDialog.open)return;
     const result=await saveCommand(manualForm,'investment-manual-confirm',{note_command:JSON.stringify({
       draft_id:record.id,revision:record.revision,confirm_day_trade:!manualDayTrade.hidden,confirmed_missing:missing
     })});
     if(scope!==workspace||record!==manualRecord)return;
     manualDialog.close();
     await loadNoteHistory();
     await showNoteDetail(result.id);
   }catch(error){manualStatus.textContent=error.message;}
   finally{manualConfirm.disabled=false;}
 };

 async function showManualNote(record=null) {
   const scope=workspace;
   const accounts=await api(`/api/workspaces/${scope}/investment-note-accounts`);
   const portfolio=record?.confirmed?null:await api(`/api/workspaces/${scope}/investments`);
   if(scope!==workspace)return;
   manualAssets=(portfolio?.assets||[]).filter(a=>a.active&&['Ação','ETF','FII','FIAGRO','BDR'].includes(a.kind));
   manualScope=scope;manualRecord=record;manualConfirmation=null;
   manualForm.reset();manualStatus.textContent='';
   const fields=manualForm.elements, note=record?.note||{};
   const editing=Boolean(record?.confirmed);
   clearIrrfSelection();
   irrfFind.disabled=false;
   irrfSearch.hidden=!editing||!record.note.manual_can_link_irrf;
   manualForm.querySelector('.primary').disabled=false;
   manualLines.replaceChildren();manualAdd.disabled=false;
   byId('manual-note-operations').hidden=editing;
   for(const op of note.operations||[])addManualOperation(op);
   renderManualDayTrade(record?.day_trade_rows);
   manualConfirm.hidden=!record?.draft||!record.financial_conference?.valid;
   if(record?.draft&&record.financial_conference&&!record.financial_conference.valid)
     manualStatus.textContent='O líquido não fecha com as operações e os custos informados.';
   fields.account_id.replaceChildren(...accounts.map(a=>new Option(a.name,a.id)));
   for(const name of ['account_id','number','trading_day','fees_cents','expenses_cents']){
     fields[name].disabled=editing||Boolean(record?.draft && ['account_id','number','trading_day'].includes(name));
     fields[name].closest('label').hidden=editing;
   }
   for(const name of ['account_id','number','trading_day','settlement_day',...manualAmounts]){
     if(note[name]!=null)fields[name].value=manualAmounts.includes(name)?(note[name]/100).toFixed(2).replace('.',','):note[name];
   }
   byId('manual-note-title').textContent=editing?'Editar liquidação e IRRF':'Digitar nota';
   manualForm.querySelector('.primary').textContent='Conferir e salvar';
   manualDialog.showModal();
 }
 byId('manual-note-open').onclick=()=>showManualNote().catch(error=>historyStatus.textContent=error.message);
 byId('manual-note-resume').onclick=()=>{resumeForm.reset();resumeForm.querySelector('[role=status]').textContent='';byId('manual-note-resume-dialog').showModal();};
 resumeForm.onsubmit=async event=>{
   event.preventDefault();
   const status=resumeForm.querySelector('[role=status]');
   try{
     const result=await saveCommand(resumeForm,'investment-manual-open',{note_command:JSON.stringify({draft_id:Number(resumeForm.elements.code.value)})});
     if(!result.draft){status.textContent='Rascunho não encontrado.';return;}
     await showManualNote({...result.draft,draft:true});byId('manual-note-resume-dialog').close();
   }catch(error){status.textContent=error.message;}
 };
 manualForm.addEventListener('input',event=>{
   if(irrfResults.contains(event.target))return;
   clearIrrfSelection();
   manualConfirmation=null;manualStatus.textContent='';manualConfirm.hidden=true;renderManualDayTrade();
   const submit=manualForm.querySelector('.primary');
   submit.textContent='Conferir e salvar';
   let positiveIrrf=false;
   if(!irrfSearch.hidden){
     try{positiveIrrf=MoneyInput.cents(manualForm.elements.withholding_cents.value)>0;}catch{}
   }
   submit.disabled=positiveIrrf;
 });
 manualForm.onsubmit=async event=>{
   event.preventDefault();
   if(manualScope!==workspace){manualDialog.close();return;}
   const fields=manualForm.elements, editing=Boolean(manualRecord?.confirmed);
   const submit=manualForm.querySelector('.primary');
   try{
     const values={account_id:Number(fields.account_id.value),number:fields.number.value,trading_day:fields.trading_day.value,settlement_day:fields.settlement_day.value||null};
     for(const name of manualAmounts){
       try { values[name]=MoneyInput.cents(fields[name].value); }
       catch { throw Error('Confira '+manualLabels[name]+'.'); }
     }
     if(!editing)values.operations=[...manualLines.children].map(row=>{
       const [asset,side,quantity,price]=row.querySelectorAll('select,input');
       return {asset_id:Number(asset.value),side:side.value,quantity:Number(quantity.value),price:price.value.trim()};
     });
     const missing=Object.keys(manualLabels).filter(name=>values[name]==null);
     const serialized=JSON.stringify(values);
     if(!editing && missing.length && manualConfirmation!==serialized){
       manualConfirmation=serialized;manualStatus.textContent='Faltam '+missing.map(name=>manualLabels[name]).join(', ')+'.';
       submit.textContent='Salvar com pendências';return;
     }
     const changes={settlement_day:values.settlement_day,net_cents:values.net_cents,withholding_cents:values.withholding_cents};
     if(editing && Object.values(changes).some(v=>v==null))throw Error('Informe a liquidação, o líquido e o IRRF.');
     let existingIrrf;
     if(editing&&manualRecord.note.manual_can_link_irrf&&changes.withholding_cents>0){
       if(changes.settlement_day!==manualRecord.note.settlement_day)
         throw Error('Mantenha a data da liquidação para vincular um débito já registrado.');
       const choice=irrfResults.querySelector('input:checked');
       const candidate=irrfQuote?.amount===changes.withholding_cents&&irrfQuote.candidates.find(item=>String(item.id)===choice?.value);
       if(!candidate)throw Error('Busque e escolha o débito de IRRF no Extrato.');
       existingIrrf={entry_id:candidate.id,revision:candidate.revision};
     }
     if(editing && !existingIrrf && manualConfirmation!==serialized){
       manualConfirmation=serialized;
       const original=manualRecord.note;
       manualStatus.textContent='Confira a alteração. IRRF de '+money.format(original.withholding_cents/100)+' para '+money.format(changes.withholding_cents/100)+'.';
       submit.textContent='Confirmar alteração';return;
     }
     const payload=editing?{note_id:manualRecord.id,changes,revision:manualRecord.note.edit_revision,
       ...(existingIrrf?{existing_irrf:existingIrrf}:{})}:
       {values,confirmed_missing:missing,...(manualRecord?.draft?{draft_id:manualRecord.id,revision:manualRecord.revision}:{})};
     submit.disabled=true;
     const result=await saveCommand(manualForm,editing?'investment-manual-edit':'investment-manual-draft',{note_command:JSON.stringify(payload)});
     if(manualScope!==workspace)return;
     if(editing){manualDialog.close();await showNoteDetail(manualRecord.id,true);if(result?.warnings?.length)alert('Correção salva.\n\n'+result.warnings.join('\n'));}
     else {
       manualRecord={...result,note:values,draft:true};
       renderManualDayTrade(result.day_trade_rows);
       manualConfirm.hidden=!result.financial_conference?.valid;
       for(const name of ['account_id','number','trading_day'])fields[name].disabled=true;
       manualConfirmation=null;submit.textContent='Conferir e salvar';
       manualStatus.textContent='Rascunho '+result.id+' salvo.'+(result.financial_conference&&!result.financial_conference.valid
         ?' O líquido não fecha com as operações e os custos informados.':'');
     }
   }catch(error){manualStatus.textContent=error.message;}
   finally{submit.disabled=false;}
 };
 const mixedDialog=byId('manual-note-daytrade-dialog'), mixedForm=byId('manual-note-daytrade-form');
 const mixedOther=mixedForm.elements.other, mixedSubmit=mixedForm.querySelector('.primary');
 const mixedStatus=byId('manual-note-daytrade-message'), mixedChanges=byId('manual-note-daytrade-changes');
 let mixedContext=null;
 const mixedRequest=(noteId,action,extra={})=>saveCommand(mixedForm,'investment-manual-daytrade',
   {note_command:JSON.stringify({note_id:noteId,action,...extra})});
 async function openMixedDayTrade(noteId){
   const scope=workspace;
   const result=await mixedRequest(noteId,'list');
   if(workspace!==scope||!detailDialog.open)return;
   mixedContext={noteId,scope,associated:result.associated,revision:result.revision,plan:null};
   mixedOther.replaceChildren(...result.notes.map(note=>new Option('Nota '+note.number+' · '+note.broker,note.id)));
   mixedOther.disabled=result.associated;
   mixedChanges.replaceChildren();
   mixedStatus.textContent=result.associated?'As duas notas já estão associadas.':result.notes.length?
     'Confira se as duas notas são da mesma corretora. O sistema associa as quantidades na ordem das execuções.':
     'Nenhuma nota disponível na mesma conta e no mesmo pregão.';
   mixedSubmit.textContent=result.associated?'Desfazer associação':'Conferir distribuição';
   mixedSubmit.disabled=!result.notes.length;
   mixedDialog.showModal();
 }
 mixedOther.onchange=()=>{
   if(!mixedContext)return;
   mixedContext.plan=null;mixedChanges.replaceChildren();mixedStatus.textContent='';
   mixedSubmit.textContent='Conferir distribuição';
 };
 mixedForm.onsubmit=async event=>{
   event.preventDefault();
   const context=mixedContext;
   if(!context||context.scope!==workspace)return;
   const other=Number(mixedOther.value);
   mixedSubmit.disabled=true;mixedOther.disabled=true;
   try{
     if(context.associated||context.plan){
       const options=context.plan?{other_id:other,revision:context.plan.revision}:{revision:context.revision};
       await mixedRequest(context.noteId,context.associated?'undo':'confirm',options);
       if(context!==mixedContext||workspace!==context.scope)return;
       mixedDialog.close();
       await showNoteDetail(context.noteId,true);
       return;
     }
     const plan=await mixedRequest(context.noteId,'preview',{other_id:other});
     if(context!==mixedContext||workspace!==context.scope)return;
     context.plan=plan;
     mixedChanges.replaceChildren(...plan.changes.map(row=>{
       const li=document.createElement('li'),side=row.side==='C'?'Compra':'Venda';
       li.textContent=`Nota ${row.number} · ${row.asset} · ${side}, linha ${row.line} · Day trade: ${row.day_trade} · Operação comum: ${row.regular}`;
       return li;
     }));
     mixedStatus.textContent='Confira a distribuição nas duas notas.';
     mixedSubmit.textContent='Confirmar associação';
   }catch(error){
     mixedStatus.textContent=error.message;
     if(!context.associated){context.plan=null;mixedChanges.replaceChildren();mixedSubmit.textContent='Conferir distribuição';}
   }finally{
     mixedOther.disabled=context.associated;mixedSubmit.disabled=false;
   }
 };
 const historySearch=byId('note-history-search'), historyRows=byId('note-history-rows');
 const historyStatus=byId('note-history-status'), moreNotes=byId('note-history-more');
 const noteHistoryFilters=new Map();
 let historyVersion=0, detailVersion=0, nextPage=null, searchTimer, noteHistoryRequest=null;
 const noteDay=day=>day.split('-').reverse().join('/');
 const balanceDialog=byId('portfolio-balance'), balanceMonth=byId('portfolio-balance-month');
 let balanceGeneration=0;
 async function showBalance(){
   const scope=workspace, generation=++balanceGeneration, rows=byId('portfolio-balance-items');
   const current=()=>balanceDialog.open&&scope===workspace&&generation===balanceGeneration;
   const net=byId('portfolio-balance-net'), message=byId('portfolio-balance-status');
   rows.replaceChildren();net.textContent='';net.classList.remove('negative');byId('portfolio-balance-cutoff').textContent='';
   if(!balanceMonth.value){message.textContent='Escolha o mês do balanço.';return;}
   message.textContent='Consultando…';
   try{
     const r=await api('/api/workspaces/'+scope+'/investment-balance/'+balanceMonth.value);
     if(!current())return;
     byId('portfolio-balance-cutoff').textContent=(r.partial_month?'Apurado até ':'Fechamento em ')+noteDay(r.day);
     for(const [label,value] of [['Saldos positivos em contas',r.cash_assets_cents],[r.estimated_positions?'Posições com valor apurado (inclui estimativas)':'Posições com cotação',r.position_assets_cents],['Saldos devedores',-r.covered_liabilities_cents]]){
       const row=rows.insertRow();row.insertCell().textContent=label;signed(value,row.insertCell());
     }
     net.previousElementSibling.textContent=r.estimated_positions?'Patrimônio líquido com estimativas':'Patrimônio líquido';
     if(r.net_cents===null)net.textContent='A conferir';else signed(r.net_cents,net);
     const issues=Object.entries(r.missing_positions).map(([id,why])=>r.missing_names[id]+' · '+why);
     if(r.estimated_positions)issues.unshift('Inclui '+r.estimated_positions+' posição(ões) de CDB com estimativa bruta contratual.');
     if(!r.cash_covered)issues.push('Sem cobertura completa dos saldos iniciais das contas.');
     message.textContent=issues.join(' · ');
   }catch(error){if(current())message.textContent=error.message;}
 }
 byId('portfolio-balance-open').onclick=()=>{
   balanceMonth.max=currentFinanceDay().slice(0,7);balanceMonth.value=balanceMonth.max;
   balanceDialog.showModal();showBalance();
 };
 balanceMonth.addEventListener('change',showBalance);
 const settleDialog=byId('note-settle'), settleAccount=byId('note-settle-account'), settleButton=byId('note-settle-save');
 const moreMatches=byId('note-settle-more');
 const settleMessage=byId('note-settle-status'), settleOptions=byId('note-settle-options'), matchList=byId('note-settle-matches');
 let settleGeneration=0, settleNote=null, settlePlan=null, balanceToken='', settleScope='',settleRequest=null;
 const settlementLabels={zero:'Líquido zero. Nenhum débito ou crédito é necessário.',planned:'Previsão registrada no Extrato para a data de liquidação.',realized:'Liquidação registrada no Extrato.',changed:'O lançamento vinculado foi alterado. Confira o Extrato.',deleted:'O lançamento vinculado foi excluído. Confira o Extrato.'};
 function settlementChoice(){
   return settleOptions.hidden?'create':matchList.querySelector('input:checked')?.value;
 }
 function updateSettlementButton(){
   const choice=settlementChoice();
   settleButton.disabled=!settlePlan||!!settlePlan.existing||!choice;
   settleButton.textContent=balanceToken?'Confirmar saldo negativo':!settlePlan?.net_cents?'Concluir conferência':choice&&choice!=='create'?'Confirmar vínculo':settlePlan.future?'Confirmar previsão':'Confirmar liquidação';
 }
 async function loadSettlement(accountId,after,notice=''){
   const generation=++settleGeneration, scope=settleScope;
   settleRequest?.abort();
   const request=settleRequest=new AbortController();
   const current=()=>workspace===scope&&generation===settleGeneration&&settleDialog.open;
   const previous=after?settlePlan:null;
   settlePlan=null;balanceToken='';settleButton.disabled=true;settleOptions.disabled=true;moreMatches.disabled=true;
   if(!after){settleOptions.hidden=true;matchList.replaceChildren();}
   settleMessage.textContent='Conferindo liquidação…';
   try{
     const params={note_id:settleNote};
     if(accountId)params.account_id=accountId;if(after)params.after_movement=after;
     const p=await api('/api/workspaces/'+scope+'/investment-notes/settlement-preview',params,request.signal);
     if(!current())return;
     settlePlan=p;
     settleAccount.replaceChildren(...p.accounts.map(a=>new Option(a.name,String(a.id))));
     settleAccount.value=String(p.account_id);settleAccount.disabled=!!p.existing;
     byId('note-settle-name').textContent='Nota '+p.number+' · '+p.broker;
     byId('note-settle-trade').textContent=noteDay(p.trading_day);byId('note-settle-day').textContent=noteDay(p.settlement_day);signed(p.net_cents,byId('note-settle-net'));
     if(p.matches.length&&!p.existing){
       const create=matchList.querySelector('input[value=create]')?.parentElement;
       for(const [value,text] of p.matches.map(m=>[String(m.id),'Vincular a “'+m.description+'”, de '+noteDay(p.settlement_day)])){
         const label=document.createElement('label'),radio=document.createElement('input');
         radio.type='radio';radio.name='note-match';radio.value=value;radio.dataset.revision=p.revision;
         radio.dataset.after=String(p.after_movement||0);label.append(radio,' '+text);matchList.insertBefore(label,create||null);
       }
       if(!create){
         const label=document.createElement('label'),radio=document.createElement('input');
         radio.type='radio';radio.name='note-match';radio.value='create';
         label.append(radio,' É outra operação. Criar lançamento separado.');matchList.append(label);
       }
       settleOptions.hidden=false;
     }
     if(p.existing){settleOptions.hidden=true;matchList.replaceChildren();}
     settleOptions.disabled=false;
     moreMatches.hidden=!p.more_matches;
     moreMatches.disabled=!p.more_matches;
     settleMessage.textContent=notice||(p.existing?settlementLabels[p.existing.state]:!p.net_cents?settlementLabels.zero:p.matches.length?'Escolha como tratar o lançamento encontrado.':p.future?'O valor ficará previsto até a confirmação da realização no Extrato.':(p.net_cents<0?'Débito':'Crédito')+' em '+settleAccount.selectedOptions[0].text+' em '+noteDay(p.settlement_day)+'.');
     updateSettlementButton();
   }catch(error){
     if(!current())return;
     if(previous){settlePlan=previous;settleOptions.disabled=false;moreMatches.disabled=false;updateSettlementButton();}
     else {settleOptions.hidden=true;settleAccount.disabled=false;moreMatches.hidden=true;}
     settleMessage.textContent=error.message;
   }finally{
     if(settleRequest===request)settleRequest=null;
   }
 }
 function openSettlement(id){
   settleScope=workspace;settleNote=id;settleAccount.replaceChildren();settleAccount.disabled=false;
   for(const field of ['name','trade','day','net'])byId('note-settle-'+field).textContent='';
   settleDialog.showModal();loadSettlement();
 }
 settleAccount.onchange=()=>loadSettlement(Number(settleAccount.value));
 matchList.onchange=()=>{balanceToken='';updateSettlementButton();};
 moreMatches.onclick=()=>{
   if(settlePlan?.more_matches)void loadSettlement(settlePlan.account_id,settlePlan.next_after_movement);
 };
 settleButton.onclick=async()=>{
   const p=settlePlan, choice=settlementChoice(), generation=settleGeneration, scope=settleScope;
   if(!p||!choice||settleButton.disabled||scope!==workspace)return;
   const current=()=>workspace===scope&&generation===settleGeneration&&settleDialog.open;
   const data={note_id:p.note_id,account_id:p.account_id,revision:p.revision,choice:choice==='create'?'create':'link'};
   const selected=matchList.querySelector('input:checked');
   const after=data.choice==='link'?Number(selected.dataset.after):p.after_movement;
   if(after)data.after_movement=after;
   if(data.choice==='link'){data.movement_id=Number(choice);data.revision=selected.dataset.revision;}
   if(balanceToken)data.balance_confirmation=balanceToken;
   settleButton.disabled=true;settleAccount.disabled=true;settleOptions.disabled=true;moreMatches.disabled=true;
   try{
     await api('/api/workspaces/'+scope+'/investment-notes/settlement',data);
     if(current()){
       const i=noteSelector.selectedIndex,n=noteBatch?.notes[i];
       if(n?.savedId===p.note_id&&typeof lotContinue==='function'&&lotContinue(noteBatch,i)){settleDialog.close();return;}
       await loadSettlement(p.account_id);
     }
   }catch(error){
     if(current()){
       if(error.balanceConfirmation){
         balanceToken=error.balanceConfirmation;updateSettlementButton();settleMessage.textContent=error.message;
       }else await loadSettlement(p.account_id,undefined,error.message);
     }
   }finally{if(current()){settleOptions.disabled=false;settleAccount.disabled=!!settlePlan?.existing;moreMatches.disabled=!settlePlan?.more_matches;}}
 };
 settleDialog.addEventListener('close',()=>{
   if(settleDialog.open)return;
   settleGeneration++;settleOptions.disabled=false;settleRequest?.abort();
 });
 const correctionDialog=byId('note-correction-dialog'), correctionForm=byId('note-correction-form');
 const correctionStatus=byId('note-correction-status'), correctionSubmit=byId('note-correction-submit');
 const correctionImpact=document.createElement('section');correctionImpact.className='note-correction-impact';correctionImpact.hidden=true;
 correctionImpact.innerHTML='<strong>Efeito em outras notas do mesmo pregão</strong><div id="note-correction-impact-items"></div>';
 byId('note-correction-entries').after(correctionImpact);
 const correctionAmbiguity=document.createElement('label');correctionAmbiguity.className='note-check';correctionAmbiguity.hidden=true;
 correctionAmbiguity.innerHTML='<input type="checkbox" id="note-correction-impact-confirm"> Confirmo a distribuição parcial entre execuções.';
 correctionForm.prepend(correctionAmbiguity);
 let correctionPlan=null, correctionBusy=false, correctionBalance='', correctionGeneration=0;
 const correctionEndpoint=(owner,suffix='')=>'/api/workspaces/'+owner+'/investment-notes/correction'+suffix;
 const correctionLabels={exclude:'Excluir do Extrato','cancel-forecast':'Cancelar previsão',
   reverse:'Estornar no Extrato','already-excluded':'Já excluído','keep-linked':'Manter lançamento preexistente'};
 byId('note-correction-back').onclick=()=>correctionDialog.close();
 correctionDialog.oncancel=e=>{if(correctionBusy)e.preventDefault()};
 correctionDialog.addEventListener('close',()=>{if(!correctionDialog.open)correctionGeneration++;});
 detailDialog.addEventListener('close',()=>{
   if(correctionDialog.open&&!correctionBusy)correctionDialog.close();
 });
 async function openNoteCorrection(id,number,action,update=false){
   const owner=workspace, generation=++correctionGeneration;
   const current=()=>owner===workspace&&generation===correctionGeneration&&correctionDialog.open;
   correctionPlan=null;correctionBalance='';correctionSubmit.disabled=true;
   if(!update){correctionForm.reset();byId('note-correction-linked').hidden=true;}
   const include_linked=correctionForm.elements.includeLinked.checked;
   const verb=action==='delete'?'Excluir':'Estornar';
   byId('note-correction-title').textContent=verb+' nota '+number;
   byId('note-correction-description').textContent='';
   byId('note-correction-entries').replaceChildren();
   byId('note-correction-impact-items').replaceChildren();correctionImpact.hidden=true;
   correctionAmbiguity.hidden=true;byId('note-correction-impact-confirm').checked=false;
   byId('note-correction-reconciled').hidden=true;
   correctionStatus.textContent='Conferindo lançamentos…';
   correctionSubmit.textContent='Confirmar '+(action==='delete'?'exclusão':'estorno');
   if(!update)correctionDialog.showModal();
   correctionForm.elements.includeLinked.disabled=true;
   try{
     const plan=await api(correctionEndpoint(owner,'-preview'),{note_id:id,action,include_linked});
     if(!current())return;
     correctionPlan={owner,plan};
     const description=action==='delete'
       ?'Retira a nota e suas operações da carteira e permite importar novamente.'
       :'Preserva a nota no histórico, retira suas operações dos cálculos da carteira e compensa no Extrato os valores realizados em '+noteDay(plan.day)+'.';
     byId('note-correction-description').textContent=description+' Operações na nota · '+plan.trade_count+'.';
     for(const entry of plan.entries){
       const item=document.createElement('li');
       const amount=document.createElement('strong');
       const cents=entry.effect==='reverse'?(entry.cents>0?-1:1)*entry.remaining_cents:entry.cents;
       signed(cents,amount);
       item.append(correctionLabels[entry.effect]+' · '+entry.label+' · '+entry.account+' · ',amount);
       byId('note-correction-entries').append(item);
     }
     const impact=plan.daytrade_impact;
     if(impact?.changes.length){
       correctionImpact.hidden=false;
       for(const change of impact.changes){
         const item=document.createElement('p');
         item.textContent='Nota '+change.number+' · '+change.ticker+' · Day trade: '+change.from_day_trade+' → '+change.to_day_trade+' unidades';
         byId('note-correction-impact-items').append(item);
       }
       correctionAmbiguity.hidden=!impact.pending_confirmation;
     }
     byId('note-correction-linked').hidden=!plan.entries.some(entry=>entry.preexisting&&entry.effect!=='already-excluded');
     byId('note-correction-reconciled').hidden=!plan.entries.some(entry=>entry.effect==='exclude'&&entry.state===3);
     correctionStatus.textContent=plan.entries.length?'':'A nota não tem lançamento vinculado.';
     correctionSubmit.disabled=false;
     if(!update)correctionForm.elements.reason.focus();
   }catch(error){
     if(current())correctionStatus.textContent=error.message;
   }finally{if(current())correctionForm.elements.includeLinked.disabled=false;}
 }
 correctionForm.elements.includeLinked.onchange=()=>{
   const plan=correctionPlan?.plan;
   if(plan)openNoteCorrection(plan.note_id,plan.number,plan.action,true);
 };
 correctionForm.addEventListener('input',()=>{
   if(!correctionBalance)return;
   correctionBalance='';
   correctionStatus.textContent='';
   correctionSubmit.textContent='Confirmar';
 });
 correctionForm.onsubmit=async event=>{
   event.preventDefault();
   if(!correctionPlan||correctionBusy)return;
   const {owner,plan}=correctionPlan;
   if(owner!==workspace)return;
   if(!byId('note-correction-reconciled').hidden&&!correctionForm.elements.reconciled.checked){
     correctionStatus.textContent='Confirme o desfazimento da conciliação.';
     return;
   }
   if(!correctionAmbiguity.hidden&&!byId('note-correction-impact-confirm').checked){
     correctionStatus.textContent='Confirme a distribuição parcial entre execuções.';return;
   }
   correctionBusy=true;correctionSubmit.disabled=true;byId('note-correction-back').disabled=true;
   try{
     await api(correctionEndpoint(owner),{note_id:plan.note_id,action:plan.action,revision:plan.revision,
       reason:correctionForm.elements.reason.value.trim(),confirm_reconciled:correctionForm.elements.reconciled.checked,
       include_linked:correctionForm.elements.includeLinked.checked,
       ...(plan.daytrade_impact?.changes.length?{daytrade_revision:plan.daytrade_impact.revision,confirm_daytrade_ambiguity:!correctionAmbiguity.hidden&&byId('note-correction-impact-confirm').checked}:{}),
       ...(correctionBalance?{balance_confirmation:correctionBalance}:{})});
     if(owner!==workspace)return;
     correctionDialog.close();
     homeDirty=true;
     if(plan.action==='reverse'){
       byId('note-correction-state').textContent='Nota estornada em '+noteDay(plan.day)+'. Confira os lançamentos no Extrato.';
       byId('note-correction-state').hidden=false;
       byId('note-correction-actions').hidden=true;
       byId('note-settle-open').hidden=true;
       const button=historyRows.querySelector('button[data-note-id="'+plan.note_id+'"]');
       if(button)button.textContent='Ver nota estornada';
     }else{
       historyRows.querySelector('button[data-note-id="'+plan.note_id+'"]')?.closest('tr').remove();
       const returnButton=detailDialog.querySelector('[data-note-back]');
       if(returnButton)returnButton.click();
       else {detailDialog.close();await loadNoteHistory();}
       historyStatus.textContent='Nota '+plan.number+' excluída.';
     }
   }catch(error){
     if(owner===workspace){
       correctionStatus.textContent=error.message;
       if(error.balanceConfirmation){
         correctionBalance=error.balanceConfirmation;
         correctionSubmit.textContent='Confirmar saldo negativo';
       }
     }
   }finally{
     correctionBusy=false;correctionSubmit.disabled=false;byId('note-correction-back').disabled=false;
   }
 };
 function detailField(label,value){
   const field=elNote('div'), data=elNote('dd');
   field.append(elNote('dt',label),data);
   if(typeof value==='number')signed(value||0,data);
   else data.textContent=value;
   return field;
 }
 function renderNoteExecutions(note){
   const groups=note.trade_groups??{regular:note.trades,day_trade:[]};
   const assets=new Map();
   const points=new Intl.NumberFormat('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:4});
   const container=byId('note-detail-groups');
   container.replaceChildren();
   for(const [kind,trades] of Object.entries(groups)){
     for(const trade of trades){
       const future=trade.market==='futuros';
       const name=[trade.security,trade.option_month].filter(Boolean).join(' · ');
       const key=JSON.stringify([name,trade.futures_expiry??null]);
       if(!assets.has(key)){
         const article=elNote('article'), heading=elNote('h3',name);
         article.className='note-detail-asset';
         if(future)heading.append(elNote('small','Day trade · Vencimento '+noteDay(trade.futures_expiry)));
         article.append(heading);container.append(article);assets.set(key,article);
       }
       const buy=trade.side==='C', row=elNote('div'), fields=elNote('dl');
       row.className='note-detail-execution';fields.className='note-detail-fields';
       row.append(elNote('h4',(buy?'Compra':'Venda')+(!future&&kind==='day_trade'?' · Day trade':'')),fields);
       fields.append(detailField(future?'Contratos':'Quantidade',trade.quantity.toLocaleString('pt-BR')));
       if(future){
         fields.append(detailField('Preço em pontos',points.format(Number(trade.unit_price))),
           detailField('Ajuste',trade.futures_adjustment_cents),detailField('Taxa operacional',-trade.fee_cents));
       }else{
         if(trade.unit_price!=null)fields.append(detailField('Preço',noteUnitPrice.format(Number(trade.unit_price))));
         fields.append(detailField('Valor bruto',(buy?-1:1)*trade.gross_cents));
         if(trade.fee_cents!=null)fields.append(detailField('Taxas rateadas',-trade.fee_cents));
       }
       assets.get(key).append(row);
     }
   }
 }
 const attachmentDialog=byId('note-attachment-dialog'),attachmentForm=byId('note-attachment-form');
 const attachmentButton=attachmentForm.querySelector('.primary'), attachmentResult=byId('note-attachment-result');
 let attachmentContext=null;
 attachmentDialog.addEventListener('close',()=>{
   if(attachmentDialog.open)return;
   attachmentContext=null;
   if(detailDialog.open)byId('note-correction-actions').querySelector('summary').focus();
 });
 function attachmentCurrent(context){
   return attachmentContext===context&&attachmentDialog.open&&context.scope===workspace&&context.version===detailVersion;
 }
 async function openNoteAttachment(id,note,scope,version){
   const context={id,scope,version};
   attachmentContext=context;
   attachmentForm.reset();
   attachmentForm.querySelector('.form-error').hidden=true;
   attachmentButton.disabled=true;
   byId('note-attachment-context').textContent='Nota '+note.number+' · Pregão de '+noteDay(note.trading_day)+'. Se o arquivo tiver outras notas, apenas as folhas desta nota serão anexadas.';
   const hint=byId('note-attachment-hint');
   hint.textContent='Consultando a liquidação.';
   byId('note-correction-actions').open=false;
   attachmentDialog.showModal();
   try{
     const plan=await api('/api/workspaces/'+scope+'/investment-notes/settlement-preview',{note_id:id});
     if(!attachmentCurrent(context))return;
     const state=plan.existing?.state;
     if(state==='planned'||state==='realized'){
       attachmentButton.disabled=false;
       hint.textContent=state==='planned'
         ?'Até 2 MB. Como a liquidação está prevista, o PDF ficará guardado até a realização.'
         :'Até 2 MB. O PDF ficará disponível no lançamento do Extrato.';
     }else hint.textContent='Confira e vincule a liquidação da nota pelo Histórico antes de anexar.';
   }catch(error){if(attachmentCurrent(context))hint.textContent=error.message;}
 }
 bindSubmit(attachmentForm,async()=>{
   const context=attachmentContext,file=attachmentForm.elements.file.files[0];
   if(!context||!attachmentCurrent(context)||!file)return;
   if(!/\.pdf$/i.test(file.name)||file.size===0||file.size>2*1024*1024)
     throw new Error('Selecione um PDF de até 2 MB.');
   const {content}=await encodeReceipt(file);
   const source={note_id:context.id,content};
   while(attachmentCurrent(context)){
     try{
       const result=await api('/api/workspaces/'+context.scope+'/investment-notes/attachment',source);
       if(!attachmentCurrent(context))return;
       attachmentResult.textContent=result.pdf_status==='pending'
         ?'PDF guardado para anexar quando a liquidação for realizada.':'PDF anexado ao lançamento do Extrato.';
       attachmentResult.hidden=false;
       attachmentDialog.close();
       return;
     }catch(error){
       if(!attachmentCurrent(context))return;
       if(error.field!=='pdf_password')throw error;
       const password=await askNotePassword(file,error.code==='pdf_password_invalid'?'Senha incorreta. Tente novamente.':'');
       if(!attachmentCurrent(context)||password===null)return;
       source.pdf_password=password;
     }
   }
 });
 async function showNoteDetail(id,refresh=false){
   const scope=workspace, version=++detailVersion;
   try{
     const note=await api('/api/workspaces/'+scope+'/investment-notes/'+id);
     if(scope!==workspace||version!==detailVersion||(!historyDialog.open&&!(refresh&&detailDialog.open)))return;
     byId('note-detail-title').textContent='Nota '+note.number+' · '+note.broker;
     byId('note-detail-context').replaceChildren(
       detailField('Conta',note.account),detailField('Pregão',noteDay(note.trading_day)),
       detailField('Liquidação da nota',noteDay(note.settlement_day)),detailField('Líquido da nota',note.net_cents)
     );
     if(note.divergence){
       const gap=detailField('Diferença registrada (impresso − calculado)',note.divergence.difference_cents);
       gap.title='Na importação valeu o líquido impresso na nota. Calculado: '+money.format(note.divergence.calculated_net_cents/100)+'. Ajuste as taxas ou operações, se necessário.';
       byId('note-detail-context').append(gap);
       if(!note.reversed_day){
         const adjust=document.createElement('button');adjust.type='button';adjust.id='note-divergence-adjust';
         const cents=-note.divergence.difference_cents;
         adjust.textContent='Ajustar diferença na corretagem';
         adjust.title='A corretagem da nota passa a '+(cents>=0?'somar ':'descontar ')+money.format(Math.abs(cents)/100)+'. O líquido impresso e o lançamento no Extrato não mudam.';
         adjust.onclick=async()=>{
           if(!confirm(adjust.title+' Confirmar o ajuste?'))return;
           adjust.disabled=true;
           try{
             await api('/api/workspaces/'+scope+'/note-divergence-adjust',{note:String(id),request_key:crypto.randomUUID()});
             homeDirty=true;historyStatus.textContent='Diferença lançada na corretagem da nota '+note.number+'.';
             showNoteDetail(id,true);
           }catch(error){historyStatus.textContent=error.message;adjust.disabled=false;}
         };
         gap.append(adjust);
       }
     }
     byId('note-manual-irrf-linked').hidden=!note.external_irrf_linked;
     const missing=byId('note-manual-missing');
     missing.hidden=!note.manual_missing?.length;
     missing.textContent=missing.hidden?'':'Dados em aberto: '+note.manual_missing.map(field=>manualLabels[field]).join(', ')+'.'
       +(note.manual_unclassified_cost_cents?' Custos a discriminar: '+money.format(note.manual_unclassified_cost_cents/100)+'.':'');
     renderNoteExecutions(note);
     byId('manual-note-daytrade-open').onclick=()=>openMixedDayTrade(id).catch(error=>historyStatus.textContent=error.message);
     const noteEdit=byId('note-edit-open');
     noteEdit.hidden=Boolean(note.reversed_day)||!window.terakronOpenNoteEdit;
     noteEdit.onclick=()=>window.terakronOpenNoteEdit(id,async()=>{homeDirty=true;await showNoteDetail(id,true);});
     byId('manual-note-edit').onclick=async()=>{
       try {
         const latest=await api('/api/workspaces/'+scope+'/investment-notes/'+id);
         if(scope===workspace && version===detailVersion && detailDialog.open)
           await showManualNote({id,note:latest,confirmed:true});
       } catch(error) { historyStatus.textContent=error.message; }
     };
     attachmentResult.hidden=true;
     const attach=byId('note-attachment-open');
     attach.hidden=!!note.reversed_day||!['XP','BTG Pactual'].includes(note.broker);
     attach.onclick=()=>openNoteAttachment(id,note,scope,version);
     byId('note-settle-open').onclick=()=>openSettlement(id);
     byId('note-settle-open').hidden=!!note.reversed_day;
     byId('note-correction-actions').open=false;
     byId('note-correction-actions').hidden=!!note.reversed_day;
     byId('note-correction-state').hidden=!note.reversed_day;
     byId('note-correction-state').textContent=note.reversed_day?'Nota estornada em '+noteDay(note.reversed_day)+'.':'';
     for(const [button,action] of [['note-reverse-open','reverse'],['note-delete-open','delete']]){
       byId(button).onclick=()=>{
         byId('note-correction-actions').open=false;
         openNoteCorrection(id,note.number,action);
       };
     }
     if(!refresh)detailDialog.showModal();
   }catch(error){if(scope===workspace&&version===detailVersion)historyStatus.textContent=error.message;}
 }
 async function loadNoteHistory(append=false){
   const scope=workspace, version=++historyVersion;
   noteHistoryRequest?.abort();
   const request=noteHistoryRequest=new AbortController();
   const query=new URLSearchParams({q:historySearch.value.trim()});
   for(const field of noteHistoryFilters.values()){
     const value=field.value.trim();
     if(value)query.set(field.dataset.noteHistoryFilter,value);
   }
   if(append&&nextPage)query.set('before',nextPage);
   else {historyRows.replaceChildren();nextPage=null;}
   historyStatus.textContent='Buscando notas…';moreNotes.hidden=true;
   try{
     const result=await api('/api/workspaces/'+scope+'/investment-notes?'+query,undefined,request.signal);
     if(scope!==workspace||version!==historyVersion||!historyDialog.open)return;
     for(const note of result.rows){
       const row=historyRows.insertRow();
       for(const value of [note.number,note.broker,noteDay(note.trading_day)])row.insertCell().textContent=value;
       row.insertCell().textContent=note.settlement_day?noteDay(note.settlement_day):'—';
       signed(note.net_cents,row.insertCell());
       const open=document.createElement('button');
       open.type='button';open.textContent=note.reversed?'Ver nota estornada':'Ver nota';open.setAttribute('aria-label','Ver nota '+note.number);
       open.dataset.noteId=note.id;
       open.addEventListener('click',()=>showNoteDetail(note.id));row.insertCell().append(open);
     }
     nextPage=result.next;
     historyStatus.textContent=historyRows.rows.length?'':'Nenhuma nota encontrada.';
   }catch(error){if(scope===workspace&&version===historyVersion&&historyDialog.open&&!request.signal.aborted)historyStatus.textContent=error.message;}
   finally{
     if(noteHistoryRequest===request)noteHistoryRequest=null;
     if(version===historyVersion)moreNotes.hidden=!nextPage;
   }
 }
 byId('note-history-open').addEventListener('click',()=>{
   detailVersion++;
   historySearch.value='';
   for(const field of noteHistoryFilters.values()){field.value='';field.hidden=true;}
   historyDialog.showModal();loadNoteHistory();
 });
 function queueNoteHistory(){
   historyVersion++;detailVersion++;clearTimeout(searchTimer);nextPage=null;
   noteHistoryRequest?.abort();
   historyRows.replaceChildren();moreNotes.hidden=true;
   searchTimer=setTimeout(loadNoteHistory,150);
 }
 historySearch.addEventListener('input',queueNoteHistory);
 historyDialog.addEventListener('terakron:note-history-filter',event=>{
   const field=event.detail;
   noteHistoryFilters.set(field.dataset.noteHistoryFilter,field);
   queueNoteHistory();
 });
 moreNotes.addEventListener('click',()=>loadNoteHistory(true));
 historyDialog.addEventListener('close',()=>{
   if(historyDialog.open)return;
   historyVersion++;detailVersion++;clearTimeout(searchTimer);historyRows.replaceChildren();
   noteHistoryRequest?.abort();
 });
 const noteDialog=byId('portfolio-note'), noteForm=byId('portfolio-note-form');
 const noteAccount=noteForm.elements.account_id, noteFile=noteForm.elements.document;
 const noteReview=byId('portfolio-note-review'), noteConfirm=byId('portfolio-note-confirm');
 const notePreview=byId('portfolio-note-preview'), noteStatus=byId('portfolio-note-status');
 const noteSelector=byId('portfolio-note-select'), noteSkip=byId('portfolio-note-skip');
 const notePasswordDialog=byId('note-password-dialog'), notePassword=byId('note-password');
 const noteAiAssist=byId('note-ai-assist'), noteAiConfirm=byId('note-ai-confirm');
 let noteDraft, noteRequest=0, noteCatalogRequest=0, noteBatch=null;
 function clearNote(){
   if(typeof receiptReview!=='undefined'){receiptReview=null;receiptReturn.hidden=true;}
   noteRequest++;
   noteDaytradeButton.hidden=true;noteDaytradePlan=null;
   if(noteDaytradeDialog.open)noteDaytradeDialog.close();
   noteQuestionsButton.hidden=true;noteQuestionsPlan=null;
   if(noteQuestionsDialog.open)noteQuestionsDialog.close();
   if(notePasswordDialog.open)notePasswordDialog.close();
   noteBatch=null;
   byId('note-receipt').hidden=true;
   noteSelector.disabled=noteSkip.disabled=false;
   byId('portfolio-note-select-label').hidden=true;
   noteSelector.replaceChildren();
   notePreview.querySelector('.portfolio-note-navigation').hidden=false;
   noteSkip.hidden=true;
   resetNoteDetails();
   noteReview.disabled=noteAccount.options.length<2;
 }
 function resetNoteDetails(){
   noteDraft=null;
   byId('note-trade-editor').hidden=true;
   noteQuestionsButton.hidden=true;
   noteAiAssist.hidden=true;
   byId('note-ai-confirm-label').hidden=true;
   byId('note-registered').textContent='';
   byId('note-attach-label').hidden=true;
   byId('note-day-trade-split').hidden=true;
   notePreview.hidden=true;
   byId('portfolio-note-groups').replaceChildren();
   byId('portfolio-note-facts').replaceChildren();
   byId('portfolio-note-totals').replaceChildren();
   byId('portfolio-note-operations').textContent='';
   noteStatus.textContent='';
   noteConfirm.textContent='Importar nota';
   noteConfirm.disabled=true;
 }
 function showSelectedNote(){
   resetNoteDetails();
   const result=noteBatch?.notes[Number(noteSelector.value)];
   if(!result)return;
   if(!result.previous_note&&!result.savedMessage&&result.review?.pending?.length)noteQuestionsButton.hidden=false;
   byId('note-attach-label').hidden=Boolean(result.error||result.duplicateOf||result.previous_note||result.savedMessage||!result.reported_net_cents);
   byId('note-attach-pdf').checked=!!result.attachPdf;
   if(result.error){
     noteAiAssist.hidden=!result.ai_available;
     noteQuestionsButton.hidden=false;
     notePreview.querySelector('.portfolio-note-layout').hidden=true;
     byId('portfolio-note-operations').textContent='Nota '+result.number+' · Pregão em '+noteDay(result.trading_day);
     notePreview.hidden=false;
     noteStatus.textContent=result.error;return;
   }
   const otherAccount=result.previous_note?.match==='other_account';
   notePreview.querySelector('.portfolio-note-layout').hidden=otherAccount;
   if(otherAccount) notePreview.hidden=false;
   else if(result.saved_note) renderSavedNote(result.saved_note);
   else {
     renderNote(result);
     renderConference(result);
     renderNoteTradeEditor(result);
   }
   noteConfirm.textContent='Importar nota '+(noteSelector.selectedIndex+1)+'/'+noteBatch.notes.length;
   if(result.duplicateOf){
     noteConfirm.textContent='Nota repetida no lote';noteConfirm.disabled=true;
     noteStatus.textContent='Confira esta nota no arquivo '+result.duplicateOf+'.';return;
   }
   const previous=result.previous_note?.match;
   if(result.savedMessage||previous){
     noteStatus.textContent=result.savedMessage||(previous==='other_account'
       ? 'Esta nota já foi confirmada em outra conta de investimento.'
       : 'Esta nota já está cadastrada nesta conta.');
     showRegisteredNotice(result);
     if(previous==='same_pdf'&&result.tracking_pending&&!result.savedMessage&&!result.ai_repair){
       noteDraft={account_id:noteBatch.account_id,review_day_trades:true,conference:result.review.choices,signature:result.signature,note_index:result.note_index,link_tracking:true};
       noteConfirm.textContent='Vincular ativos à carteira';noteConfirm.disabled=false;
       noteStatus.textContent='Já importada. É possível vincular os tickers à nota existente.';
     }else {
       noteConfirm.disabled=true;
       noteConfirm.textContent='Nota já importada';
     }
     return;
   }
   noteDraft={account_id:noteBatch.account_id,review_day_trades:true,note_index:result.note_index,signature:result.signature,conference:result.review.choices,cash_account_id:result.cash_account_id};
   if(result.ai_repair){
     noteDraft.ai_repair=result.ai_repair;
     byId('note-ai-confirm-label').hidden=false;
     noteAiConfirm.checked=result.review.choices.confirm_ai_reading===true;
     if(!noteAiConfirm.checked){
       noteConfirm.disabled=true;
       if(!result.review.pending.length&&!result.difference_cents&&result.review.deduct!==null&&result.review.post_irrf!==null)
         noteStatus.textContent='Confira as linhas reunidas pela IA antes de importar.';
     }
     byId('note-extra-label').hidden=true;
   }
   setNoteAttachment();
   if(!noteConfirm.disabled)noteStatus.textContent+=' Ao confirmar, o líquido será lançado em '+result.cash_account_name+' em '+noteDay(result.settlement_day)+'. Se houver correspondência, você poderá vinculá-la.';
 }
 function showCurrentNoteStatus(){
   const current=noteBatch?.notes[noteSelector.selectedIndex];
   const message=noteStatus.textContent;
   const target=byId('note-action-status');
   const redundant=byId('note-registered').textContent &&
       (message==='Esta nota já está cadastrada nesta conta.' || message==='Esta nota já foi confirmada em outra conta de investimento.');
   target.textContent=current && message && !redundant ? 'Nota '+current.number+' · '+message : '';
 }
 new MutationObserver(showCurrentNoteStatus).observe(noteStatus,{childList:true,characterData:true,subtree:true});
 function setNoteAttachment(){
   const current=noteBatch?.notes[noteSelector.selectedIndex];
   if(!current||!noteDraft||noteDraft.link_tracking)return;
   current.attachPdf=byId('note-attach-pdf').checked;
   noteDraft.attach_note=current.attachPdf;
   if(current.attachPdf)noteDraft.note_filename=current.document.file.name.slice(-120)||'nota-corretagem.pdf';
   else delete noteDraft.note_filename;
 }
 byId('note-attach-pdf').onchange=setNoteAttachment;
 noteSelector.addEventListener('change',showSelectedNote);
 noteSkip.addEventListener('click',()=>{
   if(noteBatch)noteBatch.notes[noteSelector.selectedIndex].skipped=true;
   advanceBatch();
 });
 function fillTradeRows(rows,trades){
   for(const trade of trades){
     const row=rows.insertRow();
     const asset=trade.option_month?trade.security+' · '+trade.option_month:trade.security;
     for(const value of [asset,trade.side==='C'?'Compra':'Venda',trade.quantity.toLocaleString('pt-BR')])
       row.insertCell().textContent=value;
     signed((trade.side==='C'?-1:1)*trade.gross_cents,row.insertCell());
     signed(-trade.fee_cents,row.insertCell());
     row.cells[3].classList.add('numeric');
     row.cells[4].classList.add('numeric');
   }
 }
 function showTradeGroups(groups,rows,container){
   container.replaceChildren();
   rows.closest('.table-wrap').hidden=Boolean(groups);
   if(!groups)return false;
   for(const [key,title] of [['day_trade','Day trade'],['regular','Operações normais']]){
     if(!groups[key].length)continue;
     const heading=document.createElement('h3'),wrap=document.createElement('div'),table=document.createElement('table');
     heading.textContent=title;wrap.className='table-wrap';table.setAttribute('aria-label',title);
     const header=table.createTHead().insertRow();
     for(const name of ['Ativo','Operação','Quantidade','Valor bruto','Taxas rateadas']){
       const cell=document.createElement('th');cell.scope='col';cell.textContent=name;header.append(cell);
     }
     fillTradeRows(table.createTBody(),groups[key]);wrap.append(table);container.append(heading,wrap);
   }
   return true;
 }
 const noteUnitPrice=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',minimumFractionDigits:2,maximumFractionDigits:4});
 function renderNoteAssets(result){
   const assets=new Map();
   const groups=result.trade_groups??{regular:result.trades,day_trade:[]};
   for(const [kind,trades] of Object.entries(groups)){
     for(const trade of trades){
       const name=trade.option_month?trade.security+' · '+trade.option_month:trade.security;
       if(!assets.has(name))assets.set(name,{regular:[],day_trade:[]});
       assets.get(name)[kind].push(trade);
     }
   }
   const container=byId('portfolio-note-groups');
   for(const [name,trades] of assets){
     const card=document.createElement('article'),heading=document.createElement('h3');
     card.className='portfolio-note-asset';
     heading.textContent=name;card.append(heading);
     for(const [kind,title] of [['regular','Operações normais'],['day_trade','Day trade']]){
       if(!trades[kind].length)continue;
       const part=document.createElement('section'),label=document.createElement('h4');
       const wrap=document.createElement('div'),table=document.createElement('table');
       label.textContent=title;wrap.className='table-wrap';
       table.setAttribute('aria-label',title+' de '+name);
       const header=table.createTHead().insertRow();
       for(const text of ['Operação','Quantidade','Preço unitário','Valor bruto','Taxas rateadas']){
         const column=document.createElement('th');column.scope='col';column.textContent=text;header.append(column);
       }
       const rows=table.createTBody();
       for(const trade of trades[kind]){
         const row=rows.insertRow();
         for(const value of [trade.side==='C'?'Compra':'Venda',trade.quantity.toLocaleString('pt-BR'),noteUnitPrice.format(Number(trade.unit_price))])
           row.insertCell().textContent=value;
         signed((trade.side==='C'?-1:1)*trade.gross_cents,row.insertCell());
         signed(-trade.fee_cents,row.insertCell());
         row.cells[3].classList.add('numeric');row.cells[4].classList.add('numeric');
       }
       wrap.append(table);part.append(label,wrap);card.append(part);
     }
     container.append(card);
   }
 }
 function elNote(tag,text){
   const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e;
 }
 function reviewTable(names,rows){
   const wrap=elNote('div'),table=elNote('table'),head=table.createTHead().insertRow();wrap.className='table-wrap';
   for(const name of names){const th=elNote('th',name);th.scope='col';head.append(th);}
   const body=table.createTBody();
   for(const row of rows){const tr=body.insertRow();for(const val of row){const td=tr.insertCell();if(typeof val==='number')signed(val,td);else td.textContent=val;}}
   wrap.append(table);return wrap;
 }
 function renderReviewedAssets(n){
   const container=byId('portfolio-note-groups'),groups=new Map();
   for(const [kind,trades] of Object.entries(n.trade_groups||{regular:n.trades})){
     for(const t of trades){
       const name=t.instrument?.ticker||t.security;
       const key=JSON.stringify([name,t.side,kind,t.option_month]);
       if(!groups.has(key))groups.set(key,[]);groups.get(key).push(t);
     }
   }
   for(const fills of groups.values()){
     const t=fills[0],ref=t.instrument,side=t.side==='C'?-1:1,sum=k=>fills.reduce((v,f)=>v+(f[k]||0),0);
     const card=elNote('article');card.className='portfolio-note-asset';
     card.append(elNote('h3',ref?.ticker?ref.ticker+' · '+ref.issuer:t.security));
     const kind=n.trade_groups?.day_trade.includes(t)?' · Day trade':'';
     card.append(reviewTable(['Operação','Quantidade','Preço médio','Valor bruto','B3','Outros custos'],[
       [(side<0?'Compra':'Venda')+kind,String(sum('quantity')),noteUnitPrice.format(sum('gross_cents')/100/sum('quantity')),side*sum('gross_cents'),-sum('b3_cents'),-sum('other_cents')]]));
     const detail=elNote('details');detail.append(elNote('summary','Origem e execuções ('+fills.length+')'));
     if(ref?.ticker){
       const identification=ref.category==='Opção'
         ? ['Opção de '+ref.option_type,'Vencimento '+noteDay(ref.expiration_day)]
         : [ref.category,ref.isin,ref.species];
       detail.append(elNote('p',[ref.source,noteDay(n.trading_day),...identification].filter(Boolean).join(' · ')));
     }
     detail.append(reviewTable(['Descrição no PDF','Quantidade','Preço','Bruto','Taxas'],fills.map(f=>[f.security,String(f.quantity),noteUnitPrice.format(Number(f.unit_price)),side*f.gross_cents,-f.fee_cents])));card.append(detail);
     if(ref&&!ref.ticker){
       const label=elNote('label','Ticker a conferir · '+t.security);
       if(ref.candidates?.length){
         const select=elNote('select');select.add(new Option('Escolha o ativo',''));
         for(const code of ref.candidates)select.add(new Option(code===ref.ai_suggestion?code+' · sugestão da IA':code,code));
         select.onchange=()=>updateConference({tickers:{...n.review.choices.tickers,[t.security]:select.value}});label.append(select);
       }else label.append(elNote('small',t.instrument?.catalog_unavailable
         ? ' · Cadastro B3 do pregão indisponível. Tente consultar novamente.'
         : ' · Sem correspondência única entre código, emissor e espécie no cadastro deste pregão.'));
       card.append(label);
       if(!t.option_month&&['vista','fracionario'].includes(t.market)&&!n.previous_note&&!n.savedMessage&&!n.duplicateOf){
         const search=elNote('button','Buscar ticker');search.type='button';
         search.onclick=()=>openTickerSearch(n,t);
         card.append(search);
       }
     }
     container.append(card);
   }
 }
 const feeNames={'taxa de liquidacao':'Liquidação','taxa de registro':'Registro','emolumentos':'Emolumentos','taxa de transf. de ativos':'Transferência de ativos','corretagem':'Corretagem','iss*(sao paulo)':'ISS','iss':'ISS','outras bovespa':'Outras Bovespa','taxa a.n.a.':'Taxa A.N.A.','taxa de termo/opcoes':'Taxa de termo/opções'};
 function renderConference(n){
   const v=n.review,box=byId('note-difference');box.replaceChildren();
   if(n.market==='futuros')return;
   if(!v)return;
   const fmt=c=>money.format(c/100);
   const totals=n.printed_subtotals||{},beforeIR=n.gross_cents-v.b3-v.other;
   const extra=Object.keys(v.fees).find(k=>['outras bovespa','outros','outras'].includes(k));
   byId('note-extra-label').hidden=!extra;
   if(extra){byId('note-extra').value=(v.fees[extra]/100).toFixed(2).replace('.',',');byId('note-extra').dataset.key=extra;}
   byId('note-ir-label').hidden=!n.withholding_cents;
   byId('note-ir').value=v.deduct===null?'':v.deduct?'yes':'no';byId('note-rate').value=v.method;byId('note-remember').checked=Boolean(v.choices.remember);
   const fees=byId('note-fees');fees.replaceChildren();
   for(const [k,c] of Object.entries(n.printed_fees)){fees.append(elNote('dt',feeNames[k]||k),elNote('dd',fmt(c)));}
   const dt=n.day_trade_irrf_cents||0;
   fees.append(elNote('dt','IRRF normal informado'),elNote('dd',fmt(n.withholding_cents-dt)),elNote('dt','IRRF day trade informado'),elNote('dd',fmt(dt)));
   const diff=n.difference_cents;
   if(diff||v.deduct===null){
     const p=elNote('strong',diff?'Diferença entre impresso e calculado · '+fmt(diff):'Conferir desconto do IRRF');box.append(p);
     const net=n.reported_net_cents;
     const implied=n.gross_cents-v.b3-v.applied-net;
     box.append(elNote('p','Outros custos somados: '+fmt(v.other)+'. Para chegar ao líquido impresso com este desconto de IRRF: '+fmt(implied)+'.'));
     if(n.withholding_cents)box.append(elNote('p','IRRF de '+fmt(n.withholding_cents)+'. Diferença sem desconto: '+fmt(net-beforeIR)+'. Com desconto: '+fmt(net-beforeIR+n.withholding_cents)+'.'));
     const details=elNote('details');details.append(elNote('summary','Comparar os valores linha a linha'));
     const rows=Object.keys(v.fees).map(k=>[feeNames[k]||k,n.printed_fees[k],v.fees[k],v.fees[k]-n.printed_fees[k]]);
     const gross=n.gross_cents,original=n.printed_fees;
     const cblc=gross-(original['taxa de liquidacao']||0)-(original['taxa de registro']||0);
     const bolsa=['taxa a.n.a.','taxa de transf. de ativos','taxa de termo/opcoes','emolumentos'].reduce((s,k)=>s+(original[k]||0),0);
     const cblcFee=gross-cblc;
     const oper=Object.values(v.fees).reduce((a,b)=>a+b,0)-cblcFee-bolsa;
     for(const [key,caption,val] of [['valor liquido das operacoes','Vendas menos compras',gross],['total cblc','Total CBLC',cblc],['total bovespa / soma','Bovespa / Soma',-bolsa],['total corretagem / despesas','Corretagem / Despesas',-oper]]){
       if(key in totals)rows.push([caption,totals[key],val,val-totals[key]]);
     }
     rows.push(['Líquido da nota',net,n.calculated_net_cents,-diff]);
     details.append(reviewTable(['Linha','PDF','Conferência','Conferência − PDF'],rows));box.append(details);
     if(diff&&extra&&v.fees[extra]===original[extra])box.append(elNote('small','Confira os subtotais. O líquido sozinho não identifica uma tarifa individual.'));
   }
   const editsDiverge=n.trade_edit_gross_difference_cents||n.trade_edit_volume_difference_cents;
   if(editsDiverge)box.append(elNote('p','As operações revisadas divergem dos totais impressos no PDF.'));
   noteConfirm.disabled=Boolean(diff||v.pending.length||v.deduct===null);
   noteConfirm.disabled ||= Boolean(editsDiverge);
   noteStatus.textContent=v.pending.length?'Identificação pendente: '+v.pending.join(', '):v.deduct===null?'Escolha como tratar o IRRF.':diff?'Confira a diferença no fechamento.':'Pronta para importar.';
   if(!diff&&editsDiverge&&!v.pending.length&&v.deduct!==null)noteStatus.textContent='Confira os totais impressos da nota.';
   if(v.deduct_inferred)noteStatus.textContent+=(v.deduct?' O IRRF impresso ('+fmt(n.withholding_cents)+') já está descontado do líquido da nota, por isso o TeraKron marcou Descontar IRRF = Sim.':' O líquido impresso fecha sem descontar o IRRF, por isso o TeraKron marcou Descontar IRRF = Não.');
   showPartialDayTrade(n);
   if(n.partial_day_trade && !v.choices.confirm_day_trade_split){
     noteConfirm.disabled=true;
     noteStatus.textContent+=' Confira a divisão proposta para o day trade parcial.';
   }
   lockConference(Boolean(n.savedMessage||n.previous_note));
 }
 function showPartialDayTrade(n){
   const block=byId('note-day-trade-split'), list=byId('note-day-trade-lines');
   block.hidden=!n.partial_day_trade;
   if(block.hidden)return;
   list.replaceChildren(elNote('h4','Day trade parcial'));
   list.append(elNote('p','A XP marcou mais contratos ou unidades de um lado. Confira a divisão sugerida pela ordem das execuções.'));
   for(const group of n.partial_day_trade){
     for(const line of group.lines){
       const trade=n.trades[line-1];
       list.append(elNote('p',group.security+' · '+(trade.side==='C'?'Compra':'Venda')+' a '+noteUnitPrice.format(Number(trade.unit_price))+': '+trade.day_trade_quantity+' day trade e '+trade.regular_quantity+' normal.'));
     }
   }
   byId('note-confirm-split').checked=!!n.review.choices.confirm_day_trade_split;
 }
 byId('note-confirm-split').onchange=event=>updateConference({confirm_day_trade_split:event.target.checked});
 function lockConference(lock){
   byId('note-confirm-split').disabled=lock;
   noteAiConfirm.disabled=lock;
   byId('note-attach-pdf').disabled=lock;
   for(const id of ['note-ir','note-remember','note-rate','note-extra','note-finish'])byId(id).disabled=lock&&id!=='note-finish';
 }
 const tickerDialog=byId('note-ticker-dialog'),tickerForm=byId('note-ticker-form');
 const tickerResults=byId('note-ticker-results'),tickerMessage=byId('note-ticker-message');
 let tickerContext=null,tickerRequest=0;
 tickerDialog.addEventListener('close',()=>{if(!tickerDialog.open){tickerContext=null;tickerRequest++;}});
 tickerForm.elements.query.addEventListener('input',()=>{
   tickerRequest++;tickerResults.replaceChildren();tickerMessage.textContent='';
 });
 function openTickerSearch(note,trade){
   tickerContext={note,trade,batch:noteBatch,scope:workspace,generation:noteRequest,index:noteSelector.selectedIndex};
   tickerForm.reset();tickerResults.replaceChildren();tickerMessage.textContent='';
   tickerForm.querySelector('.primary').disabled=false;
   byId('note-ticker-source').textContent='Descrição no PDF: '+trade.security+' · Pregão: '+noteDay(note.trading_day);
   tickerDialog.showModal();
 }
 function tickerContextCurrent(context){
   return tickerDialog.open&&tickerContext===context&&context.scope===workspace&&context.batch===noteBatch
     &&context.generation===noteRequest&&context.index===noteSelector.selectedIndex;
 }
 tickerForm.onsubmit=async event=>{
   event.preventDefault();
   const context=tickerContext;
   if(!context||!tickerContextCurrent(context))return;
   const query=tickerForm.elements.query.value.trim();
   const request=++tickerRequest,submit=tickerForm.querySelector('.primary');
   const current=()=>tickerContextCurrent(context)&&request===tickerRequest;
   submit.disabled=true;
   tickerResults.replaceChildren();
   tickerMessage.textContent='Buscando no catálogo do pregão…';
   try{
     const {note,batch,trade,scope}=context;
     const source=await noteDocumentSource(note.document,batch.account_id);
     if(!current())return;
     const repair=note.ai_repair?{ai_repair:note.ai_repair,conference:{}}:{};
     const result=await api('/api/workspaces/'+scope+'/investment-notes/preview',{
       ...source,...repair,list_notes:true,note_index:note.note_index,ticker_search:{security:trade.security,query}
     });
     if(!current())return;
     tickerMessage.textContent=result.matches.length?'':'Nenhum ticker compatível encontrado para este pregão.';
     for(const match of result.matches){
       const row=elNote('div');row.className='row';
       row.append(elNote('p',[match.ticker,match.issuer,match.species,match.source].filter(Boolean).join(' · ')));
       const choose=elNote('button','Usar '+match.ticker);choose.type='button';
       choose.onclick=()=>{
         if(!current())return;
         tickerDialog.close();
         updateConference({tickers:{...note.review.choices.tickers,[trade.security]:match.ticker}});
       };
       row.append(choose);tickerResults.append(row);
     }
   }catch(error){if(current())tickerMessage.textContent=error.message;}
   finally{if(tickerContext===context)submit.disabled=false;}
 };
 async function updateConference(change, editError){
   const i=noteSelector.selectedIndex,n=noteBatch?.notes[i];if(!n||n.duplicateOf||n.previous_note||n.savedMessage)return;
   const batch=noteBatch,choices={...n.review.choices,...change},generation=++noteRequest;
   noteConfirm.disabled=noteSelector.disabled=noteSkip.disabled=true;lockConference(true);noteStatus.textContent='Conferindo…';
   try{
     const source=await noteDocumentSource(n.document,batch.account_id);
     if(noteRequest!==generation||batch!==noteBatch)return;
     const repair=n.ai_repair?{ai_repair:n.ai_repair}:{};
     const response=await api('/api/workspaces/'+workspace+'/investment-notes/preview',{...source,...repair,list_notes:true,note_index:n.note_index,conference:choices});
     if(noteRequest!==generation||batch!==noteBatch)return;
     if(response.notes[0].error&&editError)throw Error(response.notes[0].error);
     batch.notes[i]={...response.notes[0],document:n.document,attachPdf:n.attachPdf,
       tradeDraft:editError?null:n.tradeDraft,tradeEditorOpen:byId('note-trade-editor').open};
     showSelectedNote();
     return true;
   }catch(error){if(noteRequest===generation){
     noteConfirm.disabled=true;
     if(editError){noteStatus.textContent='Confira os ajustes das operações.';editError(error.message);}
     else{noteDraft=null;noteStatus.textContent=error.message;}
   }}
   finally{if(noteRequest===generation){noteSelector.disabled=noteSkip.disabled=false;lockConference(false);}}
 }
 const tradeEditor=byId('note-trade-editor'),tradeForm=byId('note-trade-form');
 const tradeFields=byId('note-trade-fields'),tradeLines=byId('note-trade-lines');
 const tradeMessage=byId('note-trade-message'),tradeSubmit=tradeForm.querySelector('button[type="submit"]');
 const executionPrice=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',minimumFractionDigits:2,maximumFractionDigits:8});
 const pointPrice=new Intl.NumberFormat('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:8});
 function renderNoteTradeEditor(note){
   if(!note.review||note.previous_note||note.savedMessage||note.duplicateOf)return;
   const futures=note.market==='futuros';
   if(futures&&!note.trades.some(trade=>trade.futures_cents_per_point))return;
   tradeEditor.querySelectorAll('.note-trade-futures').forEach(field=>{field.hidden=!futures;});
   const origins=new Map((note.trade_edit_evidence||[]).map(item=>[item.execution,item.original]));
   tradeEditor.hidden=false;
   tradeEditor.open=Boolean(note.tradeEditorOpen||note.tradeDraft);
   tradeLines.replaceChildren();
   const controls=note.trades.map((trade,index)=>{
     if(futures&&!trade.futures_cents_per_point)return null;
     const original=origins.get(index+1)||trade;
     const row=elNote('section'),header=elNote('header'),restore=elNote('button','Usar valores do PDF');
     row.className='note-trade-line';
     header.append(elNote('strong',(trade.instrument?.ticker||trade.security)+' · '+(trade.side==='C'?'Compra':'Venda')),
       elNote('small','Execução '+(index+1)+(futures?' · Vencimento '+noteDay(trade.futures_expiry):'')));
     const makeField=(label,mode,value,pdf,suffix)=>{
       const field=elNote('label',label),input=elNote('input'),hint=elNote('small','No PDF · '+pdf);
       hint.id='note-trade-original-'+index+'-'+suffix;
       input.type='text';input.inputMode=mode;input.value=value;
       input.setAttribute('data-investment-decimal','');
       input.setAttribute('aria-label',label+' da execução '+(index+1));
       input.setAttribute('aria-describedby',hint.id);
       field.append(input,hint);row.append(field);
       return input;
     };
     row.append(header);
     const quantity=makeField(futures?'Contratos':'Quantidade','numeric',note.tradeDraft?.[index]?.quantity??trade.quantity,
       original.quantity.toLocaleString('pt-BR'),'quantity');
     const price=makeField(futures?'Preço em pontos':'Preço unitário (R$)','decimal',note.tradeDraft?.[index]?.price??trade.unit_price.replace('.',','),
       (futures?pointPrice:executionPrice).format(Number(original.unit_price)),'price');
     restore.type='button';restore.className='note-trade-restore';
     restore.setAttribute('aria-label','Usar valores do PDF da execução '+(index+1));
     restore.onclick=()=>{quantity.value=original.quantity;price.value=original.unit_price.replace('.',',');refresh();};
     row.append(restore);tradeLines.append(row);
     return {original,quantity,price,trade,index};
   });
   const initialDisabled=noteConfirm.disabled;
   function refresh(){
     let delta=0n,pointDelta=0n,invalid=false,dirty=false;
     const edits=[],draft=[];
     const balances=new Map();
     for(const {original,quantity,price,trade,index} of controls.filter(Boolean)){
       const qty=quantity.value.trim(),typed=price.value.trim();
       const unit=(futures&&/^\d{1,3}(?:\.\d{3})+(?:,\d{1,8})?$/.test(typed)?typed.replaceAll('.',''):typed).replace(',','.');
       const validQty=/^[1-9]\d{0,8}$/.test(qty);
       const match=/^(\d{1,9})(?:\.(\d{1,8}))?$/.exec(unit);
       const scaled=match?BigInt(match[1]+(match[2]||'').padEnd(8,'0')):0n;
       const gross=validQty&&scaled>0n?(BigInt(qty)*scaled+500000n)/1000000n:0n;
       const validPrice=gross>0n&&gross<=BigInt(Number.MAX_SAFE_INTEGER);
       quantity.setAttribute('aria-invalid',String(!validQty));
       price.setAttribute('aria-invalid',String(scaled<=0n||(validQty&&!validPrice)));
       draft[index]={quantity:quantity.value,price:price.value};
       const valid=validQty&&validPrice;
       invalid||=!valid;
       dirty||=!valid||Number(qty)!==trade.quantity||Number(unit)!==Number(trade.unit_price);
       if(!valid)continue;
       const usesOriginal=Number(qty)===original.quantity&&Number(unit)===Number(original.unit_price);
       const next=usesOriginal?BigInt(original.gross_cents):gross;
       const sign=trade.side==='C'?-1n:1n;
       if(futures){
         const key=trade.security+'|'+trade.futures_expiry;
         balances.set(key,(balances.get(key)||0n)+sign*BigInt(qty));
         const [integer,fraction='']=trade.unit_price.split('.');
         const previousPoints=BigInt(integer+fraction.padEnd(8,'0'));
         pointDelta+=sign*BigInt(trade.futures_cents_per_point)*(BigInt(qty)*scaled-BigInt(trade.quantity)*previousPoints);
       }else delta+=sign*(next-BigInt(trade.gross_cents));
       if(!usesOriginal)edits.push({execution:index+1,quantity:Number(qty),unit_price:unit});
     }
     const openContracts=[...balances.values()].reduce((sum,n)=>sum+(n<0n?-n:n),0n);
     if(futures)delta=pointDelta<0n?-((-pointDelta+50000000n)/100000000n):(pointDelta+50000000n)/100000000n;
     const unavailable=invalid||openContracts!==0n;
     note.tradeDraft=dirty?draft:null;
     noteConfirm.disabled=initialDisabled||dirty;
     tradeSubmit.disabled=unavailable||!dirty;
     const net=BigInt(note.calculated_net_cents)+delta;
     if(futures){
       byId('note-trade-balance').textContent=invalid?'—':String(openContracts);
       const adjustment=byId('note-trade-adjustment');
       if(unavailable){adjustment.textContent='—';adjustment.classList.remove('negative');}
       else signed(Number(BigInt(note.gross_cents)+delta),adjustment);
       signed(-note.fees_cents,byId('note-trade-fees'));
       signed(-note.bmf_projected_irrf_cents,byId('note-trade-irrf'));
     }
     signed(note.reported_net_cents,byId('note-trade-printed'));
     for(const [id,cents] of [['note-trade-calculated',net],['note-trade-difference',BigInt(note.reported_net_cents)-net]]){
       const target=byId(id);
       if(unavailable){target.textContent='—';target.classList.remove('negative');}
       else signed(Number(cents),target);
     }
     tradeMessage.textContent=invalid?'Confira a quantidade e o preço das operações.':
       unavailable?'As compras e vendas precisam fechar em quantidade para cada contrato e vencimento.':
       dirty?'Confira as alterações para atualizar os totais da nota.':
       note.trade_edit_evidence?.length?'Alterações conferidas.':'';
     return edits;
   }
   tradeForm.oninput=refresh;
   tradeForm.onsubmit=async event=>{
     event.preventDefault();
     const trade_edits=refresh();
     if(tradeSubmit.disabled||tradeFields.disabled)return;
     tradeFields.disabled=tradeSubmit.disabled=true;
     try{
       const reviewed=await updateConference(futures?{trade_edits}:{trade_edits,confirm_day_trade_split:false},
         message=>{tradeMessage.textContent=message;});
       if(reviewed)tradeEditor.querySelector('summary').focus();
     }finally{tradeFields.disabled=false;if(note.tradeDraft)tradeSubmit.disabled=false;}
   };
   refresh();
 }
 noteAiConfirm.onchange=()=>updateConference({confirm_ai_reading:noteAiConfirm.checked});
 noteAiAssist.onclick=async()=>{
   const index=noteSelector.selectedIndex, batch=noteBatch, selected=batch?.notes[index];
   if(!selected?.error||!selected.ai_available)return;
   const scope=workspace, generation=++noteRequest;
   const current=()=>scope===workspace&&generation===noteRequest&&batch===noteBatch;
   noteAiAssist.disabled=noteReview.disabled=noteSelector.disabled=noteSkip.disabled=true;
   noteStatus.textContent='IA local conferindo as linhas do PDF…';
   try{
     const source=await noteDocumentSource(selected.document,batch.account_id);
     if(!current())return;
     for(let attempt=0;attempt<21 && current();attempt++){
       const result=await api('/api/workspaces/'+scope+'/investment-notes/preview',{
         ...source,list_notes:true,note_index:selected.note_index,conference:{},ai_assist:true});
       if(!current())return;
       if(!result.notes[0].ai_waiting){
         batch.notes[index]={...result.notes[0],document:selected.document};
         showSelectedNote();return;
       }
       await new Promise(resolve=>setTimeout(resolve,8000));
     }
     if(current())noteStatus.textContent='O tempo de espera da IA terminou. Você pode tentar novamente ou pular esta nota.';
   }catch(error){if(current())noteStatus.textContent=error.message;}
   finally{
     noteAiAssist.disabled=false;
     if(current())noteReview.disabled=noteSelector.disabled=noteSkip.disabled=false;
   }
 };
 byId('note-rate').onchange=e=>updateConference({method:e.target.value});
 byId('note-remember').onchange=e=>updateConference({remember:e.target.checked});
 byId('note-ir').onchange=e=>updateConference({deduct:e.target.value===''?null:e.target.value==='yes'});
 byId('note-extra').onchange=e=>{
   const value=e.target.value.trim();
   if(!/^\d{1,6}([,.]\d{1,2})?$/.test(value)){noteDraft=null;noteConfirm.disabled=true;noteStatus.textContent='Informe outras despesas com até duas casas decimais.';return;}
   updateConference({extra:Math.round(Number(value.replace(',','.'))*100),extra_key:e.target.dataset.key});
 };
 function batchReceipt(){
   if(!noteBatch)return;
   const box=byId('note-receipt');box.replaceChildren(elNote('h3','Resultado do lote'));
   for(const n of noteBatch.notes){
     const msg=n.previous_note?'Já cadastrada · sem nova importação':n.savedMessage?'Importada neste lote':(n.error||'Pendente')+(n.difference_cents?' · diferença '+money.format(n.difference_cents/100):'');
     const status=n.duplicateOf?'Repetida no lote · conferir '+n.duplicateOf:msg;
     const file=noteBatch.filesCount>1?' · '+n.document.file.name:'';
     box.append(elNote('p',n.number+' · '+status+file));
   }
   for(const failed of noteBatch.failed)box.append(elNote('p',failed.file+' · '+failed.message));
   box.hidden=false;box.tabIndex=-1;box.focus();
 }
 function advanceBatch(){
   if(typeof reviewReceiptContinue==='function'&&reviewReceiptContinue(noteBatch,noteSelector.selectedIndex))return;
   if(typeof lotContinue==='function'&&lotContinue(noteBatch,noteSelector.selectedIndex))return;
   const count=noteBatch.notes.length;
   for(let offset=1;offset<count;offset++){
     const i=(noteSelector.selectedIndex+offset)%count;
     const n=noteBatch.notes[i];if(n.duplicateOf||n.previous_note||n.savedMessage||n.skipped)continue;
     noteSelector.selectedIndex=i;showSelectedNote();return;
   }
   batchReceipt();
 }
 byId('note-finish').onclick=batchReceipt;
 function showFuturesTrades(trades, tableRows, container){
   if(tableRows) tableRows.closest('table').hidden=true;
   container.replaceChildren();
   for(const t of trades){
     const article=elNote('article');article.className='portfolio-note-asset';
     article.append(elNote('h3',t.security+' · Day trade'));
     article.append(reviewTable(['Operação','Vencimento','Contratos','Preço em pontos','Ajuste (R$)','Taxa operacional'],[
       [t.side==='C'?'Compra':'Venda',noteDay(t.futures_expiry),String(t.quantity),noteUnitPrice.format(Number(t.unit_price)),t.futures_adjustment_cents,-t.fee_cents]
     ]));
     container.append(article);
   }
   return true;
 }
 function showRegisteredNotice(result){
   const where=result.previous_note?.match==='other_account'?' em outra conta de investimento':'';
   byId('note-registered').textContent='Nota '+result.number+' já importada'+where+'.';
 }
 function hideSavedNoteDecisions(){
   for(const id of ['note-rate','note-remember']){
     byId(id).closest('label').hidden=true;
   }
   for(const id of ['note-difference','note-adjustment','note-ir-label','note-post-irrf','note-extra-label']){
     const field=byId(id);if(field)field.hidden=true;
   }
 }
 function renderSavedNote(saved){
   const evidence=saved.conference;
   const futures=saved.trades.some(t=>t.market==='futuros');
   const groups=byId('portfolio-note-groups');
   byId('portfolio-note-operations').textContent=saved.broker+(futures?' · BM&F':'')+' · Nota '+saved.number;
   const facts=byId('portfolio-note-facts');
   for(const [label,value] of [['Pregão',noteDay(saved.trading_day)],['Liquidação registrada',noteDay(saved.settlement_day)],['Conta de investimento',saved.account]]){
     facts.append(elNote('dt',label),elNote('dd',value));
   }
   const totals=byId('portfolio-note-totals');
   const values=[['Taxas registradas',-saved.fees_cents],['Líquido registrado',saved.net_cents]];
   if(evidence){
     values.push(['Líquido calculado na importação',evidence.calculated_net_cents],
         ['Diferença',evidence.reported_net_cents-evidence.calculated_net_cents]);
     if(futures)values.push(['IRRF projetado no PDF',-(evidence.bmf_projected_irrf_cents||0)]);
     else values.push(['IRRF descontado',-evidence.review.applied]);
   }
   for(const [label,cents] of values){
     const dd=elNote('dd');signed(cents,dd);totals.append(elNote('dt',label),dd);
   }
   const ribbon=byId('note-live-values');
   if(ribbon && evidence){
     for(const [label,cents] of values.slice(1,4)){
       const field=elNote('div'),value=elNote('strong');
       signed(cents,value);field.append(elNote('span',label),value);ribbon.append(field);
     }
   }
   if(futures)showFuturesTrades(saved.trades,null,groups);
   else if(evidence)renderReviewedAssets({...saved,review:evidence.review});
   else renderNoteAssets(saved);
   const detail=byId('note-cost-details'), fees=byId('note-fees');
   fees.replaceChildren();
   detail.hidden=!evidence;
   if(evidence){
     const recorded=evidence.review.fees||evidence.printed_fees;
     for(const [key,cents] of Object.entries(recorded))fees.append(elNote('dt',feeNames[key]||key),elNote('dd',money.format(cents/100)));
   }
   hideSavedNoteDecisions();
   notePreview.hidden=false;
 }
 function renderFuturesNote(n){
   byId('portfolio-note-operations').textContent='XP · BM&F · Nota '+n.number;
   const facts=byId('portfolio-note-facts');
   const totals=byId('portfolio-note-totals');
   for(const [label,val] of [['Pregão',noteDay(n.trading_day)],['Conta de liquidação',n.cash_account_name||'—']]){
     facts.append(elNote('dt',label),elNote('dd',val));
   }
   for(const [label,val] of [['Ajuste day trade',n.gross_cents],['Taxas BM&F',-n.fees_cents],['IRRF projetado no PDF',-n.bmf_projected_irrf_cents],['Líquido da nota',n.reported_net_cents]]){
     const dd=elNote('dd');signed(val,dd);totals.append(elNote('dt',label),dd);
   }
   for(const id of ['note-difference','note-cost-details','note-rate','note-remember','note-ir-label','note-adjustment','note-post-irrf']){
     const el=byId(id);
     if(el) (['note-rate','note-remember'].includes(id)?el.closest('label'):el).hidden=true;
   }
   const groups=byId('portfolio-note-groups');
   showFuturesTrades(n.trades,null,groups);
   const label=elNote('label','Data de liquidação no Extrato da corretora');
   const input=elNote('input');input.type='date';input.id='bmf-settlement-day';input.min=n.trading_day;input.value=n.settlement_day||'';
   input.disabled=!!(n.previous_note||n.savedMessage);
   input.onchange=()=>{if(input.checkValidity())updateConference({bmf_settlement_day:input.value});else input.reportValidity();};
   const help=elNote('small',n.bmf_suggested_settlement_day?'Próximo dia útil sugerido. Se o Extrato da corretora mostrar outra data, ajuste aqui.':'Informe a data do ajuste no Extrato da corretora.');
   help.id='bmf-settlement-help';
   input.setAttribute('aria-describedby',help.id);
   label.append(input,help);groups.prepend(label);
   noteConfirm.disabled=!n.settlement_day;
   noteStatus.textContent=n.settlement_day?'Líquido conferido. Nota pronta para importar.':'Informe a data de liquidação que consta no Extrato da corretora.';
   if(n.difference_cents||n.trade_edit_gross_difference_cents){
     noteConfirm.disabled=true;
     noteStatus.textContent='O ajuste revisado difere do impresso na nota. Confira os contratos e o preço em pontos.';
   }
   notePreview.hidden=false;
 }
 function renderNote(result){
   if(result.market==='futuros'){renderFuturesNote(result);return;}
   for(const id of ['note-difference','note-cost-details','note-rate','note-remember']){
     const el=byId(id);(['note-rate','note-remember'].includes(id)?el.closest('label'):el).hidden=false;
   }
   byId('portfolio-note-operations').textContent=result.broker+' · Nota '+result.number;
   const facts=byId('portfolio-note-facts');
   for(const [label,text] of [['Pregão',noteDay(result.trading_day)],['Liquidação',noteDay(result.settlement_day)],['Conta de liquidação',result.cash_account_name??'—']]){
     const term=document.createElement('dt'),value=document.createElement('dd');
     term.textContent=label;value.textContent=text;facts.append(term,value);
   }
   if(result.review)renderReviewedAssets(result);else renderNoteAssets(result);
   const totals=byId('portfolio-note-totals');
   const withholding=result.day_trade_irrf_cents==null?[['IRRF retido',-result.withholding_cents]]:[
     ['IRRF normal',result.day_trade_irrf_cents-result.withholding_cents],['IRRF day trade',-result.day_trade_irrf_cents]
   ];
   for(const [label,cents] of [
     ['Compras e vendas',result.gross_cents],...(result.review?[['Taxas B3',-result.review.b3],['Outros custos',-result.review.other],['IRRF descontado',-result.review.applied]]:[['Taxas rateadas',-result.fees_cents],...withholding]),['Líquido calculado',result.calculated_net_cents],
     ['Líquido da nota',result.reported_net_cents]
   ]){
     const term=document.createElement('dt');
     const value=document.createElement('dd');
     term.textContent=label;signed(cents,value);totals.append(term,value);
   }
   noteStatus.textContent=result.difference_cents
     ? 'Diferença de '+money.format(Math.abs(result.difference_cents)/100)+'. Confira o PDF antes de confirmar.'
     : 'O líquido calculado confere com a nota.';
   noteConfirm.disabled=Boolean(result.difference_cents);
   notePreview.hidden=false;
 }
 byId('portfolio-note-open').addEventListener('click',async()=>{
   clearNote();
   noteForm.reset();
   noteAccount.replaceChildren(new Option('Selecione a conta',''));
   noteReview.disabled=true;
   noteDialog.showModal();
   const scope=workspace, generation=++noteCatalogRequest;
   try {
     const base='/api/workspaces/'+scope+'/';
     const available=await api(base+'investment-note-accounts');
     if(scope!==workspace||generation!==noteCatalogRequest||!noteDialog.open)return;
     for(const account of available)noteAccount.add(new Option(account.name,account.id));
     noteReview.disabled=noteAccount.options.length<2;
     if(noteReview.disabled)noteStatus.textContent='Cadastre uma conta de investimento ativa para conferir a nota.';
   } catch(error) {
     if(scope===workspace&&generation===noteCatalogRequest&&noteDialog.open)noteStatus.textContent=error.message;
   }
 });
 noteForm.addEventListener('change',event=>{
   if(event.target!==noteAccount&&event.target!==noteFile)return;
   clearNote();
 });
 const noteDrop=byId('note-upload-target');
 noteDrop.ondragover=event=>{event.preventDefault();if(!noteFile.disabled)noteDrop.dataset.dragOver='';};
 noteDrop.ondragleave=()=>{delete noteDrop.dataset.dragOver;};
 noteDrop.ondrop=event=>{
   event.preventDefault();delete noteDrop.dataset.dragOver;
   if(noteFile.disabled||!event.dataTransfer.files.length)return;
   noteFile.files=event.dataTransfer.files;
   noteFile.dispatchEvent(new Event('change',{bubbles:true}));
 };
 function askNotePassword(file,message){
   byId('note-password-form').onkeydown=event=>{
     if(event.key==='Enter'&&event.target===notePassword){
       event.preventDefault();
       byId('note-password-form').requestSubmit(byId('note-password-form').querySelector('[value="read"]'));
     }
   };
   notePassword.value='';notePasswordDialog.returnValue='skip';
   byId('note-password-filename').textContent=file.name;
   byId('note-password-status').textContent=message;
   return new Promise(resolve=>{
     notePasswordDialog.addEventListener('close',()=>{
       const value=notePasswordDialog.returnValue==='read'?notePassword.value:null;
       notePassword.value='';resolve(value);
     },{once:true});
     notePasswordDialog.showModal();
   });
 }
 async function noteDocumentSource(document,account_id){
   const {content}=await encodeReceipt(document.file);
   const source={content,account_id,review_day_trades:true};
   if(document.password!==undefined)source.pdf_password=document.password;
   return source;
 }
 async function reviewNoteDocument(document,account_id,scope,current){
   const source=await noteDocumentSource(document,account_id);
   while(current()){
     try{
       return await api('/api/workspaces/'+scope+'/investment-notes/preview',{...source,list_notes:true,conference:{}});
     }catch(error){
       if(!current())return;
       if(error.field!=='pdf_password')throw error;
       const password=await askNotePassword(document.file,error.code==='pdf_password_invalid'?'Senha incorreta. Tente novamente.':'');
       if(!current()||password===null)return;
       source.pdf_password=password;document.password=password;
     }
   }
 }
 noteForm.addEventListener('submit',async event=>{
   event.preventDefault();
   const files=Array.from(noteFile.files);
   if(!files.length||!noteAccount.value)return;
   clearNote();
   const scope=workspace, generation=noteRequest, account_id=Number(noteAccount.value);
   const current=()=>scope===workspace&&generation===noteRequest&&noteDialog.open;
   noteReview.disabled=true;
   const notes=[],failed=[],seen=new Map();
   try {
     for(const [index,file] of files.entries()){
       noteStatus.textContent='Conferindo PDF '+(index+1)+' de '+files.length+' · '+file.name;
       const document={file};
       try{
         if(!/\.pdf$/i.test(file.name)||file.size>2*1024*1024)throw new Error('Selecione um PDF de até 2 MB.');
         const result=await reviewNoteDocument(document,account_id,scope,current);
         if(!current())return;
         if(!result){failed.push({file:file.name,message:'PDF protegido · pulado'});continue;}
         for(const item of result.notes){
           const key=JSON.stringify([item.broker,item.number,item.trading_day]);
           const duplicateOf=seen.get(key);
           notes.push({...item,document,duplicateOf});
           if(!item.error&&!duplicateOf)seen.set(key,file.name);
         }
       }catch(error){if(!current())return;failed.push({file:file.name,message:error.message});}
     }
     noteBatch={account_id,notes,failed,filesCount:files.length};
     noteDaytradeButton.hidden=!notes.length;
     if(!notes.length){
       notePreview.querySelector('.portfolio-note-navigation').hidden=true;
       notePreview.querySelector('.portfolio-note-layout').hidden=true;
       notePreview.hidden=false;
       noteStatus.textContent='Nenhuma nota disponível para conferência.';
       batchReceipt();return;
     }
     noteSelector.replaceChildren(...notes.map((item,index)=>new Option(
       'Nota '+(index+1)+' de '+notes.length+' · '+item.number+(files.length>1?' · '+item.document.file.name:''),String(index))));
     byId('portfolio-note-select-label').hidden=notes.length<2;
     noteSkip.hidden=notes.length<2;
     showSelectedNote();
   } catch(error) {
     if(current())noteStatus.textContent=error.message;
   } finally {
     if(current())noteReview.disabled=false;
   }
 });
 // Conferência conjunta não substitui a importação individual existente.
 const noteDaytradeButton=document.createElement('button');
 noteDaytradeButton.type='button';noteDaytradeButton.textContent='Conferir operações entre notas';noteDaytradeButton.hidden=true;
 notePreview.querySelector('.portfolio-note-navigation').append(noteDaytradeButton);
 const noteDaytradeDialog=document.createElement('dialog');
 noteDaytradeDialog.setAttribute('aria-labelledby','note-daytrade-title');
 noteDaytradeDialog.innerHTML='<h2 id="note-daytrade-title">Operações no mesmo pregão</h2><p>Confira a distribuição antes de importar as notas juntas.</p><div id="note-daytrade-cards"></div><p>Para notas que ainda não têm escolha registrada: não descontar IRRF do líquido e criar lançamento do IRRF na conta. Confira os valores antes de confirmar.</p><label id="note-daytrade-ambiguous" hidden><input type="checkbox" id="note-daytrade-accept"> Confirmo a distribuição parcial entre execuções.</label><p id="note-daytrade-message" role="status"></p><div class="actions"><button type="button" id="note-daytrade-close" data-confirm-back>Voltar</button><button type="button" class="primary" id="note-daytrade-save">Confirmar e importar as notas</button></div>';
 document.body.append(noteDaytradeDialog);
 let noteDaytradePlan=null;
 byId('note-daytrade-close').onclick=()=>noteDaytradeDialog.close();
 noteDaytradeButton.onclick=async()=>{
   const batch=noteBatch,scope=workspace,generation=noteRequest;
   const pending=batch?.notes.filter(n=>!n.previous_note&&!n.savedMessage&&!n.duplicateOf&&!n.skipped&&!n.error);
   if(!pending?.length){
     noteStatus.textContent='Não há notas pendentes para conferir em conjunto.';return;
   }
   noteDaytradeButton.disabled=true;noteStatus.textContent='Conferindo operações do lote e cadastro da B3…';
   try{
     const unique=[...new Set(pending.map(n=>n.document))];const documents=[],selected=[];
     for(const doc of unique){
       const source=await noteDocumentSource(doc,batch.account_id),note_choices={},attach_notes=[];
       const selected_notes=[];
       for(const n of pending.filter(item=>item.document===doc).sort((a,b)=>a.note_index-b.note_index)){
         const key=n.number+'@'+n.trading_day;
         selected_notes.push(key);selected.push(n);
         note_choices[key]=n.review?.choices||{deduct:false,post_irrf:true};
         if(n.attachPdf)attach_notes.push(key);
       }
       const item={content:source.content,filename:doc.file.name,note_choices,attach_notes,selected_notes};
       if(doc.password!==undefined)item.password=doc.password;
       documents.push(item);
     }
     if(scope!==workspace||generation!==noteRequest)return;
     const input={account_id:batch.account_id,documents};
     const result=await api('/api/workspaces/'+scope+'/investment-notes/daytrade-preview',input);
     if(scope!==workspace||generation!==noteRequest)return;
     const cards=byId('note-daytrade-cards');cards.replaceChildren();let matched=false;
     for(const group of result.groups)for(const note of group.classification.notes){
       const card=document.createElement('div');card.className='note-daytrade-card';
       const title=document.createElement('strong');title.textContent='Nota '+(note.number||'')+' · '+noteDay(note.trading_day);card.append(title);
       for(const trade of note.trades){
         const row=document.createElement('p');const ticker=trade.instrument?.ticker||trade.security||'Ativo';
         row.textContent=ticker+' · '+(trade.side==='C'?'Compra':'Venda')+' · '+trade.quantity+' unidades · Day trade: '+trade.day_trade_quantity+' · Restante: '+trade.regular_quantity;
         card.append(row);if(trade.day_trade_quantity>0)matched=true;
       }
       cards.append(card);
     }
     if(!matched){noteStatus.textContent='Nenhuma operação correspondente foi encontrada no mesmo pregão.';return;}
     const ambiguous=result.groups.some(g=>g.classification.pending_confirmation.length);
     byId('note-daytrade-ambiguous').hidden=!ambiguous;byId('note-daytrade-accept').checked=false;
     byId('note-daytrade-message').textContent='';noteDaytradePlan={input,result,batch,scope,generation,ambiguous,selected};
     noteDaytradeDialog.showModal();
   }catch(error){if(scope===workspace&&generation===noteRequest)noteStatus.textContent=error.message;}
   finally{noteDaytradeButton.disabled=false;}
 };
 byId('note-daytrade-save').onclick=async()=>{
   const plan=noteDaytradePlan;if(!plan||plan.scope!==workspace||plan.generation!==noteRequest)return;
   if(plan.ambiguous&&!byId('note-daytrade-accept').checked){byId('note-daytrade-message').textContent='Confirme a distribuição parcial para continuar.';return;}
   const button=byId('note-daytrade-save');button.disabled=true;
   try{
     const result=await api('/api/workspaces/'+plan.scope+'/investment-notes/daytrade-commit',{
       ...plan.input,signature:plan.result.signature,confirmed:true,confirmed_ambiguity:plan.ambiguous});
     if(plan.scope!==workspace||plan.generation!==noteRequest)return;
     if(!Array.isArray(result.ids)||result.ids.length!==plan.selected.length||result.ids.some(id=>!Number.isSafeInteger(id)||id<1))throw Error('Confira no histórico o resultado da importação conjunta.');
     plan.selected.forEach((note,index)=>{note.savedMessage='Nota confirmada na conferência conjunta.';note.savedId=result.ids[index];});
     homeDirty=true;noteDaytradeDialog.close();showSelectedNote();
     noteStatus.textContent='Notas confirmadas. Confira as liquidações que precisarem de vínculo no histórico.';
     const pending=result.settlements.find(item=>item.settlement_state==='review');
     if(pending)openSettlement(pending.note_id);
   }catch(error){byId('note-daytrade-message').textContent=error.message;}
   finally{button.disabled=false;}
 };
 async function openAiTradeDraft(hint,selected,input,batch,index,current,openQuestions){
   if(!hint)return false;
   const source={...input,list_notes:true,review_day_trades:true};
   if(hint.repair)source.ai_repair=hint.repair;
   const check=conference=>api('/api/workspaces/'+workspace+'/investment-notes/preview',{...source,conference});
   let initial=selected;
   if(hint.repair){try{initial=(await check({})).notes[0];}catch{return false;}}
   if(!current())return true;
   if(initial.previous_note||initial.duplicateOf||initial.savedMessage||!initial.review||initial.trades?.length!==1)return false;
   const trade=initial.trades[0],base=initial.review.choices;
   if(!['vista','fracionario'].includes(trade.market)||trade.option_month)return false;
   const box=document.createElement('dialog');box.className='note-edit-dialog';box.setAttribute('aria-labelledby','ia-draft-title');
   box.innerHTML='<h2 id="ia-draft-title">Revisar leitura da nota</h2><p data-note></p><details open><summary>Linha original do PDF</summary><p data-origin></p><button type="button" data-more>Ver sugestões da IA</button></details><form novalidate><div class="form-grid"><label>Ativo correspondente<input name="ticker" list="ia-tickers" autocomplete="off" maxlength="16"><datalist id="ia-tickers"></datalist></label><label>Quantidade<input name="qty" inputmode="numeric"></label><label>Preço unitário (R$)<input name="price" inputmode="decimal" data-investment-decimal></label><label>Taxas (R$)<input name="fees" inputmode="decimal"></label></div><p data-tax-note></p><dl class="note-edit-facts"><div><dt>Líquido calculado</dt><dd data-calc></dd></div><div><dt>Impresso no PDF</dt><dd data-net></dd></div><div><dt>Diferença</dt><dd data-diff></dd></div></dl><p data-message role="status"></p><div class="actions"><button type="button" data-back>Voltar</button><button type="submit" class="primary">Conferir leitura</button></div></form>';
   const get=s=>box.querySelector(s),form=get('form'),f=form.elements,msg=get('[data-message]'),ok=get('[type=submit]'),br=n=>(n/100).toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2});
   get('[data-note]').textContent='Nota '+initial.number+' · '+noteDay(initial.trading_day)+' · '+(trade.side==='C'?'Compra':'Venda');
   get('[data-origin]').textContent='Página '+hint.page+' · linha '+hint.line+' · '+hint.source;
   const choices=[...new Set([...(trade.instrument?.candidates||[]),...(hint.suggested_tickers||[])])];
   for(const code of choices)get('datalist').append(new Option(code,code));
   f.ticker.value=trade.instrument?.ticker||(hint.suggested_tickers.length===1?hint.suggested_tickers[0]:'');
   f.qty.value=trade.quantity;f.price.value=String(trade.unit_price).replace('.',',');f.fees.value=br(initial.fees_cents);
   const keys=Object.keys(initial.printed_fees||{});f.fees.readOnly=Boolean(hint.repair||keys.length!==1);
   get('[data-tax-note]').textContent=f.fees.readOnly?'Taxas conforme o PDF. Confira a composição na revisão da nota.':'';
   if(!f.fees.readOnly&&typeof MoneyInput!=='undefined'){moneyInputs.add(f.fees);MoneyInput.attach(f.fees,false);}
   const show=(selector,cents)=>{const dd=get(selector);if(cents===null){dd.textContent='—';dd.classList.remove('negative');}else signed(cents,dd);};
   show('[data-net]',initial.reported_net_cents);
   function numbers(){
     const quantity=/^[1-9]\d{0,8}$/.test(f.qty.value)?Number(f.qty.value):0,price=f.price.value.trim().replace(',','.');
     const fees=/^(?:\d+|\d{1,3}(?:\.\d{3})+),\d{2}$/.test(f.fees.value)?Number(f.fees.value.replace(/[.,]/g,'')):NaN;
     if(!quantity||!/^\d{1,9}(?:\.\d{1,8})?$/.test(price)||Number(price)<=0||!Number.isSafeInteger(fees))return null;
     const [whole,fract='']=price.split('.'),den=10n**BigInt(fract.length),num=BigInt(whole+fract)*BigInt(quantity)*100n;
     const gross=Number((2n*num+den)/(2n*den));
     const net=(trade.side==='C'?-gross:gross)-fees-initial.review.applied;
     return Number.isSafeInteger(net)?{quantity,price,fees,net}:null;
   }
   function refresh(){const n=numbers();show('[data-calc]',n?n.net:null);show('[data-diff]',n?n.net-initial.reported_net_cents:null);}
   form.oninput=()=>{msg.textContent='';refresh();};refresh();
   get('[data-back]').onclick=()=>box.close(); get('[data-more]').onclick=()=>{box.close();if(current())openQuestions();};
   form.onsubmit=async e=>{e.preventDefault();if(ok.disabled||!current())return;
     const n=numbers(),ticker=f.ticker.value.trim().toUpperCase();
     if(!ticker){msg.textContent='Informe o ticker da operação.';f.ticker.focus();return;}
     if(!n||n.net!==initial.reported_net_cents){msg.textContent='Confira quantidade, preço e taxas. O líquido deve coincidir com o PDF.';return;}
     const edits={...base,tickers:{...base.tickers,[trade.security]:ticker},trade_edits:[{execution:1,quantity:n.quantity,unit_price:n.price}]};
     if(!f.fees.readOnly&&n.fees!==initial.fees_cents){edits.extra_key=keys[0];edits.extra=n.fees;}
     ok.disabled=true;form.inert=true;msg.textContent='Conferindo com o PDF e o cadastro do pregão…';
     try{const v=(await check(edits)).notes[0];if(!current()||!box.open)return;
       if(v.error||v.previous_note||v.review?.pending?.length||v.trades?.[0]?.instrument?.ticker!==ticker||v.trades[0].instrument.source==='Código impresso na nota'||v.difference_cents!==0||v.trade_edit_gross_difference_cents||v.trade_edit_volume_difference_cents)
          throw Error(v.error||(v.previous_note?'Esta nota já está no histórico.':'Confira o ticker no cadastro do pregão e os valores impressos. A leitura continua aberta.'));
       batch.notes[index]={...v,document:selected.document,attachPdf:selected.attachPdf};box.close();showSelectedNote();
       noteStatus.textContent='Leitura conferida. Revise as decisões da nota antes de importar.';
     }catch(error){if(box.open)msg.textContent=error.message;}finally{form.inert=false;ok.disabled=false;}
   };
   document.body.append(box);box.addEventListener('close',()=>box.remove(),{once:true});box.showModal();return true;
 }

 const noteQuestionsButton=document.createElement('button');noteQuestionsButton.type='button';noteQuestionsButton.textContent='Pedir ajuda à IA';noteQuestionsButton.hidden=true;
 notePreview.querySelector('.portfolio-note-navigation').append(noteQuestionsButton);
 const noteQuestionsDialog=document.createElement('dialog');noteQuestionsDialog.setAttribute('aria-labelledby','note-questions-title');
 noteQuestionsDialog.innerHTML='<h2 id="note-questions-title">Ajuda na leitura</h2><p>A IA encontrou possíveis informações na nota. Confira cada uma antes de responder.</p><div id="note-questions-list"></div><p id="note-questions-message" role="status"></p><p>A resposta orienta a conferência; a nota não será importada sem validar códigos e valores.</p><div class="actions"><button type="button" id="note-questions-close" data-confirm-back>Voltar</button><button type="button" class="primary" id="note-questions-confirm">Confirmar respostas</button></div>';
 document.body.append(noteQuestionsDialog);let noteQuestionsPlan=null;
 byId('note-questions-close').onclick=()=>noteQuestionsDialog.close();
 noteQuestionsButton.onclick=async()=>{
   const batch=noteBatch,index=noteSelector.selectedIndex,selected=batch?.notes[index],scope=workspace,generation=noteRequest;
   if(!selected?.error&&!selected?.review?.pending?.length)return;
   const current=()=>scope===workspace&&generation===noteRequest&&batch===noteBatch&&index===noteSelector.selectedIndex;
   noteQuestionsButton.disabled=true;noteStatus.textContent='IA local conferindo a nota…';
   try{
     const source=await noteDocumentSource(selected.document,batch.account_id);
     const input={account_id:batch.account_id,content:source.content,note_index:selected.note_index};
     if(source.pdf_password!==undefined)input.pdf_password=source.pdf_password;
     let result;
     for(let attempt=0;attempt<92&&current();attempt++){
       result=await api('/api/workspaces/'+scope+'/investment-notes/ai-questions',input);
       if(!result.waiting)break;
       await new Promise(resolve=>setTimeout(resolve,4000));
     }
     if(!current())return;
     if(!result||result.waiting){noteStatus.textContent='A IA ainda está processando. Tente novamente em instantes.';return;}
     const openQuestions=()=>{
     const list=byId('note-questions-list');list.replaceChildren();
     for(const question of result.proposal.questions){
       const field=document.createElement('fieldset'),legend=document.createElement('legend');
       legend.textContent=question.question;field.append(legend);
       const evidence=document.createElement('p');evidence.textContent='Página '+question.page+' · linha '+question.line+' · '+question.value;field.append(evidence);
       for(const [value,label] of [['yes','Sim'],['no','Não']]){
         const option=document.createElement('label'),input=document.createElement('input');input.type='radio';input.name='ia-question-'+question.id;input.value=value;
         option.append(input,' '+label+' ');field.append(option);
       }
       list.append(field);
     }
     noteQuestionsPlan={input,proposal:result.proposal,scope,generation,batch,index};
     byId('note-questions-message').textContent='';noteQuestionsDialog.showModal();
     };
     if(!await openAiTradeDraft(result.editable,selected,input,batch,index,current,openQuestions)&&current())openQuestions();
   }catch(error){if(current())noteStatus.textContent=error.message;}
   finally{noteQuestionsButton.disabled=false;}
 };
 byId('note-questions-confirm').onclick=async()=>{
   const plan=noteQuestionsPlan;if(!plan||plan.scope!==workspace||plan.generation!==noteRequest||plan.batch!==noteBatch||plan.index!==noteSelector.selectedIndex)return;
   const answers={};
   for(const q of plan.proposal.questions){const selected=noteQuestionsDialog.querySelector('input[name="ia-question-'+q.id+'"]:checked');
     if(!selected){byId('note-questions-message').textContent='Responda a todas as perguntas.';return;}answers[String(q.id)]=selected.value==='yes';}
   const button=byId('note-questions-confirm');button.disabled=true;
   try{
     const result=await api('/api/workspaces/'+plan.scope+'/investment-notes/ai-answers',{...plan.input,proposal:plan.proposal,answers});
     const selected=plan.batch.notes[plan.index],pending=selected.review?.pending||[];
     const tickers=result.accepted.filter(item=>item.role==='ticker'&&item.b3_confirmed);
     if(pending.length===1&&tickers.length===1){
       const ticker=tickers[0].value,choices={...(selected.review.choices.tickers||{}),[pending[0]]:ticker};
       noteQuestionsDialog.close();await updateConference({tickers:choices});
       if(plan.batch.notes[plan.index]?.review?.pending?.includes(pending[0]))noteStatus.textContent='O código sugerido ainda não foi confirmado para esta operação. Confira a nota.';
       return;
     }
     const values=result.accepted.map(item=>item.value+(item.role==='ticker'?(item.b3_confirmed?' (código presente no pregão da B3)':' (código ainda não confirmado na B3)'):''));
     byId('note-questions-message').textContent=(values.length?'Informações confirmadas: '+values.join(' · ')+'. ':'Nenhuma sugestão aceita. ')+'A nota ainda precisa ser lida e conciliada pelo sistema.';
   }catch(error){byId('note-questions-message').textContent=error.message;}
   finally{button.disabled=false;}
 };
 noteConfirm.addEventListener('click',async()=>{
   if(noteConfirm.disabled||!noteDraft)return;
   const scope=workspace,generation=noteRequest,draft=noteDraft;
   const selected=noteBatch.notes[Number(noteSelector.value)];
   const current=()=>scope===workspace&&generation===noteRequest&&noteDialog.open;
   noteConfirm.disabled=true;
   noteReview.disabled=true;
   noteAccount.disabled=true;
   noteFile.disabled=true;
   noteSelector.disabled=true;noteSkip.disabled=true;
   lockConference(true);
   try {
     const source=await noteDocumentSource(selected.document,draft.account_id);
     if(!current())return;
     const payload={...draft,...source};
     let result,negativeWarnings=[];
     try{result=await api('/api/workspaces/'+scope+'/investment-notes/commit',payload);}
     catch(error){
       if(!current())return;
       if(String(error.code)!=='204'||!error.balanceConfirmation||!Array.isArray(error.balanceWarnings)||!error.balanceWarnings.length||
          !error.balanceWarnings.every(w=>typeof w.account==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(w.day)&&Number.isSafeInteger(w.cents)&&w.cents<0))throw error;
       negativeWarnings=error.balanceWarnings;
       result=await api('/api/workspaces/'+scope+'/investment-notes/commit',{...payload,balance_confirmation:error.balanceConfirmation});
     }
     if(!current())return;
     noteStatus.textContent=result.tracking_linked?'Tickers vinculados à nota existente.':(result.already_saved?'Esta nota já foi confirmada. ':'Nota confirmada. ')+(settlementLabels[result.settlement_state]||'Confira a liquidação.');
     homeDirty=true;
     if(result.pdf_status==='attached')noteStatus.textContent+=' PDF anexado ao lançamento.';
     if(result.pdf_status==='pending')noteStatus.textContent+=' PDF guardado para anexar quando a liquidação for realizada.';
     if(!result.already_saved&&!result.tracking_linked&&draft.difference_cents)noteStatus.textContent+=' Diferença de '+money.format(Math.abs(draft.difference_cents)/100)+' registrada: valeu o líquido impresso. Ajuste a nota pelo Histórico de notas, se necessário.';
     selected.savedId=result.id;
     selected.savedMessage=noteStatus.textContent;
     if(negativeWarnings.length&&!result.already_saved)selected.negativeWarnings=negativeWarnings;
     byId('note-attach-label').hidden=true;
     showRegisteredNotice(selected);
     noteConfirm.textContent='Nota já importada';
     noteDraft=null;
     if(result.settlement_state==='review')openSettlement(result.id);
     else advanceBatch();
   } catch(error) {
     if(current()){
       noteStatus.textContent=error.message;noteConfirm.disabled=false;
     }
   } finally {
     if(current()){
       noteReview.disabled=false;noteAccount.disabled=false;noteFile.disabled=false;
       noteSelector.disabled=false;noteSkip.disabled=false;
       lockConference(Boolean(noteBatch?.notes[Number(noteSelector.value)]?.savedMessage||noteBatch?.notes[Number(noteSelector.value)]?.previous_note));
     }
   }
 });
 noteDialog.addEventListener('close',()=>{
   if(noteDialog.open)return;
   noteCatalogRequest++;refreshChangedHome();
   clearNote();noteForm.reset();noteAccount.disabled=false;noteFile.disabled=false;
   noteSelector.disabled=false;noteSkip.disabled=false;
   noteAccount.replaceChildren(new Option('Selecione a conta',''));
 });
 window.addEventListener('terakron:workspace',()=>{
   homeDirty=false;resetHome();portfolioRequest++;managementRequest++;cashRequest++;balanceGeneration++;
   valuationRequest++;historyVersion++;detailVersion++;settleGeneration++;noteCatalogRequest++;
   noteHistoryRequest?.abort();settleRequest?.abort();
   clearTimeout(searchTimer);
   attachmentContext=null;
   tickerDialog.close();
   missingDialog.close();
   manualDialog.close();
   attachmentDialog.close();
   [detailDialog,historyDialog,valuation,noteDialog,settleDialog,balanceDialog,dialog,wizard].forEach(panel=>panel.close());
   owner=null;data=null;accounts=[];portfolioAccounts=[];selectedAccount=null;
   noteHistoryFilters.clear();nextPage=null;moreNotes.hidden=true;historySearch.value='';
   valuationStart.replaceChildren();valuationEnd.replaceChildren();
   accountFilter.replaceChildren(new Option('Todas as carteiras',''));
   assetFilter.replaceChildren(new Option('Todos os ativos',''));
   settleScope='';settleNote=null;settlePlan=null;balanceToken='';
   settleOptions.hidden=true;settleButton.disabled=true;
   moreMatches.hidden=true;moreMatches.disabled=true;
   byId('note-settle-open').onclick=null;
   option.replaceChildren();renderInstitutionSelect(option,null);
   clearNote();noteForm.reset();noteAccount.replaceChildren(new Option('Selecione a conta',''));
   form.hidden=true;
   for(const id of ['portfolio-summary','portfolio-history','invest-fields','invest-result','invest-history',
     'portfolio-balance-items','portfolio-balance-cutoff','portfolio-balance-net','portfolio-balance-status',
     'portfolio-valuation-chart','portfolio-valuation-rows','portfolio-valuation-status',
     'note-history-rows','note-history-status','note-detail-title','note-detail-context',
     'note-detail-groups','note-settle-name','note-settle-account','note-settle-trade','note-settle-day',
     'note-settle-net','note-settle-matches','note-settle-status']){
     byId(id).replaceChildren();
   }
 });
 const cashKinds={'Aplicação':'transfer','Resgate':'transfer','Rendimento':'income','Perda':'expense','Transferência':'transfer','Custos operacionais':'expense','IR':'expense','IOF':'expense','Custódia':'expense','Juros':'income'};
 let selectedAccount,cashRequest=0;
 function chooseAccount(){
   cashRequest++;byId('portfolio-next').disabled=false;option.setCustomValidity('');
   selectedAccount=null;label.textContent='Escolha a conta';option.replaceChildren(new Option('Selecione',''));
   for(const a of portfolioAccounts.filter(a=>a.active&&['checking','brokerage','investment'].includes(a.account_type)))option.add(new Option(a.name,a.id));
   renderInstitutionSelect(option);
 }
 option.addEventListener('change',()=>renderInstitutionSelect(option,selectedAccount?null:portfolioAccounts.find(item=>String(item.id)===option.value)));
 byId('portfolio-cash').onclick=()=>{chooseAccount();wizard.showModal();};
 byId('portfolio-back').onclick=()=>{if(selectedAccount)chooseAccount();else wizard.close();};
 byId('portfolio-next').onclick=async()=>{
   if(!option.value){option.focus();return;}
   if(!selectedAccount){
     selectedAccount=option.value;label.textContent='Escolha a operação';
     option.replaceChildren(new Option('Selecione',''),...Object.keys(cashKinds).map(n=>new Option(n,n)));
     renderInstitutionSelect(option);option.focus();return;
   }
   const operation=option.value,scope=workspace,account=selectedAccount,request=++cashRequest;
   const currentRequest=()=>request===cashRequest&&workspace===scope&&wizard.open&&selectedAccount===account&&option.value===operation;
   const next=byId('portfolio-next');
   next.disabled=true;option.setCustomValidity('');
   let source;
   try{
     source=await api('/api/workspaces/'+scope+'/investment-cash-account/'+account);
     if(!currentRequest())return;
   }catch(error){
     if(currentRequest()){option.setCustomValidity(error.message);option.reportValidity();}
     return;
   }finally{if(request===cashRequest)next.disabled=false;}
   wizard.close();openEntry();
   const fields=byId('entry-form').elements;
   fields.kind.value=cashKinds[operation];fields.kind.dispatchEvent(new Event('change'));
   if(operation==='Aplicação'&&!source.bank_id)fields.account_id.value='';
   else if(operation==='Aplicação')selectEntryAccount(fields.account_id,source.bank_id,source.bank_name);
   else selectEntryAccount(fields.account_id,source.account_id,source.name);
   if(fields.kind.value==='transfer'){
     if(operation==='Aplicação')selectEntryAccount(fields.destination_id,source.account_id,source.name);
     else if(operation==='Resgate'&&source.bank_id)selectEntryAccount(fields.destination_id,source.bank_id,source.bank_name);
     else fields.destination_id.value='';
   }
   fields.description.value=operation;
 };
 byId('portfolio-manage').onclick=async()=>{
   if(byId('invest-open').hidden)return;
   const request=++managementRequest;
   choice.closest('label').hidden=false;byId('invest-title').textContent='Investimentos';
   owner=workspace;data=null;accounts=[];fundForm=disposalForm=null;form.hidden=true;choice.disabled=true;
   form.querySelector('.primary').disabled=false;
   byId('invest-history').replaceChildren();byId('invest-result').textContent='';dialog.showModal();
   try{await load(request);}
   catch(error){if(current(request))byId('invest-result').textContent=error.message;}
   finally{if(current(request))choice.disabled=false;}
 };
 byId('invest-close').onclick=()=>dialog.close();
 byId('investment-cancel-application').onclick=()=>dialog.close();
 form.onsubmit=async event=>{
   const request=managementRequest;
   event.preventDefault();if(!current(request)||!data)return;
   if(choice.value==='fund-new'){await fundForm.submit();return;}
   if(choice.value==='investment-exit'||choice.value==='payout-new'){await disposalForm.submit();return;}
   if(choice.value==='positions-import'){if(positionsImport)await positionsImport.submit();return;}
   const mode=choice.value,v=Object.fromEntries(new FormData(form)),account=accounts.find(a=>String(a.id)===v.account);
   const draft=JSON.stringify(v);
   const sameDraft=()=>current(request)&&choice.value===mode&&
     JSON.stringify(Object.fromEntries(new FormData(form)))===draft;
   const sameSelection=()=>current(request)&&(mode!=='cash'||
     form.elements.account.value===v.account&&form.elements.month.value===v.month);
   if(mode.startsWith('account-')){dialog.close();if(mode==='account-archive')openAccountArchive(account);else{openAccount(mode==='account-new'?null:account);if(mode==='account-new')byId('account-form').elements.account_type.value='investment';}return;}
   const status=byId('invest-result'),button=form.querySelector('.primary');button.disabled=true;choice.disabled=true;
   try{
     if(mode==='cash'){
       const r=await api('/api/workspaces/'+owner+'/statement/'+v.month+'?account_id='+v.account);
       if(!sameSelection())return;
       status.replaceChildren();
       for(const [label,amount] of [['Saldo anterior',r.summary.previous],['Receitas',r.summary.income],['Despesas',-Math.abs(r.summary.expense)],['Transferências recebidas',r.summary.transfer_in],['Transferências enviadas',-Math.abs(r.summary.transfer_out)],['Saldo final',r.summary.final]]){
         const line=document.createElement('p'),value=document.createElement('span');
         line.append(label+' ');balanceText(amount,value);line.append(value);status.append(line);
       }
       return;
     }
     if(mode==='portfolio-link')v.revision=String(data.portfolios.find(p=>String(p.account)===v.account)?.revision||0);
     if(['asset-edit','asset-archive'].includes(mode))v.revision=String(data.assets.find(a=>String(a.id)===v.asset).revision);
     // 1.0089 r7: comprovante do evento (PDF ou imagem), enviado junto com o registro.
     if(mode==='event-add'){const file=form.elements.event_file?.files?.[0];delete v.event_file;if(file){if(file.size>2*1024*1024)throw Object.assign(new Error('Selecione um comprovante de até 2 MB.'),{field:'event_file'});v.attachment=await encodeReceipt(file);}}
     const next=JSON.stringify([owner,mode,v]);if(next!==signature){signature=next;key=crypto.randomUUID();}
     if(mode==='position-add'&&positionExtra){
       const path='/api/workspaces/'+owner+'/',title=positionExtra.title(),fresh=title?null:positionExtra.newAsset(),byValue=positionExtra.byValue();
       let asset=v.asset;
       if(title){
         if(!byValue.value)throw new Error('Informe o valor da posição na data.');
         await api(path+'title-position-add',{account:v.account,day:v.day,...title,value:byValue.value,applied:byValue.applied||'',request_key:key+'-titulo'});
       }
       else if(fresh){
         if(!fresh.name){positionExtra.focusName();throw new Error('Informe o nome do ativo novo.');}
         const assetKey=JSON.stringify([owner,fresh]);
         asset=positionExtra.created(assetKey);
         if(!asset){
           const body={name:fresh.name,asset_class:fresh.asset_class,request_key:key+'-ativo'};
           if(fresh.ticker)body.ticker=fresh.ticker;
           const made=await api(path+'asset-add',body);
           asset=String(made.asset_id);positionExtra.created(assetKey,asset);
         }
       }
       if(!title){
       const position={account:v.account,asset,day:v.day,quantity:byValue?'1':v.quantity,request_key:key+'-posicao'};
       const average=byValue?byValue.applied:v.average_price;
       if(average)position.average_price=average;
       if(byValue&&!byValue.value)throw new Error('Informe o valor da posição na data.');
       await api(path+'position-add',position);
       if(byValue)await api(path+'quote-add',{asset,day:v.day,price:byValue.value,source:'Posição informada pelo usuário',request_key:key+'-valor'});
       }
     }
     else if(mode==='asset-add'){
       const path='/api/workspaces/'+owner+'/',position={account:v.pos_account,day:v.pos_day,quantity:v.pos_quantity,average_price:v.pos_average_price};
       const assetBody={...v,request_key:key};
       for(const name of ['pos_account','pos_day','pos_quantity','pos_average_price'])delete assetBody[name];
       // r47: avisa quando já existe um ativo com nome igual ou parecido; a pessoa decide.
       {const pair=likelyAssetDuplicates([{id:-1,name:v.name,ticker:v.ticker,isin:v.isin,active:true},...(data.assets||[]).filter(a=>a.active)],[]).find(p=>p.some(a=>a.id===-1));
        const known=pair&&pair.find(a=>a.id!==-1);
        if(known&&!confirm('Já existe "'+known.name+'", que parece ser o mesmo ativo.\n\nOK cria outro cadastro mesmo assim. Cancelar volta para você usar o existente.'))
          throw Object.assign(new Error('Cadastro não criado: use o ativo existente '+known.name+'.'),{field:'name'});}
       const made=await api(path+'asset-add',assetBody);
       if(position.account){
         const body={account:position.account,asset:String(made.asset_id),day:position.day,quantity:position.quantity||'0',request_key:key+'-posicao'};
         if(position.average_price)body.average_price=position.average_price;
         try{await api(path+'position-add',body);}
         catch(error){error.message='Ativo cadastrado, mas a posição inicial não foi registrada: '+error.message+' Use Posições no ativo para informar.';throw error;}
       }
     }
     else await api('/api/workspaces/'+owner+'/'+mode,{...v,request_key:key});
     if(!current(request))return;
     status.textContent='';
     try{
       await load(request,sameDraft);
       if(signature===next)signature=null;
       if(mode==='position-add'&&current(request))status.textContent='Posição inicial registrada, sem lançamento no Extrato. Confira em Carteira.';
       if(mode==='asset-add'&&current(request))status.textContent=v.pos_account?'Ativo e posição inicial registrados, sem lançamento no Extrato.':'Ativo cadastrado.';
     }catch{
       if(current(request))status.textContent='Registro salvo. Não foi possível atualizar o cadastro agora.';
     }
     if(mode==='event-add'&&v.event_type==='subscription'&&current(request))offerSubscriptionPayment(v,status);
   }catch(e){
     if(mode==='cash'?sameSelection():sameDraft()){
       status.textContent=e.message;
       if(e.field)form.elements.namedItem(e.field)?.focus?.();
     }
   }finally{if(current(request)){button.disabled=false;choice.disabled=false;}}
 };
}

// Preserve the logical cell indexes used by editing, selection and totals.
function configureTableHeaders(table){
  if(table.closest('#investments-view, #invest-dialog'))return;
  const row=table.tHead?.rows[0];
  if(!row||row.dataset.columnTools)return;
  const heads=Array.from(row.cells);
  if(heads.some(h=>h.colSpan!==1 || h.rowSpan!==1))return;
  row.dataset.columnTools='true';
  const invoice=table.id==='card-statement';
  const key=table.id || table.closest('[id]')?.id;
  const labels=heads.map(h=>h.textContent.trim());
  const columnLabel=i=>heads[i].querySelector('[data-column-label]')?.textContent || labels[i];
  const ledger=table.id==='entries';
  const purchaseHistoryTable=table.id==='card-purchases';
  const invoiceHistoryTable=table.id==='card-invoices';
  const cardPaymentTable=table.id==='card-payment-table';
  const dragHeaders=ledger||invoice||purchaseHistoryTable||invoiceHistoryTable||cardPaymentTable;
  const contactIndex=ledger?heads.findIndex(head=>head.classList.contains('entry-contact')):-1;
  const defaultOrder=invoice?[0,1,10,11,8,2,3,4,5,6,7,9,...heads.slice(12).map((_,i)=>i+12)]:heads.map((_,i)=>i);
  function placeLedgerContact(indices){
    indices.splice(indices.indexOf(2)+1,0,contactIndex);
    return indices;
  }
  if(contactIndex>=0){defaultOrder.splice(contactIndex,1);placeLedgerContact(defaultOrder);}
  const invoiceActions=invoice?labels.indexOf('Ações'):-1;
  // 08/12/2026: a largura mínima respeita o título da coluna (evita "Va"/"Sal" com larguras salvas no navegador).
  const labelWidth=i=>{const title=heads[i]?.querySelector('.draggable-column-title');return title&&title.offsetWidth?Math.ceil(title.scrollWidth)+30:0;};
  // 08/12/2026: a coluna de ações do Extrato cabe todos os ícones da linha mais cheia (o IR da nota tem 5 e o último ficava escondido).
  const ledgerActionsWidth=i=>{if(!(ledger||invoice)||!heads[i]?.classList.contains('table-actions'))return 0;let most=0,width=24;for(const body of table.tBodies)for(const line of body.rows){const cell=line.cells.length===heads.length?line.cells[i]:null;if(!cell)continue;const buttons=cell.querySelectorAll('button');if(buttons.length>most){most=buttons.length;width=Math.max(24,Math.ceil(buttons[0].getBoundingClientRect().width)||24);}}return most?most*width+12:0;};
  const minColumnWidth=i=>Math.max(i===invoiceActions?106:55,labelWidth(i),ledgerActionsWidth(i));
  const cardWidths={0:105,2:100,3:95,4:65,5:95,6:95,7:142,8:94,10:125,11:125};
  let order=defaultOrder.slice(),sizes={},hiddenColumns=new Set();
  const queries=new Map();
  const storageLabels=heads.map((head,i)=>head.dataset.columnStorageLabel||labels[i]);
  const storage=()=>JSON.stringify(['terakron.columns',workspace,key,storageLabels]);
  const previousInvoiceStorage=()=>JSON.stringify([
    'terakron.columns',workspace,key,
    storageLabels.filter((_,i)=>i!==10&&i!==11).map((label,i)=>i===1?'Descrição e categoria':label)
  ]);
  function savedLayout(){
    const saved=JSON.parse(localStorage.getItem(storage()));
    if(!saved&&contactIndex>=0){
      const keys=labels.filter((_,index)=>index!==contactIndex);
      const old=JSON.parse(localStorage.getItem(JSON.stringify(['terakron.columns',workspace,key,keys])));
      if(!Array.isArray(old?.order)||old.order.length!==heads.length-1)return null;
      const shift=index=>index>=contactIndex?index+1:index;
      return {order:placeLedgerContact(old.order.map(shift)),
        sizes:Object.fromEntries(Object.entries(old.sizes||{}).map(([index,width])=>[shift(Number(index)),width])),
        hidden:Array.isArray(old.hidden)?old.hidden.map(shift):[]};
    }
    if(saved||!invoice)return saved;
    const previous=JSON.parse(localStorage.getItem(previousInvoiceStorage()));
    if(!Array.isArray(previous?.order)||previous.order.length!==heads.length-2)return null;
    const shifted=i=>i>=10?i+2:i;
    const migrated=previous.order.map(shifted);
    migrated.splice(migrated.indexOf(1)+1,0,10,11);
    return {
      order:migrated,
      sizes:Object.fromEntries(Object.entries(previous.sizes||{}).map(([i,width])=>[shifted(Number(i)),width])),
      hidden:Array.isArray(previous.hidden)?previous.hidden.map(shifted):[]
    };
  }
  const uid='ct'+(++configureTableHeaders.sequence);
  table.dataset.tableTools=uid;
  function save(){try{localStorage.setItem(storage(),JSON.stringify({order,sizes,hidden:[...hiddenColumns]}));}catch{}}
  function visibleColumns(){
    const singleAccount=ledger&&table.classList.contains('single-account');
    return order.filter(i=>!hiddenColumns.has(i)&&!heads[i].hidden&&!(singleAccount&&i===3));
  }
  function applyColumnWidths(visible){
    const tracks=visible.map(i=>{
      if(sizes[i]){const min=minColumnWidth(i);return 'minmax('+min+'px,'+Math.max(min,sizes[i])+'px)';}
      if(heads[i].classList.contains('bulk-selection-cell'))return '38px';
      if(invoice)return cardWidths[i]?cardWidths[i]+'px':'minmax(175px,1fr)';
      if(ledger&&i===1)return 'minmax(160px,2fr)';
      if(purchaseHistoryTable&&i===1)return 'minmax(155px,2fr)';
      if(cardPaymentTable&&i===0)return 'minmax(155px,2fr)';
      const actions=ledgerActionsWidth(i);if(actions>80)return 'minmax('+actions+'px,1fr)';
      return 'minmax(80px,1fr)';
    });
    table.style.setProperty('--column-tracks',tracks.join(' '));
  }
  function layout(){
    const enabled=invoice||contactIndex>=0||hiddenColumns.size>0||Object.keys(sizes).length>0||order.some((id,i)=>id!==defaultOrder[i]);
    table.classList.toggle('columns-adjusted',enabled);
    if(contactIndex>=0)table.classList.toggle('contact-in-description',hiddenColumns.has(contactIndex));
    for(const line of [row,...Array.from(table.tBodies).flatMap(body=>Array.from(body.rows))]){
      if(line.cells.length===heads.length)Array.from(line.cells).forEach((cell,i)=>cell.classList.toggle('column-user-hidden',hiddenColumns.has(i)));
    }
    if(!enabled)return;
    const visible=visibleColumns();
    applyColumnWidths(visible);
    for(const line of [row,...Array.from(table.tBodies).flatMap(body=>Array.from(body.rows))]){
      if(line.cells.length!==heads.length)continue;
      for(let i=0;i<heads.length;i++){
        const position=visible.indexOf(i);
        if(position<0)line.cells[i].style.removeProperty('--column-position');
        else line.cells[i].style.setProperty('--column-position',String(position+1));
      }
    }
  }
  function resizeColumn(i,width){
    const next=Math.min(750,Math.max(minColumnWidth(i),Math.round(width)));
    if(sizes[i]===next)return;
    sizes[i]=next;
    if(dragHeaders&&table.classList.contains('columns-adjusted'))applyColumnWidths(visibleColumns());
    else layout();
  }
  function clearColumnQueries(){
    queries.clear();row.querySelectorAll('.column-query').forEach(i=>{i.value='';i.hidden=true;});
  }
  function restore(){
    clearColumnQueries();
    order=defaultOrder.slice();sizes={};hiddenColumns=new Set();
    try{
      const saved=savedLayout();
      if(saved?.order?.length===heads.length&&defaultOrder.every(i=>saved.order.includes(i))){
        hiddenColumns=new Set((Array.isArray(saved.hidden)?saved.hidden:[]).filter(i=>configurable(i)));
        order=saved.order;sizes=Object.fromEntries(Object.entries(saved.sizes||{}).filter(([i,n])=>defaultOrder.includes(Number(i))&&Number.isInteger(n)&&n>=55&&n<=750));
      }
    }catch{}
    layout();
    filterRows();
  }
  function filterRows(notify=true){
    let changed=false;
    for(const body of table.tBodies)for(const r of body.rows){
      if(r.hasAttribute('data-rule-line'))continue;
      if(r.cells.length!==heads.length)continue;
      const excluded=!r.hasAttribute('data-review-required')&&Array.from(queries).some(([i,q])=>{
        const cell=r.cells[i];
        return !(cell.textContent+' '+(cell.dataset.extraSearch||'')).toLocaleLowerCase('pt-BR').includes(q);
      });
      if(r.classList.contains('column-filtered')!==excluded){
        r.classList.toggle('column-filtered',excluded);
        changed=true;
      }
    }
    if(notify&&changed&&key==='import-preview')table.dispatchEvent(new Event('terakron:column-filter'));
  }
  if(key==='import-preview'){
    table.addEventListener('terakron:apply-column-filters',()=>filterRows(false));
    table.addEventListener('terakron:clear-column-filters',()=>{
      clearColumnQueries();filterRows(false);
    });
  }
  function enableResize(h,i){
    h.classList.add('resizable-column');
    h.tabIndex=0;
    h.title += (h.title?' · ':'')+columnWidthHint;
    h.onkeydown=e=>{
      if(e.target!==h||!e.altKey||!['ArrowLeft','ArrowRight'].includes(e.key))return;
      const direction=e.key==='ArrowLeft'?-1:1;
      if(dragHeaders&&!e.shiftKey){
        if(!movableHeaderColumn(i))return;
        e.preventDefault();
        const visible=order.filter(movableHeaderColumn);
        const adjacent=visible[visible.indexOf(i)+direction];
        if(adjacent!==undefined)moveHeaderColumn(i,adjacent);
        return;
      }
      if(!e.shiftKey)return;
      e.preventDefault();
      resizeColumn(i,h.offsetWidth+direction*12);
      save();
    };
    const grip=document.createElement('span');grip.className='column-grip';grip.title='Ajustar largura';h.append(grip);
    grip.onpointerdown=e=>{
      if(e.button!==0)return;e.preventDefault();
      const width=h.offsetWidth,start=e.clientX;grip.setPointerCapture(e.pointerId);
      grip.onpointermove=event=>resizeColumn(i,width+event.clientX-start);
      grip.onlostpointercapture=()=>{grip.onpointermove=null;save();};
    };
  }
  heads.forEach((h,i)=>{
    if(i===invoiceActions){enableResize(h,i);return;}
    if(h.hidden||!labels[i]||h.querySelector('input,button')||labels[i]==='Ações'||labels[i]==='Importar')return;
    const button=document.createElement('button');button.type='button';button.className='column-filter-button';
    button.textContent='⌕';button.title='Filtrar por '+labels[i];button.setAttribute('aria-label',button.title);
    const invoiceFilter=invoice && ({1:'search',3:'filter'})[i];
    if(invoiceFilter){
      button.title=i===1?'Buscar descrição em toda a fatura':'Filtrar status em toda a fatura';
      button.setAttribute('aria-label',button.title);
      button.onclick=()=>byId('invoice-'+invoiceFilter+'-open').click();
      h.append(button);
    }else{
    const field=document.createElement('input');field.type='search';field.className='column-query';field.hidden=true;field.setAttribute('aria-label',button.title);
    button.onclick=()=>{field.hidden=!field.hidden;if(!field.hidden)field.focus();};
    const statementColumn=ledger && (i===contactIndex?'column_contact':
      ['column_date','description','column_category','column_account','column_status','column_amount','column_balance'][i]);
    const invoiceColumn=invoice && ({0:'day_query',2:'due_query',4:'installment_query',5:'amount_query',6:'balance_query',8:'kind_query',9:'card_query',10:'category_query',11:'contact_query'})[i];
    const paymentColumn=table.id==='card-payment-table' && ['origin_query','invoice_query','amount_query'][i];
    const purchaseColumn=table.id==='card-purchases'&&['day_query','description_query','state_query','installment_query','amount_query'][i];
    const noteColumn=key==='note-history'&&['number_query','broker_query','day_query','settlement_query','net_query'][i];
    const searchColumn=table.id==='movement-search-results'&&
      ['column_day','column_description','column_account','column_category','column_state','column_amount'][i];
    if(!statementColumn && !invoiceColumn && !paymentColumn&&!purchaseColumn&&!noteColumn&&!searchColumn){
      button.title += ' nas linhas carregadas';
      button.setAttribute('aria-label',button.title);
      field.setAttribute('aria-label',button.title);
      field.placeholder='Linhas carregadas';
    }
    if(invoiceColumn){
      const isDate=i===0 || i===2;
      field.maxLength=isDate?10:160;
      if(isDate)field.inputMode='numeric';
      invoiceColumnFields.set(invoiceColumn,field);
      field.oninput=()=>{
        if(isDate)field.value=field.value.replace(/[^0-9/]/g,'');
        const query=field.value.trim();
        if(query)invoiceColumnQueries.set(invoiceColumn,query);
        else invoiceColumnQueries.delete(invoiceColumn);
        clearTimeout(cardSearchTimer);
        cardSearchTimer=setTimeout(()=>loadCardInvoiceStatement(),350);
      };
      const reset=()=>{field.value='';invoiceColumnQueries.delete(invoiceColumn);clearTimeout(cardSearchTimer);};
      byId('card-statement-clear').addEventListener('click',reset,{capture:true});
      window.addEventListener('terakron:workspace',reset);
    }else if(paymentColumn){
      field.maxLength=160;
      paymentHistoryFields.set(paymentColumn,field);
      field.oninput=()=>{
        const query=field.value.trim();
        if(query)paymentHistoryQueries.set(paymentColumn,query);
        else paymentHistoryQueries.delete(paymentColumn);
        resetPaymentHistoryRequest();
        table.tBodies[0].replaceChildren();
        byId('card-payment-more').disabled=true;
        const scope=workspace,card=byId('card-select').value;
        clearTimeout(paymentHistoryFilterTimer);
        paymentHistoryFilterTimer=setTimeout(()=>{
          if(scope===workspace&&card===byId('card-select').value)loadPaymentHistory();
        },250);
      };
      window.addEventListener('terakron:workspace',()=>{
        field.value='';paymentHistoryQueries.delete(paymentColumn);clearTimeout(paymentHistoryFilterTimer);
      });
    }else if(purchaseColumn){
      field.maxLength=160;
      purchaseHistoryFields.set(purchaseColumn,field);
      field.oninput=()=>{
        const query=field.value.trim();
        if(query)purchaseHistoryQueries.set(purchaseColumn,query);
        else purchaseHistoryQueries.delete(purchaseColumn);
        const cardId=byId('card-select').value;
        const history=resetPurchaseHistoryRequest(cardId);
        table.tBodies[0].replaceChildren();
        byId('card-purchases-more').hidden=true;
        clearTimeout(purchaseHistoryFilterTimer);
        purchaseHistoryFilterTimer=setTimeout(()=>{
          if(purchaseHistory===history)void loadMoreCardPurchases();
        },250);
      };
      window.addEventListener('terakron:workspace',()=>{
        field.value='';purchaseHistoryQueries.delete(purchaseColumn);
        clearTimeout(purchaseHistoryFilterTimer);
      });
    }else if(searchColumn){
      field.maxLength=160;
      movementSearchColumns.set(searchColumn,field);
      field.oninput=()=>{
        searchGeneration++;
        searchCursor=null;
        searchQuery=null;
        byId('movement-search-more').hidden=true;
        clearTimeout(movementSearchColumnTimer);
        movementSearchColumnTimer=setTimeout(()=>{if(searchDialog.open)void runMovementSearch(false,true);},250);
      };
    }else if(noteColumn){
      field.maxLength=160;
      field.dataset.noteHistoryFilter=noteColumn;
      field.oninput=()=>table.closest('#note-history').dispatchEvent(new CustomEvent(
        'terakron:note-history-filter',{detail:field}));
    }else if(statementColumn){
      field.maxLength=160;
      statementColumnFields.set(statementColumn,field);
      field.oninput=()=>{
        const query=field.value.trim();
        if(query)statementColumnQueries.set(statementColumn,query);
        else statementColumnQueries.delete(statementColumn);
        clearTimeout(statementColumnTimer);
        statementColumnTimer=setTimeout(refresh,250);
      };
      window.addEventListener('terakron:workspace',()=>{
        field.value='';
        statementColumnQueries.delete(statementColumn);
        clearTimeout(statementColumnTimer);
      });
    }else{
      field.oninput=()=>{const q=field.value.trim().toLocaleLowerCase('pt-BR');if(q)queries.set(i,q);else queries.delete(i);filterRows();};
    }
    h.append(button,field);
    }
    enableResize(h,i);
  });
  function configurable(i){
    return Number.isInteger(i)&&i!==invoiceActions&&heads[i]?.classList.contains('resizable-column');
  }
  function columnAvailable(i){
    return configurable(i)&&!heads[i].hidden&&!(ledger&&i===3&&table.classList.contains('single-account'));
  }
  function moveColumn(indices,from,to,eligible){
    const movable=indices.filter(eligible);
    const target=movable.indexOf(to);
    movable.splice(movable.indexOf(from),1);
    movable.splice(target,0,from);
    let next=0;
    return indices.map(i=>eligible(i)?movable[next++]:i);
  }
  function movableHeaderColumn(i){
    return columnAvailable(i)&&!hiddenColumns.has(i);
  }
  function moveHeaderColumn(from,to){
    order=moveColumn(order,from,to,movableHeaderColumn);
    layout();
    save();
  }
  if(dragHeaders){
    let dragged=null;
    const clearDrop=()=>heads.forEach(head=>head.removeAttribute('data-column-drop'));
    for(const [i,h] of heads.entries()){
      if(!configurable(i))continue;
      const title=h.querySelector('[data-column-label],#entry-balance-label')||document.createElement('span');
      if(!title.parentElement){
        const text=Array.from(h.childNodes).filter(node=>node.nodeType===Node.TEXT_NODE&&node.textContent.trim());
        if(!text.length)continue;
        h.insertBefore(title,text[0]);
        title.append(...text);
      }
      title.classList.add('draggable-column-title');
      title.draggable=true;
      title.title='Arraste para mover. Alt + seta move a coluna.';
      title.ondragstart=event=>{
        if(!movableHeaderColumn(i)){event.preventDefault();return;}
        dragged=i;
        event.dataTransfer.effectAllowed='move';
        event.dataTransfer.setData('text/plain',columnLabel(i));
      };
      title.ondragend=()=>{dragged=null;clearDrop();};
      h.ondragover=event=>{
        if(dragged===null||dragged===i||!movableHeaderColumn(i))return;
        event.preventDefault();
        event.dataTransfer.dropEffect='move';
        clearDrop();
        h.dataset.columnDrop=order.indexOf(dragged)<order.indexOf(i)?'after':'before';
      };
      h.ondragleave=event=>{if(!h.contains(event.relatedTarget))h.removeAttribute('data-column-drop');};
      h.ondrop=event=>{
        if(dragged===null)return;
        event.preventDefault();
        if(dragged!==i&&movableHeaderColumn(dragged)&&movableHeaderColumn(i))moveHeaderColumn(dragged,i);
        dragged=null;
        clearDrop();
      };
    }
  }
  const gear=document.createElement('button');
  gear.type='button';gear.className='icon column-settings';gear.textContent='⚙';
  gear.title='Configurar colunas';gear.setAttribute('aria-label',gear.title);
  gear.setAttribute('aria-haspopup','dialog');
  const toolbar=ledger?byId('movement-search-open').parentElement:invoice?byId('invoice-search-open').parentElement:null;
  if(toolbar)toolbar.prepend(gear);
  else if(key==='import-preview')table.parentElement.before(gear);
  else table.insertAdjacentElement('beforebegin',gear);
  gear.onclick=()=>{
    const dialog=document.createElement('dialog');
    dialog.className='column-settings-dialog';
    dialog.innerHTML='<div class="row statement-header"><h2>Colunas da página</h2><button type="button" aria-label="Fechar">×</button></div><p>Marque as colunas visíveis. Arraste para ordenar ou use as setas.</p><div class="column-choices"></div><div class="actions"><button type="button">Restaurar padrão</button><button type="button">Cancelar</button><button type="button" class="primary">Aplicar</button></div>';
    dialog.setAttribute('aria-labelledby',uid+'-title');
    dialog.querySelector('h2').id=uid+'-title';
    let draft=order.slice(),hidden=new Set(hiddenColumns),resetWidths=false,moving=null;
    const choices=dialog.querySelector('.column-choices');
    const eligible=columnAvailable;
    function move(i,j){
      if(i===j||!eligible(i)||!eligible(j))return;
      draft=moveColumn(draft,i,j,eligible);
      render();
      choices.querySelector('[data-id="'+i+'"] input').focus();
    }
    function render(){
      choices.replaceChildren();
      const ids=draft.filter(eligible);
      ids.forEach((id,n)=>{
        const item=document.createElement('div');item.className='column-choice';item.dataset.id=id;
        item.innerHTML='<span draggable="true" title="Arrastar">⠿</span><label><input type="checkbox"></label><button type="button">↑</button><button type="button">↓</button>';
        item.querySelector('label').append(document.createTextNode(columnLabel(id)));
        const check=item.querySelector('input');check.checked=!hidden.has(id);
        check.onchange=()=>{if(check.checked)hidden.delete(id);else hidden.add(id);};
        item.firstChild.ondragstart=e=>{moving=id;e.dataTransfer.setData('text/plain',String(id));};
        item.firstChild.ondragend=()=>{moving=null;};
        item.ondragover=e=>{if(moving!==null)e.preventDefault();};
        item.ondrop=e=>{e.preventDefault();if(moving!==null)move(moving,id);moving=null;};
        item.querySelectorAll('button').forEach((btn,k)=>{
          const adjacent=ids[n+(k?1:-1)];
          btn.disabled=adjacent===undefined;
          btn.setAttribute('aria-label','Mover '+columnLabel(id)+(k?' para baixo':' para cima'));
          btn.onclick=()=>move(id,adjacent);
        });
        choices.append(item);
      });
    }
    const [close,reset,cancel,apply]=dialog.querySelectorAll('button');
    close.onclick=cancel.onclick=()=>dialog.close();
    reset.onclick=()=>{draft=defaultOrder.slice();hidden.clear();resetWidths=true;render();};
    apply.onclick=()=>{
      for(const i of hidden){
        const field=heads[i].querySelector('.column-query');
        if(!field?.value)continue;
        field.value='';
        field.hidden=true;
        field.dispatchEvent(new Event('input',{bubbles:true}));
      }
      order=draft;hiddenColumns=hidden;
      if(resetWidths)sizes={};
      layout();save();dialog.close();
    };
    dialog.onclose=()=>{dialog.remove();gear.focus();};
    render();document.body.append(dialog);dialog.showModal();
  };
  new MutationObserver(()=>{layout();if(queries.size)filterRows();}).observe(table,{childList:true,subtree:true});
  if(ledger)new MutationObserver(layout).observe(table,{attributes:true,attributeFilter:['class']});
  window.addEventListener('terakron:workspace',restore);
  restore();
}
configureTableHeaders.sequence=0;
document.querySelectorAll('table').forEach(configureTableHeaders);

{
  const list=byId('support-list'),editor=byId('support-editor'),form=byId('support-form');
  const rows=byId('support-rows'),more=byId('support-more'),status=byId('support-status');
  let cursor='',requestKey='',generation=0;
  const states={open:'Aberto',in_progress:'Em atendimento',awaiting_user:'Aguardando resposta',resolved:'Resolvido',closed:'Fechado'};
  const types={problem:'Problema',question:'Dúvida',suggestion:'Sugestão'};
  async function refresh(append=false,notice=''){
    const current=++generation;
    more.disabled=true;
    if(!append){rows.replaceChildren();cursor='';more.hidden=true;}
    try{
      const data=await api('/api/beta/support-list',{cursor});
      if(current!==generation||!list.open)return;
      for(const item of data.rows){
        const li=document.createElement('li'),detail=document.createElement('details'),title=document.createElement('summary'),message=document.createElement('p');
        title.textContent=[item.protocol,item.subject,states[item.status]||item.status].join(' · ');
        message.textContent=types[item.ticket_type]+' · '+item.message;
        detail.append(title,message);li.append(detail);rows.append(li);
      }
      cursor=data.next_cursor;more.hidden=!cursor;
      status.textContent=notice||(rows.children.length?'':'Nenhum chamado aberto.');
    }catch(error){if(current===generation)status.textContent=[notice,error.message].filter(Boolean).join(' ');}
    finally{if(current===generation)more.disabled=false;}
  }
  byId('support-open').onclick=()=>{list.showModal();refresh();};
  byId('support-close').onclick=()=>list.close();
  more.onclick=()=>refresh(true);
  byId('support-new').onclick=()=>{requestKey||=crypto.randomUUID();editor.showModal();};
  byId('support-cancel').onclick=()=>editor.close();
  list.addEventListener('close',()=>{generation++;rows.replaceChildren();status.textContent='';cursor='';form.reset();requestKey='';byId('support-error').textContent='';});
  byId('app-help-dialog').addEventListener('close',()=>{editor.close();list.close();});
  form.onsubmit=async event=>{
    event.preventDefault();
    const submit=form.querySelector('[type=submit]'),attempt=requestKey;
    if(submit.disabled)return;
    submit.disabled=true;
    try{
      const saved=await api('/api/beta/support-create',{...Object.fromEntries(new FormData(form)),request_key:attempt});
      if(requestKey!==attempt||!list.open)return;
      requestKey='';form.reset();byId('support-error').textContent='';editor.close();
      await refresh(false,'Chamado registrado com o protocolo '+saved.protocol+'.');
    }catch(error){if(requestKey===attempt)byId('support-error').textContent=error.message;}
    finally{submit.disabled=false;}
  };
}

{
  const queue=byId('support-queue'),trigger=byId('support-queue-open'),help=byId('app-help-open'),next=byId('support-queue-next');
  const badge=document.createElement('button');badge.type='button';badge.hidden=true;help.before(badge);
  const scope=byId('support-queue-scope');
  const states={in_progress:'Em atendimento',awaiting_user:'Aguardando resposta',resolved:'Resolvido',closed:'Fechado'};
  const nextStates={in_progress:['awaiting_user','resolved'],awaiting_user:['in_progress','resolved'],resolved:['in_progress','closed'],closed:[]};
  let cursor='',epoch=0,indicatorGeneration=0,operator;

  async function indicator(){
    const owner=workspace,version=++indicatorGeneration;
    if(!owner||document.hidden||help.hidden)return;
    try{
      const result=await api('/api/beta/support-indicator',{});
      if(owner!==workspace||version!==indicatorGeneration)return;
      operator=result.operator;
      trigger.hidden=!result.operator;
      trigger.textContent='Chamados de suporte · '+(result.open_count||0)+' novos';
      badge.hidden=!result.operator;badge.textContent='Chamados ('+(result.open_count||0)+')';
      if(result.operator)help.title=trigger.textContent;
    }catch{if(owner===workspace&&version===indicatorGeneration){operator=undefined;trigger.hidden=true;badge.hidden=true;}}
  }
  async function show(append=false){
    const version=++epoch,rows=byId('support-queue-rows'),status=byId('support-queue-count');
    next.disabled=true;
    if(!append){cursor='';rows.replaceChildren();next.hidden=true;}
    try{
      const data=await api('/api/beta/support-queue',{cursor,scope:scope.value});
      if(version!==epoch||!queue.open)return;
      status.textContent=scope.value==='open'?data.open_count+' chamado(s) novo(s)':!append&&!data.rows.length?'Nenhum chamado atribuído a você.':'';
      for(const r of data.rows){
        const li=document.createElement('li'),subject=document.createElement('strong'),description=document.createElement('p'),claim=document.createElement('button');
        subject.textContent=r.protocol+' · '+r.subject;description.textContent=r.message;claim.textContent='Assumir chamado';
        claim.onclick=async()=>{claim.disabled=true;try{await api('/api/beta/support-claim',{protocol:r.protocol});if(version===epoch&&queue.open){scope.value='assigned';await show();}await indicator();}catch(e){status.textContent=e.message;claim.disabled=false;}};
        li.append(subject);
        if(r.login_email){const email=document.createElement('p');email.textContent='E-mail informado: '+r.login_email;li.append(email);}
        li.append(description);
        if(scope.value==='open'){
          li.append(claim);
        }else{
          const label=document.createElement('label'),select=document.createElement('select'),save=document.createElement('button');
          label.append('Situação',select);
          select.setAttribute('aria-label','Situação de '+r.protocol);
          const choices=nextStates[r.status]||[];
          for(const state of [r.status,...choices])select.add(new Option(states[state],state));
          select.disabled=!choices.length;
          save.textContent='Atualizar situação';save.disabled=true;
          select.onchange=()=>{save.disabled=select.value===r.status;};
          save.onclick=async()=>{
            select.disabled=save.disabled=true;
            try{
              await api('/api/beta/support-status',{protocol:r.protocol,status:select.value,expected_revision:r.revision});
              if(version===epoch&&queue.open)await show();
            }catch(error){
              if(version===epoch){status.textContent=error.message;select.disabled=save.disabled=false;}
            }
          };
          const controls=document.createElement('div');controls.className='support-state-actions';controls.append(label,save);li.append(controls);
        }
        rows.append(li);
      }
      cursor=data.next_cursor;next.hidden=!cursor;
    }catch(e){if(version===epoch)status.textContent=e.message;}
    finally{if(version===epoch)next.disabled=false;}
  }
  scope.onchange=()=>show();
  trigger.onclick=()=>{scope.value='open';queue.showModal();show();};next.onclick=()=>show(true);
  badge.onclick=()=>{if(!byId('app-help-dialog').open)help.click();trigger.click();};
  queue.addEventListener('close',()=>{epoch++;byId('support-queue-rows').replaceChildren();});
  help.addEventListener('click',indicator);
  byId('app-help-dialog').addEventListener('close',()=>queue.close());
  new MutationObserver(()=>{epoch++;indicatorGeneration++;operator=undefined;trigger.hidden=true;badge.hidden=true;help.title='Ajuda — manual básico';if(!help.hidden)indicator();}).observe(help,{attributes:true,attributeFilter:['hidden']});
  const refreshIndicator=()=>{if(operator!==false)indicator();};
  setInterval(refreshIndicator,60000);
  document.addEventListener('visibilitychange',refreshIndicator);
}

// Optional suggestions share the personal setting and never submit the form.
function installManualAISuggestions(formId,dialogId,panelId) {
  const form=byId(formId),dialog=byId(dialogId),panel=byId(panelId);
  const category=form.elements.category_id,description=form.elements.description;
  const ask=document.createElement('button'),status=document.createElement('p'),suggestion=document.createElement('div');
  ask.type='button';ask.className='subtle';ask.textContent='Sugerir categoria com IA';
  status.className='panel-note';status.setAttribute('role','status');
  suggestion.className='manual-ai-suggestion';suggestion.hidden=true;panel.append(ask,status,suggestion);
  let enabled=false,lifetime=0,requestId=0;
  const kind=()=>formId==='purchase-form'?'expense':form.elements.kind.value;
  const reviewCategory=()=>form.querySelector('#import-bank-category-path,#import-card-category-path');
  const categoryFilled=()=>{
    const review=reviewCategory();
    return review ? Boolean(review.value.trim()) : Boolean(category.value||byId(formId+'-category-search')?.value.trim());
  };
  const clear=()=>{requestId++;suggestion.hidden=true;suggestion.replaceChildren();status.textContent='';ask.disabled=false;};
  const visible=()=>{panel.hidden=!dialog.open||!enabled||kind()==='transfer';};
  const reset=()=>{lifetime++;enabled=false;clear();visible();};
  async function load() {
    reset();if(!dialog.open||!workspace)return;
    const epoch=lifetime,owner=workspace,access=accessGeneration;
    try {
      const state=await api('/api/workspaces/'+owner+'/imports/ai-settings',{});
      if(epoch!==lifetime||workspace!==owner||access!==accessGeneration||!dialog.open)return;
      enabled=state.enabled;visible();
    } catch { /* Financial entry remains available if suggestions cannot load. */ }
  }
  form.addEventListener('input',()=>clear());
  form.addEventListener('change',()=>{clear();visible();});
  form.addEventListener('reset',()=>clear());
  dialog.addEventListener('close',reset);
  new MutationObserver(()=>{if(dialog.open)load();else reset();}).observe(dialog,{attributes:true,attributeFilter:['open']});
  window.addEventListener('terakron:workspace',reset);
  window.addEventListener('terakron:ai-setting-changed',()=>{if(dialog.open)load();else reset();});
  ask.addEventListener('click',async()=>{
    clear();if(!enabled||kind()==='transfer')return;
    if(categoryFilled()){status.textContent='A categoria já preenchida foi preservada.';return;}
    const text=description.value.trim();if(!text){status.textContent='Informe uma descrição.';description.focus();return;}
    const owner=workspace,access=accessGeneration,epoch=lifetime,id=requestId,nature=kind();
    const current=()=>id===requestId&&epoch===lifetime&&workspace===owner&&access===accessGeneration&&dialog.open&&description.value.trim()===text&&kind()===nature;
    ask.disabled=true;status.textContent='Consultando seus exemplos confirmados…';
    try {
      const result=await api('/api/workspaces/'+owner+'/imports/ai-suggest',{description:text,kind:nature});
      if(!current())return;
      enabled=result.enabled;visible();
      if(categoryFilled()){status.textContent='A categoria já preenchida foi preservada.';return;}
      if(!result.suggestion){status.textContent=result.enabled?'Ainda não há exemplos suficientes para sugerir uma categoria com segurança.':'Modo normal · IA desativada.';return;}
      const selected=String(result.suggestion.category_id);
      if(![...category.options].some(o=>o.value===selected&&!o.disabled)){status.textContent='A categoria sugerida não está disponível. Atualize os cadastros.';return;}
      const label=document.createElement('p'),accept=document.createElement('button'),reject=document.createElement('button'),actions=document.createElement('div');
      label.textContent='Sugestão da IA: '+result.suggestion.label;
      accept.type=reject.type='button';accept.textContent='Usar sugestão';reject.textContent='Dispensar';actions.className='actions';actions.append(accept,reject);
      accept.onclick=()=>{
        if(!current()||categoryFilled()){clear();return;}
        if(![...category.options].some(o=>o.value===selected&&!o.disabled)){clear();return;}
        const review=reviewCategory();
        if(review){
          review.value=result.suggestion.label;
          review.dispatchEvent(new Event('change',{bubbles:true}));
          if(!review.validity.valid){review.reportValidity();return;}
        }else{
          category.value=selected;category.dispatchEvent(new Event('change',{bubbles:true}));
        }
        clear();status.textContent='Categoria preenchida. Confira antes de salvar.';
      };
      reject.onclick=()=>{clear();status.textContent='Sugestão dispensada.';};
      suggestion.replaceChildren(label,actions);suggestion.hidden=false;status.textContent='Baseada nos seus exemplos confirmados.';
    } catch(error) {if(current())status.textContent=error.message;}
    finally {if(current())ask.disabled=false;}
  });
}
installManualAISuggestions('entry-form','entry-dialog','entry-ai');
installManualAISuggestions('purchase-form','purchase-dialog','purchase-ai');


// A visibilidade acompanha a permissão de cada sessão; a API também exige acesso.
{
 const trigger=byId('investment-access-open'), panel=byId('investment-access-dialog');
 const username=byId('investment-access-user'), status=byId('investment-access-result');
 const allow=byId('investment-access-allow'), deny=byId('investment-access-deny');
 const links=[byId('invest-open'),document.querySelector('[data-menu-action="investments"]')].filter(Boolean);
 let version=0, selected=null;
 const perUser=document.body.dataset.investmentMode==='per-user';
 function showInvestment(allowed){if(!perUser)return;for(const link of links){link.hidden=!allowed;link.inert=!allowed}}
 async function refreshAccess(){
   const current=++version,owner=workspace;selected=null;trigger.hidden=true;
   if(perUser)showInvestment(false);
   if(!owner){if(panel.open)panel.close();return}
   try{const result=await api('/api/beta/investment-access-status',{});if(current!==version||owner!==workspace)return;trigger.hidden=!result.operator;showInvestment(result.enabled)}catch{if(current===version)showInvestment(false)}
 }
 function setControls(value){allow.hidden=!selected||value;deny.hidden=!selected||!value}
 function mailStatus(value){return ({sent:' E-mail enviado.',reserved:' Envio de e-mail em andamento ou sem confirmação.',uncertain:' Não foi possível confirmar o envio do e-mail.',no_email:' Usuário sem e-mail confirmado; aviso não enviado.',unavailable:' Serviço de e-mail indisponível; aviso não enviado.'})[value]||''}
 trigger.onclick=()=>{selected=null;username.value='';status.textContent='';setControls(false);panel.showModal();username.focus()};
 byId('investment-access-close').onclick=()=>panel.close();
 let lookupVersion=0;
 username.oninput=()=>{lookupVersion++;selected=null;status.textContent='';setControls(false)};
 byId('investment-access-find').onclick=async()=>{const request=++lookupVersion,value=username.value;selected=null;setControls(false);status.textContent='Consultando…';try{const result=await api('/api/beta/investment-access-lookup',{identifier:value});if(!panel.open||request!==lookupVersion||value!==username.value)return;selected=result.user_id;status.textContent=result.identifier+' · '+(result.enabled?'Investimentos liberados'+mailStatus(result.notification):'Investimentos não liberados');setControls(result.enabled)}catch(error){if(request===lookupVersion)status.textContent=error.message}};
 async function change(enabled){if(!selected)return;const target=selected,request=lookupVersion;allow.disabled=deny.disabled=true;try{const result=await api('/api/beta/investment-access-set',{user_id:target,enabled});if(!panel.open||request!==lookupVersion||target!==selected)return;status.textContent=result.enabled?'Acesso liberado para o usuário consultado.'+mailStatus(result.notification):'Acesso retirado do usuário consultado.';setControls(result.enabled)}catch(error){if(request===lookupVersion&&target===selected)status.textContent=error.message}finally{allow.disabled=deny.disabled=false}}
 allow.onclick=()=>change(true);deny.onclick=()=>change(false);
 window.addEventListener('terakron:workspace',refreshAccess);
 byId('menu-open').addEventListener('click',refreshAccess);
}



// Controles adicionais do layout Leve; reutilizam os fluxos existentes.
byId('leve-avatar').addEventListener('click', openProfile);
byId('leve-search').addEventListener('click',()=>byId('movement-search-open').click());
document.querySelector('[data-leve-help]').addEventListener('click',event=>{event.preventDefault();menu.querySelector('[data-menu-action=help]').click();});
const leveWarning = byId('overdue-warning');
function updateLeveAttention(){byId('leve-attention').textContent=leveWarning.hidden?'Confira seus lançamentos e previsões do mês.':leveWarning.textContent;}
new MutationObserver(updateLeveAttention).observe(leveWarning,{attributes:true,childList:true,characterData:true,subtree:true});

// Receitas, despesas e saldo projetado seguem o filtro do Extrato; o saldo total soma todas as contas ativas.
const leveScopeMonth=new Intl.DateTimeFormat('pt-BR',{timeZone:'UTC',month:'long',year:'numeric'});
function leveMetricsScope(){
  const filter=byId('filter-account'),month=byId('month').value;
  const account=filter.value?filter.selectedOptions[0]?.textContent.trim():'';
  const period=/^\d{4}-\d{2}$/.test(month)?leveScopeMonth.format(new Date(month+'-01T12:00:00Z')).replace(' de ',' '):'';
  const label=period?period.charAt(0).toLocaleUpperCase('pt-BR')+period.slice(1):'';
  return 'Receitas, despesas e saldo projetado: '+(account||'todas as contas')+(label?' · '+label:'');
}
function updateLeveMetrics(){ for(const target of document.querySelectorAll('[data-leve-metric]')){const source=byId('ledger-metrics').querySelector('[data-metric="'+target.dataset.leveMetric+'"]'); target.textContent=source?.textContent||'—'; target.classList.toggle('negative',Boolean(source?.classList.contains('negative')));} byId('leve-metrics-scope').textContent=leveMetricsScope();}
new MutationObserver(updateLeveMetrics).observe(byId('ledger-metrics'),{attributes:true,childList:true,characterData:true,subtree:true});
byId('filter-account').addEventListener('change',updateLeveMetrics);
byId('month').addEventListener('change',updateLeveMetrics);
updateLeveMetrics();

function syncLeveNoteNavigation(){const nav=document.querySelector('.notas-layouts');const slot=byId('leve-notes-slot');const header=document.querySelector('.app-header .header-end');const summary=byId('summary');const leve=document.documentElement.dataset.layout==='leve';if(nav&&slot&&header){if(leve)slot.append(nav);else header.prepend(nav);}if(summary){if(leve&&!summary.hasAttribute('data-leve-was-open')){summary.dataset.leveWasOpen=String(summary.open);summary.open=false;}else if(!leve&&summary.hasAttribute('data-leve-was-open')){summary.open=summary.dataset.leveWasOpen==='true';delete summary.dataset.leveWasOpen;}}}


// 1.0088 r7 — Extrato no layout Leve: contas com setas, período no cabeçalho, resumo lateral,
// rolagem só da lista e versão no cabeçalho. Os elementos são apenas reposicionados; os fluxos são os mesmos.
(function leveExtratoR7(){
  const root=document.documentElement;
  const isLeve=()=>root.dataset.layout==='leve';
  const cards=byId('leve-account-cards');
  const filter=byId('filter-account');
  const arrows=[...document.querySelectorAll('[data-leve-scroll]')];
  function updateArrows(){
    const max=cards.scrollWidth-cards.clientWidth-2;
    cards.closest('.leve-accounts-strip')?.classList.toggle('leve-accounts-overflow',max>0);
    for(const arrow of arrows)arrow.disabled=Number(arrow.dataset.leveScroll)<0?cards.scrollLeft<=1:cards.scrollLeft>=max;
  }
  for(const arrow of arrows)arrow.addEventListener('click',()=>{
    cards.scrollBy({left:Number(arrow.dataset.leveScroll)*Math.max(150,cards.clientWidth*.8),behavior:'smooth'});
  });
  cards.addEventListener('scroll',updateArrows,{passive:true});
  if('ResizeObserver' in window)new ResizeObserver(updateArrows).observe(cards);
  new MutationObserver(updateArrows).observe(cards,{childList:true});

  // Período compacto e filtros extras no cabeçalho do Extrato (somente no Leve).
  const periodSlot=byId('leve-period-slot');
  const monthNav=document.querySelector('#ledger-filter-sidebar .month-navigation')||document.querySelector('.month-navigation');
  const monthLabel=document.querySelector('label[for="month"]');
  const moreFilters=byId('toggle-filters');
  const extraFilters=byId('extra-filters');
  const monthHome=monthNav&&{parent:monthNav.parentNode,next:monthNav.nextSibling};
  const toggleHome=moreFilters&&{parent:moreFilters.parentNode,next:moreFilters.nextSibling};
  const extraHome=extraFilters&&{parent:extraFilters.parentNode,next:extraFilters.nextSibling};
  const ledgerControls=document.querySelector('#ledger-view .ledger-controls');
  const controlsHome=ledgerControls&&{parent:ledgerControls.parentNode,next:ledgerControls.nextSibling};
  const restore=(node,home)=>{if(node&&home&&node.parentNode!==home.parent)home.parent.insertBefore(node,home.next&&home.next.parentNode===home.parent?home.next:null);};

  // Resumo do período no topo da coluna direita.
  const summary=byId('summary');
  const summaryHome=summary&&{parent:summary.parentNode,next:summary.nextSibling};
  const overviewSlot=byId('leve-overview-slot');
  const overviewTitle=byId('leve-overview-title');
  const clear=byId('leve-clear-account');
  clear.addEventListener('click',()=>{filter.value='';filter.dispatchEvent(new Event('change',{bubbles:true}));});
  function overview(){
    const name=filter.value?filter.selectedOptions[0]?.textContent.trim():'';
    overviewTitle.textContent=name?'Resumo da conta · '+name:'Resumo geral';
    clear.hidden=!name;
  }
  window.leveAccountOverview=overview;
  filter.addEventListener('change',overview);

  function place(){
    const leve=isLeve();
    if(leve){
      if(monthNav)periodSlot.append(monthNav);
      if(moreFilters)periodSlot.append(moreFilters);
      if(extraFilters)periodSlot.after(extraFilters);
      if(ledgerControls)periodSlot.before(ledgerControls);
      if(summary){overviewSlot.append(summary);summary.open=true;}
    }else{
      restore(ledgerControls,controlsHome);restore(monthNav,monthHome);restore(moreFilters,toggleHome);restore(extraFilters,extraHome);restore(summary,summaryHome);
    }
    if(monthLabel)monthLabel.hidden=leve;
    overview();
    updateArrows();
    fitLedger();
  }

  // Desktop: a página rola inteira até os cartões de conta chegarem ao topo; depois só a lista do Extrato rola.
  const view=byId('ledger-view');
  const holder=byId('leve-accounts-holder');
  const header=document.querySelector('.app-header');
  const tableWrap=view.querySelector('.ledger>.table-wrap');
  function headerHeight(){
    if(!header)return 0;
    const position=getComputedStyle(header).position;
    return position==='sticky'||position==='fixed'?Math.round(header.getBoundingClientRect().height):0;
  }
  function fitLedger(){
    root.style.setProperty('--leve-header-h',headerHeight()+'px');
    view.style.setProperty('--leve-accounts-h',Math.round(holder.getBoundingClientRect().height)+'px');
  }
  window.addEventListener('resize',fitLedger,{passive:true});
  if('ResizeObserver' in window)new ResizeObserver(fitLedger).observe(holder);
  // Enquanto os cartões não chegaram ao topo, a roda do mouse sobre a lista rola a página.
  tableWrap?.addEventListener('wheel',event=>{
    if(!isLeve()||event.deltaY<=0||innerWidth<1181||event.ctrlKey)return;
    const gap=holder.getBoundingClientRect().top-headerHeight();
    if(gap>1){
      event.preventDefault();
      window.scrollBy({top:Math.min(event.deltaY*(event.deltaMode===1?16:1),gap)});
    }
  },{passive:false});

  // Versão no cabeçalho: homologação "X.YYYY rN"; produção "X.YYYY".
  const tag=document.querySelector('.app-header .tag');
  if(tag){
    const found=tag.textContent.match(/(\d+\.\d{4})(?:\s+(r\d+))?/);
    if(found){
      const label=document.createElement('small');
      label.className='app-version';
      label.textContent=found[2]?found[1]+' '+found[2]:found[1];
      label.title=tag.textContent.trim();
      label.setAttribute('aria-label','Versão '+label.textContent);
      document.querySelector('.leve-header-tools')?.prepend(label);
    }
  }

  new MutationObserver(place).observe(root,{attributes:true,attributeFilter:['data-layout']});
  new MutationObserver(()=>{if(!view.hidden)fitLedger();}).observe(view,{attributes:true,attributeFilter:['hidden']});
  place();
})();

// P_PREV_CONFIRMAR_CANDIDATOS_01 (r36): aviso discreto das recorrências encontradas no histórico do Extrato.
// Criar abre o mesmo pop-up de Novo lançamento já preenchido como previsto recorrente; Ignorar fica guardado.
(()=>{
  const sidebar=byId('ledger-filter-sidebar'),view=byId('ledger-view');
  if(!sidebar||!view)return;
  const box=document.createElement('section');box.className='panel recurrence-candidates';box.hidden=true;
  const trigger=document.createElement('button');trigger.type='button';trigger.className='recurrence-candidates-open';
  box.append(trigger);(sidebar.firstElementChild||sidebar).after(box);
  const dialog=document.createElement('dialog');dialog.className='recurrence-candidates-dialog';
  dialog.setAttribute('aria-labelledby','recurrence-candidates-title');
  const head=document.createElement('div');head.className='row';
  const title=document.createElement('h2');title.id='recurrence-candidates-title';title.textContent='Lançamentos recorrentes encontrados';
  const close=document.createElement('button');close.type='button';close.className='icon';close.textContent='×';
  close.title='Fechar';close.setAttribute('aria-label','Fechar');close.onclick=()=>dialog.close();
  head.append(title,close);
  const help=document.createElement('p');help.className='recurrence-candidates-help';
  help.textContent='Encontrados no histórico pela descrição, pelo intervalo e pelo valor. Nada é criado sem a sua confirmação.';
  const status=document.createElement('p');status.setAttribute('role','status');
  const list=document.createElement('ul');list.className='recurrence-candidates-list';
  dialog.append(head,help,status,list);document.body.append(dialog);
  const money=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'});
  const day=iso=>iso.split('-').reverse().join('/');
  const label=c=>c.frequency==='week'?'Semanal':c.frequency==='year'?'Anual':({1:'Mensal',2:'Bimestral',3:'Trimestral'})[c.interval]||'Mensal';
  let candidates=[],names=new Map(),request=0,scope=null;
  async function load(){
    if(view.hidden||!workspace)return;
    const id=++request,current=workspace;
    try{
      const result=await api('/api/workspaces/'+current+'/recurrence-candidates');
      if(id!==request||current!==workspace)return;
      scope=current;candidates=result.candidates;names=new Map(result.accounts.map(a=>[a.id,a.name]));render();
    }catch{if(id===request)box.hidden=true;}
  }
  function render(){
    box.hidden=!candidates.length;
    trigger.textContent='Encontrei '+candidates.length+(candidates.length===1?' lançamento recorrente':' lançamentos recorrentes');
    list.replaceChildren();
    for(const c of candidates){
      const item=document.createElement('li');item.className='catalog-item';
      const text=document.createElement('span');text.className='recurrence-candidate-text';
      const name=document.createElement('strong');name.textContent=c.description;
      const value=document.createElement('span');value.textContent=money.format((c.kind==='expense'?-1:1)*c.cents/100);
      value.classList.toggle('negative',c.kind==='expense');
      const detail=document.createElement('small');
      detail.append((names.get(c.account_id)||'Conta')+' · '+label(c)+(c.frequency==='month'?', dia '+c.day_of_month:'')+' · ',value,
        ' ('+c.value_source+') · '+c.occurrences+' ocorrências, última em '+day(c.last_day)+' · próxima '+day(c.next_day));
      text.append(name,detail);
      const actions=document.createElement('span');actions.className='catalog-actions';
      const create=document.createElement('button');create.type='button';create.className='primary';create.textContent='Criar';
      create.title='Criar recorrência prevista de '+c.description;create.setAttribute('aria-label',create.title);
      create.onclick=()=>createFrom(c);
      const skip=document.createElement('button');skip.type='button';skip.textContent='Ignorar';
      skip.title='Ignorar '+c.description;skip.setAttribute('aria-label',skip.title);
      skip.onclick=()=>ignore(c,skip);
      actions.append(create,skip);item.append(text,actions);list.append(item);
    }
  }
  function createFrom(c){
    dialog.close();
    openEntry();
    const form=byId('entry-form'),fields=form.elements;
    const set=(field,value)=>{if(fields[field]&&value!=null){fields[field].value=String(value);fields[field].dispatchEvent(new Event('change',{bubbles:true}));}};
    set('status','planned');set('kind',c.kind);
    selectEntryAccount(fields.account_id,c.account_id,names.get(c.account_id));
    fields.account_id.dispatchEvent(new Event('change',{bubbles:true}));
    fields.description.value=c.description;
    fields.amount.value=(c.cents/100).toFixed(2).replace('.',',');
    fields.amount.dispatchEvent(new Event('input',{bubbles:true}));
    set('day',c.next_day);
    if(c.category_id!=null&&fields.category_id&&Array.from(fields.category_id.options).some(o=>o.value===String(c.category_id)))set('category_id',c.category_id);
    fields.repeat.checked=true;fields.repeat.dispatchEvent(new Event('change',{bubbles:true}));
    set('frequency',c.frequency);set('interval',c.interval);fields.count.value='';
    renderRecurrence();
    if(fields.series_variable&&!fields.series_variable.disabled)fields.series_variable.checked=Boolean(c.variable);
    byId('entry-dialog').addEventListener('close',load,{once:true});
  }
  async function ignore(c,button){
    button.disabled=true;status.textContent='';
    try{
      await api('/api/workspaces/'+scope+'/recurrence-candidate-ignore',{request_key:crypto.randomUUID(),account:String(c.account_id),kind:c.kind,key:c.key});
      candidates=candidates.filter(x=>x!==c);render();
      status.textContent=c.description+' não será mais sugerido.';
      if(!candidates.length)dialog.close();
    }catch(error){status.textContent=error.message;button.disabled=false;}
  }
  trigger.onclick=()=>{status.textContent='';dialog.showModal();list.querySelector('button')?.focus();};
  new MutationObserver(()=>{if(!view.hidden)load();}).observe(view,{attributes:true,attributeFilter:['hidden']});
  window.addEventListener('terakron:workspace',()=>{candidates=[];box.hidden=true;setTimeout(load,0);});
  setTimeout(load,0);
})();

// 1.0088 r38: opções das séries recorrentes já existentes (Somente no Orçamento e nas Metas; Valor variável).
// Acesso pelo Extrato (painel lateral), pelo Orçamento (Recorrências previstas) e pelo Editar lançamento de uma ocorrência.
(()=>{
  const dialog=document.createElement('dialog');dialog.className='recurrence-candidates-dialog series-options-dialog';
  dialog.setAttribute('aria-labelledby','series-options-title');
  const head=document.createElement('div');head.className='row';
  const title=document.createElement('h2');title.id='series-options-title';title.textContent='Opções das séries recorrentes';
  const close=document.createElement('button');close.type='button';close.className='icon';close.textContent='×';
  close.title='Fechar';close.setAttribute('aria-label','Fechar');close.onclick=()=>dialog.close();
  head.append(title,close);
  const help=document.createElement('p');help.className='recurrence-candidates-help';
  help.textContent='As mudanças valem para as próximas ocorrências previstas. Lançamentos já realizados não mudam.';
  const status=document.createElement('p');status.setAttribute('role','status');
  const list=document.createElement('ul');list.className='recurrence-candidates-list series-options-list';
  const all=document.createElement('button');all.type='button';all.className='link-button';all.textContent='Mostrar todas as séries';all.hidden=true;
  dialog.append(head,help,status,list,all);document.body.append(dialog);
  const money=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'});
  const often=s=>s.frequency==='week'?(s.interval===1?'Semanal':'A cada '+s.interval+' semanas'):s.frequency==='year'?'Anual':s.frequency==='day'?'Diária':({1:'Mensal',2:'Bimestral',3:'Trimestral',6:'Semestral'})[s.interval]||'A cada '+s.interval+' meses';
  let changed=false,filter=null,owner=null,request=0;
  async function load(){
    const id=++request,current=workspace;owner=current;
    status.textContent='Carregando…';list.replaceChildren();
    try{
      const result=await api('/api/workspaces/'+current+'/recurrence-series');
      if(id!==request||current!==workspace)return;
      const rows=result.series.filter(s=>!filter||(filter.ids?filter.ids.includes(s.id):filter.categories.includes(s.category_id)&&s.kind===filter.kind));
      all.hidden=!filter;
      status.textContent=rows.length?'':'Nenhuma série recorrente ativa'+(filter?' neste filtro.':'.');
      for(const s of rows)list.append(item(s));
    }catch(error){if(id===request)status.textContent=error.message||'Não foi possível carregar as séries.';}
  }
  function item(s){
    const li=document.createElement('li');
    const text=document.createElement('div');
    const name=document.createElement('strong');name.textContent=s.description;
    const value=document.createElement('span');value.className='series-options-amount'+(s.kind==='expense'?' negative':'');
    value.textContent=money.format((s.kind==='expense'?-1:1)*s.cents/100);
    const info=document.createElement('small');
    info.textContent=[s.account,often(s),s.count?s.count+' ocorrências':'sem término',s.variable_amount&&s.average_cents!=null?'média atual '+money.format((s.kind==='expense'?-1:1)*s.average_cents/100):''].filter(Boolean).join(' · ');
    text.append(name,' ',value,info);
    const boxes=document.createElement('div');boxes.className='series-options-checks';
    const make=(label,checked)=>{const l=document.createElement('label');l.className='check-row';const c=document.createElement('input');c.type='checkbox';c.checked=checked;l.append(c,' '+label);boxes.append(l);return c;};
    const budget=make('Somente no Orçamento e nas Metas',!s.show_in_statement);
    const variable=make('Valor variável: prever pela média das 3 últimas',s.variable_amount);
    const save=async()=>{
      budget.disabled=variable.disabled=true;status.textContent='Salvando…';
      try{
        await api('/api/workspaces/'+owner+'/recurrence-settings',{request_key:crypto.randomUUID(),recurrence_id:s.id,show_in_statement:!budget.checked,variable_amount:variable.checked});
        s.show_in_statement=!budget.checked;s.variable_amount=variable.checked;changed=true;
        status.textContent='Opções de '+s.description+' salvas.';
      }catch(error){
        budget.checked=!s.show_in_statement;variable.checked=s.variable_amount;
        status.textContent=error.message||'Não foi possível salvar.';
      }finally{budget.disabled=variable.disabled=false;}
    };
    budget.addEventListener('change',save);variable.addEventListener('change',save);
    li.append(text,boxes);return li;
  }
  all.onclick=()=>{filter=null;load();};
  dialog.addEventListener('close',async()=>{
    if(!changed)return;changed=false;
    try{
      if(!byId('ledger-view')?.hidden&&typeof refresh==='function')await refresh({preserveSelection:true});
      if(!byId('budget-view')?.hidden&&typeof loadBudget==='function')await loadBudget();
    }catch{}
  });
  window.terakronSeriesOptions=options=>{
    if(!workspace)return;
    filter=options||null;changed=false;
    if(!dialog.open)dialog.showModal();
    load();
  };
  // Extrato: acesso fixo no painel lateral.
  const sidebar=byId('ledger-filter-sidebar');
  if(sidebar){
    const section=document.createElement('section');section.className='panel series-options-entry';
    const open=document.createElement('button');open.type='button';open.className='link-button';open.textContent='Opções das séries recorrentes';
    open.onclick=()=>window.terakronSeriesOptions();
    section.append(open);
    (sidebar.querySelector('.recurrence-candidates')||sidebar.firstElementChild||sidebar).after(section);
  }
  // Editar lançamento de uma ocorrência: link para as opções da própria série.
  const repeat=byId('repeat-field');
  if(repeat){
    const link=document.createElement('button');link.type='button';link.className='link-button series-options-link';link.textContent='Opções da série';link.hidden=true;
    repeat.after(link);
    const sync=()=>{const o=editingEntry?.occurrence;link.hidden=!(o&&['income','expense'].includes(o.kind));};
    link.onclick=()=>{const o=editingEntry?.occurrence;if(o)window.terakronSeriesOptions({ids:[o.recurrence_id??o.id]});};
    byId('entry-dialog')?.addEventListener('toggle',()=>setTimeout(sync));
    new MutationObserver(sync).observe(repeat,{attributes:true,attributeFilter:['hidden']});
  }
})();


/* r74: barra de ações do Extrato em ícones fixos na linha do saldo anterior + chips de status. */
function ledgerIconBar(table,bar,opening){
  if(!bar||!table||bar.classList.contains('ledger-icon-bar'))return;
  // Ícones próprios do TeraKron (aprovados em 10/12): traço fino 1,6 no tom do tema.
  const svg=paths=>'<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+paths+'</svg>';
  const icons={
    'Conciliar selecionados':['Conciliar selecionados',svg('<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/><path d="M9 15.5l2 2 4-4"/>')],
    'Desfazer conciliação':['Desfazer conciliação',svg('<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8 10.5V7.5a4 4 0 0 1 7.6-1.7"/><circle cx="12" cy="15.5" r="1.2"/>')],
    'Marcar como realizado':['Marcar como realizado',svg('<circle cx="12" cy="12" r="8.5" fill="currentColor"/><path d="M8.2 12.2l2.6 2.6 5-5.4" stroke="#fff" stroke-width="1.9"/>')],
    'Voltar para previsto':['Desfazer realização',svg('<path d="M20.2 12a8.2 8.2 0 1 1-2.4-5.8" stroke-dasharray="2.6 2.4"/><path d="M18.6 2.8v3.8h-3.8"/><path d="M8.6 12.2l2.4 2.4 4.4-4.8"/>')],
    'Excluir selecionados':['Excluir selecionados',svg('<path d="M4 7h16"/><path d="M9.5 7V4.5h5V7"/><path d="M6.5 7l1 13h9l1-13"/><path d="M10.5 11v5.5M13.5 11v5.5"/>')],
  };
  const row=document.createElement('div');row.className='ledger-opening-row';
  if(opening){opening.before(row);row.append(opening,bar);}else{bar.before(row);row.append(bar);}
  bar.classList.add('ledger-icon-bar');
  for(const button of bar.querySelectorAll('.bulk-status-buttons button')){
    const label=button.textContent.trim();if(!icons[label])continue;
    const [name,icon]=icons[label];button.innerHTML=icon;button.title=name;button.setAttribute('aria-label',name);button.classList.add('ledger-icon-button');
  }
  updateBulkConference(table);
  // Chips de status: filtram as linhas carregadas; sem chip ativo, mostra tudo.
  const chips=document.createElement('div');chips.className='ledger-state-chips';chips.setAttribute('role','group');chips.setAttribute('aria-label','Filtrar por situação');
  const kinds=[['pending','Pendentes','Previsto vencido'],['scheduled','Agendados','Previsto a vencer'],['Confirmado','Confirmados','Realizado e não conciliado'],['Conciliado','Conciliados','Conciliado']];
  const active=new Set();
  const classify=tr=>{const badge=tr.querySelector('[data-state]');if(!badge)return null;const state=badge.dataset.state;
    if(state==='Previsto')return /vencido/.test(badge.textContent)?'pending':'scheduled';return state;};
  const apply=()=>{const rows=[...(table.tBodies[0]?.rows||[])];let header=null,shown=false;const close=()=>{if(header)header.classList.toggle('ledger-chip-hidden',active.size>0&&!shown);};for(const tr of rows){const kind=classify(tr);if(kind===null){close();header=tr;shown=false;continue;}const hide=active.size>0&&!active.has(kind);tr.classList.toggle('ledger-chip-hidden',hide);if(!hide)shown=true;}close();};
  for(const [key,label,tip] of kinds){
    const chip=document.createElement('button');chip.type='button';chip.className='ledger-state-chip';chip.textContent=label;chip.title=tip;chip.setAttribute('aria-pressed','false');
    chip.addEventListener('click',()=>{
      if(active.has(key))active.delete(key);else active.add(key);
      chip.setAttribute('aria-pressed',String(active.has(key)));
      if((key==='pending'||key==='scheduled')&&active.has(key)){
        const include=[...document.querySelectorAll('label')].find(l=>/Incluir previstos/.test(l.textContent))?.querySelector('input');
        if(include&&!include.checked){include.click();}
      }
      apply();
    });
    chips.append(chip);
  }
  row.after(chips);
  new MutationObserver(apply).observe(table,{childList:true,subtree:true});
}
ledgerIconBar(byId('entries'),byId('entries-bulk-status'),byId('statement-opening'));
// 11/12/2026: a fatura do cartão usa a mesma barra de ícones e os mesmos filtros por situação.
ledgerIconBar(byId('card-statement'),byId('card-statement-bulk-status'),null);

/* r74: seletores longos de ativo filtram enquanto se digita (código, nome ou ISIN). */
(function filterableAssetSelects(){
  const fold=s=>String(s||'').normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase();
  const enhance=select=>{
    if(select.dataset.filterable||select.options.length<8)return;
    select.dataset.filterable='1';
    const input=document.createElement('input');input.type='search';input.className='select-filter-input';
    input.placeholder='⌕ filtrar';input.title='Digite para filtrar a lista (código, nome ou ISIN)';input.setAttribute('aria-label','Filtrar '+(select.closest('label')?.textContent.trim().split('\n')[0]||'lista'));
    input.autocomplete='off';
    select.before(input);
    input.addEventListener('input',()=>{
      const words=fold(input.value).split(/\s+/).filter(Boolean);let first=null;
      for(const option of select.options){
        if(!option.value){option.hidden=false;continue;}
        const match=words.every(w=>fold(option.textContent+' '+(option.dataset.search||'')).includes(w));
        option.hidden=!match;if(match&&!first)first=option;
      }
      if(first&&(select.selectedOptions[0]?.hidden||!select.value)){select.value=first.value;select.dispatchEvent(new Event('change',{bubbles:true}));}
    });
    input.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();select.focus();}});
  };
  const scan=root=>{for(const s of (root.querySelectorAll?root.querySelectorAll('select[name="asset"],select[name="asset_id"]'):[]))enhance(s);};
  new MutationObserver(list=>{for(const m of list)for(const n of m.addedNodes)if(n.nodeType===1){if(n.matches?.('select[name="asset"],select[name="asset_id"]'))enhance(n);scan(n);}}).observe(document.body,{childList:true,subtree:true});
  scan(document);
  document.addEventListener('focusin',e=>{if(e.target.matches?.('select[name="asset"],select[name="asset_id"]'))enhance(e.target);});
})();

/* 11/12/2026: a fatura do cartão mantém as marcações depois de excluir, editar, conciliar ou recarregar (mesmo cartão e fatura). */
(function keepCardSelection(){
  const table=byId('card-statement');if(!table)return;
  const context=()=>workspace+':'+byId('card-select')?.value+':'+byId('card-invoice-month')?.value;
  let key=context(),kept=new Set(),restoring=false;
  const sync=()=>{if(restoring)return;const now=context();if(now!==key){key=now;kept=new Set();}
    for(const check of table.querySelectorAll('.bulk-conference-check[data-id]')){if(check.checked)kept.add(check.dataset.id);else kept.delete(check.dataset.id);}};
  table.addEventListener('change',event=>{if(event.target.closest?.('.bulk-conference-check,.bulk-conference-all'))setTimeout(sync);});
  new MutationObserver(()=>{
    const now=context();if(now!==key){key=now;kept=new Set();return;}
    if(!kept.size)return;
    let changed=false;restoring=true;
    for(const check of table.querySelectorAll('.bulk-conference-check[data-id]'))if(!check.checked&&!check.disabled&&kept.has(check.dataset.id)){check.checked=true;changed=true;}
    restoring=false;
    if(changed)updateBulkConference(table);
  }).observe(table.tBodies[0]||table,{childList:true});
})();
/* Dica do Dia: acesso compacto no cabeçalho mobile, preservando o componente. */
(function moveDailyTipMobile(){
  const tip=document.getElementById('daily-tip'), tools=document.querySelector('.leve-header-tools');
  if(!tip||!tools)return;
  const marker=document.createComment('posição original da dica'); tip.before(marker);
  const media=window.matchMedia('(max-width: 46rem)');
  const update=()=>{
    const mobile=media.matches && document.documentElement.dataset.layout==='leve';
    if(mobile && tip.parentNode!==tools){ tools.insertBefore(tip,document.getElementById('leve-avatar')); }
    else if(!mobile && tip.parentNode!==marker.parentNode){ marker.after(tip); }
  };
  media.addEventListener('change',update);
  new MutationObserver(update).observe(document.documentElement,{attributes:true,attributeFilter:['data-layout']});
  update();
})();

// r96: reutiliza os mesmos elementos e ações; apenas muda o agrupamento mobile.
(function mobileCardDetails(){
 function setup(){
  const picker=document.querySelector('#cards-view .account-picker'),details=document.getElementById('invoice-options');
  if(!picker||!details)return;
  const homes=new Map();
  const tabs=[...document.querySelectorAll('#card-consultations>button')].map((node,index)=>({node,text:node.textContent,aria:node.getAttribute('aria-label'),title:node.getAttribute('title'),short:['Fatura','Compras','Faturas','Pagamentos'][index]}));
  function arrange(){
   const narrow=matchMedia('(max-width:600px)').matches;
   for(const tab of tabs){
    const text=narrow?tab.short:tab.text;if(tab.node.textContent!==text)tab.node.textContent=text;
    for(const [attr,value] of [['aria-label',narrow?(tab.aria||tab.text):tab.aria],['title',narrow?(tab.title||tab.text):tab.title]]){
     if(value===null)tab.node.removeAttribute(attr);else tab.node.setAttribute(attr,value);
    }
   }
   for(const id of ['card-first-invoice','card-rule']){
    const node=document.getElementById(id);if(!node)continue;
    let home=homes.get(id);
    if(!home||home.node!==node){
     const marker=document.createComment('original '+id);node.before(marker);home={node,marker};homes.set(id,home);
    }
    if(narrow){if(node.parentElement!==details)details.append(node);}
    else if(home.marker.parentNode&&node.previousSibling!==home.marker)home.marker.after(node);
   }
  }
  arrange();
  new MutationObserver(arrange).observe(picker,{childList:true});
  window.addEventListener('resize',arrange);
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',setup,{once:true});else setup();
})();

// Convites antigos permanecem acessíveis pela ajuda, fora do cadastro público.
byId('legacy-invite-open').addEventListener('click',()=>{
 accessGeneration++;signupContext=null;status();
 byId('access-help-dialog').close();setMode('register');
 byId('legacy-invite-fields').hidden=false;byId('legacy-invite-fields').open=true;
 byId('alias').focus();
});
// 1.0089 r15 (P_LOTE19_03/04/11/15/17): exportar em CSV qualquer tabela de Investimentos (carteira, histórico, proventos, eventos).
(()=>{
  const cellText=cell=>{let text=cell.innerText;for(const n of cell.querySelectorAll('button,select'))if(n.innerText)text=text.replace(n.innerText,'');return text.replace(/\s+/g,' ').trim();};
  const quote=v=>/[;"\n]/.test(v)?'"'+v.replaceAll('"','""')+'"':v;
  const titleFor=table=>{let n=table.closest('.table-wrap')||table;for(let i=0;i<8&&n;i++){let s=n.previousElementSibling;while(s){if(/^H[2-4]$/.test(s.tagName))return s.textContent.trim();s=s.previousElementSibling;}n=n.parentElement;}return 'investimentos';};
  const exportTable=table=>{
    const width=table.rows[0].cells.length;const rows=[...table.rows].filter(r=>r.getClientRects().length&&r.cells.length===width).map(r=>[...r.cells].map(c=>quote(cellText(c))).join(';'));
    const blob=new Blob(['﻿'+rows.join('\r\n')],{type:'text/csv;charset=utf-8'});
    const a=document.createElement('a'),d=new Date();
    a.href=URL.createObjectURL(blob);
    a.download=(titleFor(table).normalize('NFD').replace(/[̀-ͯ]/g,'').replace(/[^\w]+/g,'-').replace(/^-|-$/g,'').toLowerCase()||'investimentos')+'-'+d.getFullYear()+String(d.getMonth()+1).padStart(2,'0')+String(d.getDate()).padStart(2,'0')+'.csv';
    document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  };
  const decorate=root=>{
    for(const table of root.querySelectorAll('table')){
      if(table.dataset.csvReady||table.rows.length<2||table.classList.contains('investment-merge-compare'))continue;
      table.dataset.csvReady='1';
      const button=document.createElement('button');button.type='button';button.className='icon-button investment-csv-export';
      button.textContent='⬇ CSV';button.title='Exportar esta tabela em CSV (abre no Excel)';button.setAttribute('aria-label','Exportar tabela em CSV');
      button.onclick=()=>exportTable(table);
      const host=table.closest('.table-wrap')||table;host.before(button);
    }
  };
  const start=()=>{const view=document.getElementById('investments-view');if(!view)return;decorate(view);
    new MutationObserver(()=>{clearTimeout(view._csvTimer);view._csvTimer=setTimeout(()=>decorate(view),120);}).observe(view,{childList:true,subtree:true});};
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
// 1.0089 r15 (P_LOTE19_41/42/43): Relatório anual de vendas, resgates e proventos por ativo, exportável em CSV.
(()=>{
  const kinds={dividend:'Dividendo',jcp:'JCP',yield:'Rendimento',coupon:'Cupom de juros',amortization:'Amortização',btc:'Aluguel (BTC) crédito',restitution:'Restituição de capital',btc_debit:'Aluguel (BTC) débito'};
  const brl=c=>(c/100).toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
  const cell=(row,text,cls)=>{const td=document.createElement(row.parentElement?.tagName==='THEAD'?'th':'td');td.textContent=text;if(cls)td.className=cls;row.append(td);return td;};
  function table(head,rows,total){
    const wrap=document.createElement('div');wrap.className='table-wrap';const tb=document.createElement('table');wrap.append(tb);
    const h=tb.createTHead().insertRow();for(const x of head)cell(h,x);
    const body=tb.createTBody();
    for(const r of rows){const tr=body.insertRow();r.forEach((v,i)=>{const td=cell(tr,v);if(i>=head.length-total)td.className='money';if(/^-/.test(v))td.classList.add('negative');});}
    return wrap;
  }
  let dialog=null;
  async function open(){
    const view=document.getElementById('investments-view');if(!view)return;
    const ws=(location.pathname.match(/[0-9a-f-]{36}/)||[])[0]||(typeof workspace!=='undefined'?workspace:'');
    if(!dialog){
      dialog=document.createElement('dialog');dialog.className='investment-annual-report';dialog.setAttribute('aria-labelledby','annual-report-title');
      dialog.innerHTML='<header><h3 id="annual-report-title">Relatório anual de investimentos</h3><button type="button" class="icon-button" aria-label="Fechar">✕</button></header><label>Ano <select></select></label><div class="annual-body"></div>';
      dialog.querySelector('header button').onclick=()=>dialog.close();
      const sel=dialog.querySelector('select'),now=new Date().getFullYear();for(let y=now;y>=now-10;y--)sel.add(new Option(String(y),String(y)));
      sel.onchange=()=>load();
      view.append(dialog);
    }
    if(!dialog.isConnected)view.append(dialog);
    dialog.showModal();load();
    async function load(){
      const out=dialog.querySelector('.annual-body'),year=dialog.querySelector('select').value;out.textContent='Carregando…';
      try{
        const r=await api('/api/workspaces/'+ws+'/investment-review/relatorio-anual/'+year+'-01');
        out.replaceChildren();
        const h1=document.createElement('h4');h1.textContent='Vendas e resgates em '+r.year;out.append(h1);
        if(!r.disposals.length){const p=document.createElement('p');p.textContent='Nenhuma venda ou resgate no ano.';out.append(p);}
        else{const s=k=>r.disposals.reduce((a,x)=>a+x[k],0);
          const rows=r.disposals.map(x=>[x.name,x.operation==='sale'?'Venda':'Resgate',String(x.count),x.quantity.replace('.',','),brl(x.gross_cents),brl(x.irrf_cents),brl(x.iof_cents),brl(x.other_costs_cents),brl(x.net_cents)]);
          rows.push(['Total','','','',brl(s('gross_cents')),brl(s('irrf_cents')),brl(s('iof_cents')),brl(s('other_costs_cents')),brl(s('net_cents'))]);
          out.append(table(['Ativo','Operação','Qtde. operações','Quantidade','Bruto','IRRF','IOF','Outras despesas','Líquido'],rows,5));}
        const h2=document.createElement('h4');h2.textContent='Proventos recebidos em '+r.year;out.append(h2);
        if(!r.payouts.length){const p=document.createElement('p');p.textContent='Nenhum provento recebido no ano.';out.append(p);}
        else{const rows=r.payouts.map(x=>[x.name,kinds[x.payout_type]||x.payout_type,String(x.count),brl(x.cents)]);
          rows.push(['Total','','',brl(r.payouts.reduce((a,x)=>a+x.cents,0))]);
          out.append(table(['Ativo','Tipo','Pagamentos','Valor líquido'],rows,1));}
      }catch(error){out.textContent=error.message||'Não foi possível carregar o relatório.';}
    }
  }
  const place=()=>{const view=document.getElementById('investments-view');if(!view||view.querySelector('.investment-annual-open'))return;
    const anchor=[...view.querySelectorAll('button')].find(b=>/^Impostos/.test(b.textContent.trim()));if(!anchor)return;
    const b=document.createElement('button');b.type='button';b.className='investment-annual-open';b.textContent='Relatório anual';b.title='Vendas, resgates e proventos do ano, por ativo';b.onclick=open;
    anchor.after(b);
    // 1.0089 r18 (P_LOTE19_34): proventos recebidos no ano, ao lado do relatório.
    const ws=(location.pathname.match(/[0-9a-f-]{36}/)||[])[0]||(typeof workspace!=='undefined'?workspace:'');const year=new Date().getFullYear();
    const note=document.createElement('small');note.className='investment-annual-total';b.after(note);
    api('/api/workspaces/'+ws+'/investment-review/relatorio-anual/'+year+'-01').then(r=>{const total=r.payouts.reduce((s,x)=>s+x.cents,0);
      if(note.isConnected)note.textContent='Proventos em '+year+': '+(total/100).toLocaleString('pt-BR',{style:'currency',currency:'BRL'});}).catch(()=>{});};
  const start=()=>{const view=document.getElementById('investments-view');if(!view)return;place();new MutationObserver(()=>{clearTimeout(view._annualTimer);view._annualTimer=setTimeout(place,150);}).observe(view,{childList:true,subtree:true});};
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
// 1.0089 r16 (P_LOTE19_39/40/24/25): ordenar por coluna (lembrando a escolha) e filtrar as tabelas de Investimentos.
(()=>{
  const parse=text=>{const s=text.replace(/\s+/g,' ').trim();
    let m=/^(\d{2})\/(\d{2})\/(\d{4})/.exec(s);if(m)return {k:0,v:Number(m[3]+m[2]+m[1])};
    m=/^-?\s*(R\$\s*)?-?[\d.]+(,\d+)?\s*%?$/.exec(s);if(m){const n=Number(s.replace(/R\$|\s|%/g,'').replaceAll('.','').replace(',','.'));if(!Number.isNaN(n))return {k:0,v:n};}
    return {k:1,v:s.toLocaleLowerCase('pt-BR')};};
  const keyOf=table=>{const head=[...table.rows[0].cells].map(c=>c.textContent.trim()).join('|');return 'terakron.table-sort.'+head.slice(0,120);};
  function groups(table){const body=table.tBodies[0];if(!body)return [];const width=table.rows[0].cells.length,out=[];
    for(const row of [...body.rows]){const child=/account-row|detail|child/.test(row.className)||row.cells.length!==width;if(!child||!out.length){out.push([row]);continue;}const text=row.cells[0]?.textContent.trim()||'';const owner=out.slice().reverse().find(g=>{const name=(g[0].cells[0]?.innerText||g[0].cells[0]?.textContent||'').split('\n')[0].trim();return name&&text.startsWith(name);});(owner||out.at(-1)).push(row);}return out;}
  function sortBy(table,index,dir){const body=table.tBodies[0];if(!body)return;const list=groups(table);
    const total=list.length&&/^total/i.test(list.at(-1)[0].cells[0]?.textContent.trim()||'')?list.pop():null;
    list.sort((a,b)=>{const x=parse(a[0].cells[index]?.innerText||''),y=parse(b[0].cells[index]?.innerText||'');
      return (x.k-y.k||(x.v<y.v?-1:x.v>y.v?1:0))*dir;});
    for(const g of list)body.append(...g);if(total)body.append(...total);
    [...table.rows[0].cells].forEach((c,i)=>{c.setAttribute('aria-sort',i===index?(dir>0?'ascending':'descending'):'none');c.dataset.sortMark=i===index?(dir>0?' ▲':' ▼'):'';});}
  function decorate(root){
    for(const table of root.querySelectorAll('table')){
      if(table.dataset.sortReady||table.rows.length<3||!table.tHead||table.classList.contains('investment-merge-compare'))continue;
      table.dataset.sortReady='1';
      [...table.tHead.rows[0].cells].forEach((cell,index)=>{if(!cell.textContent.trim())return;cell.classList.add('investment-sortable');cell.tabIndex=0;cell.title='Ordenar por '+cell.textContent.trim();
        const run=()=>{const dir=cell.getAttribute('aria-sort')==='ascending'?-1:1;sortBy(table,index,dir);try{localStorage.setItem(keyOf(table),JSON.stringify([index,dir]));}catch(e){}};
        cell.addEventListener('click',run);cell.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();run();}});});
      try{const saved=JSON.parse(localStorage.getItem(keyOf(table))||'null');if(saved&&table.rows[0].cells[saved[0]])sortBy(table,saved[0],saved[1]);}catch(e){}
      // 1.0089 r17 (P_LOTE19_26/10): totais das colunas em R$ das linhas visíveis (atualiza ao filtrar).
      const totals=document.createElement('p');totals.className='investment-table-totals';totals.setAttribute('aria-live','polite');
      const sumUp=()=>{const head=[...table.rows[0].cells].map(c=>c.textContent.trim()),sums=head.map(()=>0),hits=head.map(()=>0);
        for(const g of groups(table)){const row=g[0];if(row.style.display==='none'||/^total/i.test(row.cells[0]?.textContent.trim()||''))continue;
          [...row.cells].forEach((c,i)=>{const s=c.innerText.replace(/\s+/g,' ').trim();if(/^-?\s*R\$\s*-?[\d.]+,\d{2}$/.test(s)){sums[i]+=Number(s.replace(/R\$|\s/g,'').replaceAll('.','').replace(',','.'));hits[i]++;}});}
        totals.replaceChildren();head.forEach((h,i)=>{if(hits[i]<2)return;const span=document.createElement('span');span.textContent=(totals.childNodes.length?' · ':'Soma das linhas exibidas — ')+h+': ';
          const value=document.createElement('span');value.textContent=sums[i].toLocaleString('pt-BR',{style:'currency',currency:'BRL'});if(sums[i]<0)value.className='negative';span.append(value);totals.append(span);});};
      (table.closest('.table-wrap')||table).after(totals);sumUp();table.addEventListener('terakron-table-change',sumUp);
      if(groups(table).length>=8){const box=document.createElement('input');box.type='search';box.className='investment-table-filter';box.placeholder='Filtrar esta tabela (ativo, tipo, conta…)';box.setAttribute('aria-label','Filtrar linhas da tabela');
        box.addEventListener('input',()=>{const q=box.value.trim().toLocaleLowerCase('pt-BR');for(const g of groups(table)){const show=!q||g[0].innerText.toLocaleLowerCase('pt-BR').includes(q);for(const r of g)r.style.display=show?'':'none';}table.dispatchEvent(new Event('terakron-table-change'));});
        (table.closest('.table-wrap')||table).before(box);}
    }
  }
  const start=()=>{const view=document.getElementById('investments-view');if(!view)return;decorate(view);
    new MutationObserver(()=>{clearTimeout(view._sortTimer);view._sortTimer=setTimeout(()=>decorate(view),160);}).observe(view,{childList:true,subtree:true});};
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
