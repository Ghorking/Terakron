const fs = require('node:fs');
const assert = require('node:assert/strict');
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const code = fs.readFileSync('runtime/beta_static/beta.js', 'utf8');
const marker = "bindSubmit(byId('catalog-form'), async (data, restoreControls) => {";
const start = code.indexOf(marker);
const end = code.indexOf('\n});', start);
assert(start >= 0 && end > start, 'Formulário não encontrado');
// Variáveis livres do manipulador atual (sessão, contexto do cartão e oferta de meta da categoria).
const names = ['data', 'restoreControls', 'byId', 'saveCommand', 'loadLists', 'loadBudget', 'openCatalog', 'status', 'entryCatalogKind',
  'renderClassifications', 'workspace', 'accessGeneration', 'catalogVersion', 'cardCatalogContext', 'fillCardClassifications',
  'clearPurchasePreview', 'clearCardPurchaseEdit', 'offerBudgetForCategory', 'Event'];
const run = new AsyncFunction(...names, code.slice(start + marker.length, end));
class FakeEvent { constructor(type) { this.type = type; } }
function call(options) {
  const o = {restoreControls: () => {}, saveCommand: async () => ({id: 1}), loadLists: async () => {}, loadBudget: async () => {},
    openCatalog: async () => {}, status: () => {}, entryCatalogKind: null, renderClassifications: () => {}, workspace: 'ws',
    accessGeneration: 1, catalogVersion: 1, cardCatalogContext: null, fillCardClassifications: () => {}, clearPurchasePreview: () => {},
    clearCardPurchaseEdit: () => {}, offerBudgetForCategory: () => {}, Event: FakeEvent, ...options};
  return run(...names.map(name => o[name]));
}
async function check(kind, data, expectedRoute, expectedPayload) {
  let saved;
  const form = {dataset:{catalog:kind}, elements:{kind:{value:'income'}}, reset(){},
    querySelectorAll(){return [{value:'expense'}]}};
  const elements = {'catalog-form': form, 'catalog-dialog': {open: true, close(){}}};
  await call({data, byId: id => elements[id], saveCommand: async (_form, route, payload) => { saved = {route, payload:{...payload}}; return {id: 1}; }});
  assert.deepEqual(saved, {route:expectedRoute, payload:expectedPayload});
}
(async () => {
  await check('categories', {name:'Salário',kind:'income',parent_id:'',method_kind:'expense'},
    'categories', {name:'Salário',kind:'income',parent_id:null});
  await check('categories', {name:'Salário',category_id:'5',parent_id:'2',type_id:'',method_kind:'expense'},
    'category-edit', {name:'Salário',category_id:5,parent_id:2});
  await check('contacts', {name:'Contato',contact_id:'3',type_id:'',method_kind:'expense'},
    'contact-edit', {name:'Contato',contact_id:3});
  await check('payment-methods', {name:'TED',method_id:'4',type_id:'',method_kind:'expense'},
    'payment-method-edit', {name:'TED',method_id:4,kinds:['expense']});
  await check('account-types', {name:'Conta',type_id:'custom_123',method_kind:'expense'},
    'account-type-edit', {name:'Conta',type_id:'custom_123'});
  for (const [kind, field] of [['categories','category_id'], ['contacts','contact_id'], ['payment-methods','payment_method_id']]) {
    const select = {options:[{value:'42'}],value:'',dispatchEvent(){}};
    const entry = {elements:{[field]:select}};
    let closed = false;
    const form = {dataset:{catalog:kind}, elements:{kind:{value:'income'}}, reset(){},
      querySelectorAll(){return [{value:'income'}]}};
    const elements = {'catalog-form':form,'entry-form':entry,'catalog-dialog':{open:true,close(){closed = true;}},'entry-dialog':{open:false}};
    const data = kind === 'categories' ? {name:'Teste',kind:'income',parent_id:''} : {name:'Teste'};
    await call({data, byId: id => elements[id], saveCommand: async () => ({id:42}), entryCatalogKind: kind});
    assert.equal(select.value, '42');
    assert.equal(closed, true);
  }
  {
    const select = {options:[{value:'51'}],value:'',dispatchEvent(){}};
    const purchase = {elements:{category_id:select}, closest:()=>({open:true})};
    const form = {dataset:{catalog:'categories'}, elements:{kind:{value:'expense'}}, reset(){}};
    let closed = false, previewCleared = false, offered = null;
    const elements = {'catalog-form':form,'catalog-dialog':{open:true,close(){closed = true;}}};
    await call({data:{name:'Cartão QA',kind:'expense',parent_id:''}, byId: id => elements[id], saveCommand: async () => ({id:51}),
      cardCatalogContext:{kind:'categories',form:purchase,field:'category_id'}, clearPurchasePreview: () => {previewCleared = true;},
      offerBudgetForCategory: id => {offered = id;}});
    assert.equal(select.value, '51');
    assert.equal(closed, true);
    assert.equal(previewCleared, true);
    assert.equal(offered, 51);
  }
  console.log('APROVADO: campos do formulário de cadastros em cinco fluxos.');
})().catch(error => { console.error(error); process.exitCode = 1; });
