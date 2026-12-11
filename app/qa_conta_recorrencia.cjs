const fs=require('node:fs'); const assert=require('node:assert/strict');
const source=fs.readFileSync('runtime/beta_static/beta.js','utf8');
function extract(start,end){const a=source.indexOf(start),b=source.indexOf(end,a);assert(a>=0&&b>a);return source.slice(a,b);}
const select=value=>({value,disabled:false,querySelector:()=>null});
const fields={account_id:select('1'),destination_id:select(''),status:select('planned'),kind:select('expense'),day:{value:''},description:{},amount:{},
  repeat:{checked:false},frequency:{},interval:{},count:{}};
fields.kind.querySelector=()=>({disabled:false});
const form={elements:fields,reset(){fields.account_id.value='1';},querySelector:()=>({hidden:false,textContent:''})};
let shown=0;
const nodes={'entry-form':form,'filter-account':{value:'2'},'entry-title':{},'entry-dialog':{showModal(){shown++}},'entry-import-details':{},'entry-occurrence-index':{}};
const byId=id=>nodes[id];
// Somente a função openEntry (os ouvintes registrados depois dela dependem do navegador).
const body=extract('function openEntry(', "\nwindow.addEventListener('terakron:review-entry-import'");
const make=new Function('byId','clearBalanceConfirmation','editableStandaloneEntry','isLedgerPlan','selectEntryAccount','renderClassifications',
  'renderRecurrence','renderOccurrenceAction','defaultEntryDate','openEntryReceipts',
  `let editingEntry=null,entryFormGeneration=0,ledgerActionGeneration=0,entryImportReview=null,entryTransferDraft=null;const ledgerEditorSubmissions=new Map();${body};return openEntry;`);
const open=make(byId,()=>{},()=>false,()=>false,(field,value)=>{field.value=String(value)},()=>{},()=>{},()=>{},()=>'2026-11-11',()=>{});
open(); assert.equal(fields.account_id.value,'2'); assert.equal(fields.day.value,'2026-11-11'); assert.equal(nodes['entry-title'].textContent,'Novo lançamento'); assert.equal(shown,1);
nodes['filter-account'].value=''; open(); assert.equal(fields.account_id.value,'1');
const recurrence=extract('function renderRecurrence()', '\nfunction renderRecurrenceDates(');
const container={'entry-form':form,'repeat-field':{},'repeat-options':{}};
const render=editing=>new Function('byId','editingEntry','renderRecurrenceDates',recurrence+';return renderRecurrence;')(id=>container[id],editing,()=>{});
fields.status.value='movements'; render(null)(); assert.equal(container['repeat-field'].hidden,false);
fields.repeat.checked=true; render(null)(); assert.equal(fields.count.disabled,false); assert.equal(container['repeat-options'].hidden,false);
render({id:1})(); assert.equal(fields.repeat.checked,false); assert.equal(container['repeat-field'].hidden,true);
console.log('APROVADO: conta filtrada e recorrencia em lançamento realizado.');
