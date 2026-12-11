const fs=require('node:fs'); const assert=require('node:assert/strict');
const source=fs.readFileSync('runtime/beta_static/beta.js','utf8');
const a=source.indexOf('async function copyStatementEntry('), b=source.indexOf('\n}',a)+2;
assert(a>=0 && b>a);
const fields={account_id:{},kind:{},description:{},amount:{},destination_id:{},category_id:{},contact_id:{},payment_method_id:{}};
let opened=0, read=0, classified=0; const form={elements:fields};
const byId=id=>id==='entry-form'?form:{open:false};
const openEntry=()=>{opened++;fields.status={value:'planned'};};
const detail={account_id:1,source_id:1,destination_id:2,description:'Transferencia QA',cents:330000,payment_method_id:4};
// Ocorrências são lidas pelo detalhe atual; lançamentos simples usam a própria linha.
const readStatementOccurrence=async()=>{read++;return detail;};
const renderClassifications=source=>{classified++;if(source.category_id)fields.category_id.value=String(source.category_id);};
const run=new Function('readStatementOccurrence','missingEntryClassification','refreshEntryClassification','byId','openEntry',
  'renderClassifications','renderRecurrence','renderOccurrenceAction',source.slice(a,b)+'; return copyStatementEntry;')(
  readStatementOccurrence,()=>false,async()=>true,byId,openEntry,renderClassifications,()=>{},()=>{});
(async()=>{
  await run({is_transfer:true,occurrence:{kind:'transfer',id:1,number:2}}, {disabled:false});
  assert.equal(read,1);assert.equal(opened,1);assert.equal(fields.kind.value,'transfer');assert.equal(fields.account_id.value,'1');
  assert.equal(fields.destination_id.value,'2');assert.equal(fields.amount.value,'3300,00');assert.equal(fields.status.value,'planned');
  await run({is_transfer:false,account_id:2,description:'Despesa QA',cents:-1250,category_id:3},{disabled:false});
  assert.equal(read,1);assert.equal(fields.kind.value,'expense');assert.equal(fields.category_id.value,'3');assert.equal(fields.amount.value,'12,50');
  assert.equal(classified,2);
  const blocked=new Function('readStatementOccurrence','missingEntryClassification','refreshEntryClassification','byId','openEntry',
    'renderClassifications','renderRecurrence','renderOccurrenceAction',source.slice(a,b)+'; return copyStatementEntry;')(
    readStatementOccurrence,()=>true,async()=>false,byId,openEntry,renderClassifications,()=>{},()=>{});
  await blocked({is_transfer:false,account_id:2,description:'Sem categoria',cents:-10},{disabled:false});
  assert.equal(opened,2,'cópia não abre o formulário se a classificação não puder ser atualizada');
  console.log('APROVADO: copia de transferencia e despesa abre formulario previsto revisavel.');
})().catch(e=>{console.error(e);process.exitCode=1});
