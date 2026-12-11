/* P22E: reutiliza o histórico P01B; somente complementos opcionais no rascunho. */
(function(root){
 const history=typeof module!=='undefined'?require('./entry-history.js'):root.EntryHistory;
 const blank=value=>String(value??'').trim()==='';
 function values(row,catalog){
  const result={},category=catalog.categories.find(c=>c.id===row.category_id&&categorySupports(c,row.kind)&&!c.unavailable);
  if(category){
   if(category.parent_id===null)result.categoria=category.name;
   else{const parent=catalog.categories.find(c=>c.id===category.parent_id&&c.parent_id===null&&categorySupports(c,row.kind)&&!c.unavailable);if(parent){result.categoria=parent.name;result.subcategoria=category.name}}
  }
  const person=catalog.contacts.find(c=>c.id===row.contact_id&&!c.archived);
  if(person)result.pessoa=person.name;
  return result;
 }
 function suggestions(rows,query,kind,catalog,limit=8){
  if(!['income','expense'].includes(kind)||history.text(query).length<2)return [];
  const result=[],seen=new Set();
  for(const row of history.profiles(rows,query,kind,rows.length||1,false,true)){
   const fields=values(row,catalog);if(!Object.keys(fields).length)continue;
   const key=JSON.stringify(fields);if(seen.has(key))continue;seen.add(key);
   result.push({description:row.description,fields});if(result.length>=limit)break;
  }
  return result;
 }
 function fill(current,suggestion,touched=new Set()){
  const fields=suggestion.fields||{},result={};
  if(!touched.has('categoria')&&blank(current.categoria)&&blank(current.subcategoria)&&fields.categoria){result.categoria=fields.categoria;if(fields.subcategoria&&!touched.has('subcategoria'))result.subcategoria=fields.subcategoria}
  else if(!blank(current.categoria)&&!touched.has('subcategoria')&&blank(current.subcategoria)&&fields.subcategoria&&history.text(current.categoria)===history.text(fields.categoria))result.subcategoria=fields.subcategoria;
  if(!touched.has('pessoa')&&blank(current.pessoa)&&fields.pessoa)result.pessoa=fields.pessoa;
  return result;
 }
 const api={suggestions,fill};if(typeof module!=='undefined')module.exports=api;else root.ImportClassificationHistory=api;
})(typeof window==='undefined'?this:window);
