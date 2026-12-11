/* Sugestões locais sobre o histórico já carregado, sem consultar a cada tecla. */
(function(root){
 function text(value){return String(value??'').trim().normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLocaleLowerCase('pt-BR')}
 const genericWords=new Set(['compra','pagamento','debito','credito','cartao','pix','transacao']);
 function keywords(description){
  return new Set((description.match(/\p{L}{3,}/gu)||[]).filter(word=>!genericWords.has(word)));
 }
 function comparable(description,queryWords){
  const words=keywords(description);
  let shared=0;
  for(const word of queryWords)if(words.has(word))shared++;
  return shared>=2&&shared*2>=Math.max(words.size,queryWords.size)&&
    shared*3>=2*Math.min(words.size,queryWords.size);
 }
 function profiles(rows,query,kind,limit=8,exact=false,allowSimilar=false){
  const needle=text(query);if(!needle)return [];
  const queryWords=allowSimilar&&!exact?keywords(needle):new Set();
  const seen=new Set(),result=[],related=[];
  for(const row of rows){
   const description=text(row.description);
   if(row.transfer_id||row.reversal_id||row.deleted||row.kind!==kind||!description)continue;
   const direct=exact?description===needle:description.includes(needle);
   if(!direct&&!(queryWords.size>=2&&comparable(description,queryWords)))continue;
   const key=JSON.stringify([description,row.account_id,row.category_id??null,row.contact_id??null,row.payment_method_id??null]);
   if(seen.has(key))continue;
   seen.add(key);
   if(direct){
    result.push(row);
    if(result.length>=limit)break;
   }else if(related.length<limit)related.push(row);
  }
  return result.concat(related.slice(0,limit-result.length));
 }
 function defaults(row,current,catalog,touched=new Set(),automatic={}){
  const values={},canFill=key=>!touched.has(key)&&(!current[key]||String(current[key])===String(automatic[key]??''));
  const aid=catalog.accounts.find(a=>a.id===row.account_id&&a.active);
  const category=catalog.categories.find(c=>c.id===row.category_id&&c.kind===row.kind&&!c.unavailable);
  const contact=catalog.contacts.find(c=>c.id===row.contact_id&&!c.archived);
  const method=catalog.methods.find(m=>m.id===row.payment_method_id&&m.kinds.includes(row.kind));
  for(const [key,match] of [['account_id',aid],['category_id',category],['contact_id',contact],['payment_method_id',method]]){
   if(canFill(key))values[key]=match?String(match.id):'';
  }
  const amount=String(current.amount??'').trim().replace(',','.');
  const emptyAmount=amount===''||/^\+?0+(?:\.0{1,2})?$/.test(amount);
  if(emptyAmount&&Number.isSafeInteger(row.cents)&&row.cents!==0)values.amount=(Math.abs(row.cents)/100).toFixed(2).replace('.',',');
  return values;
 }
 const api={text,profiles,defaults};if(typeof module!=='undefined')module.exports=api;else root.EntryHistory=api;
})(typeof window==='undefined'?this:window);
