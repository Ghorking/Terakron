(() => {
'use strict';
const root=document.getElementById('dashboard-view');
const $=id=>root.querySelector('#dashboard-'+id);
const fields=['start','end','account','card','category','subcategory','contact','status'];
const axis=new Intl.NumberFormat('pt-BR',{notation:'compact',maximumFractionDigits:1});
const date=(value,options)=>new Intl.DateTimeFormat('pt-BR',{timeZone:'UTC',...options}).format(new Date(value+'T00:00:00Z'));
function addDays(value,count){const d=new Date(value+'T00:00:00Z');d.setUTCDate(d.getUTCDate()+count);return d.toISOString().slice(0,10);}
function filters(){return Object.fromEntries(fields.map(id=>[id,$(id).value]));}
function table(rows,heads){
  return rows.length?`<table><thead><tr>${heads.map(label=>'<th scope="col">'+label+'</th>').join('')}</tr></thead><tbody>${rows.map(row=>'<tr>'+row.map(value=>'<td>'+value+'</td>').join('')+'</tr>').join('')}</tbody></table>`:'<p class="note">Sem registros neste recorte.</p>';
}
function buckets(start,end){
  const days=Math.round((Date.parse(end)-Date.parse(start))/86400000)+1;
  const result=[];
  if(days<=42){
    const step=days<=14?1:7;
    for(let from=start;from<=end;from=addDays(from,step)){
      const to=[addDays(from,step-1),end].sort()[0];
      result.push({from,to,label:date(from,{day:'2-digit',month:'2-digit'})});
    }
  }else{
    for(let from=start;from<=end;){
      const d=new Date(from+'T00:00:00Z'), next=new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth()+1,1)).toISOString().slice(0,10);
      result.push({from,to:[addDays(next,-1),end].sort()[0],label:date(from,{month:'short'}).replace('.','')});
      from=next;
    }
  }
  return result;
}
function draw(id,items,series,isLine){
  const el=$(id), w=el.clientWidth, h=el.clientHeight, density=devicePixelRatio||1;
  el.width=w*density;el.height=h*density;
  const ctx=el.getContext('2d');ctx.scale(density,density);
  const left=43, bottom=h-26, span=w-left-10, step=span/items.length;
  const values=series.flatMap(item=>item.values.filter(value=>value!==null));
  const low=Math.min(...values,0), high=Math.max(...values,0,low+1);
  const y=value=>bottom-(value-low)/(high-low)*(bottom-15);
  ctx.font='11px system-ui';
  for(let i=0;i<=3;i++){
    const value=low+(high-low)*i/3;
    ctx.fillStyle='#626170';ctx.fillText(axis.format(value),0,y(value)+4);
    ctx.strokeStyle='#e7e3ee';ctx.beginPath();ctx.moveTo(left,y(value));ctx.lineTo(w-8,y(value));ctx.stroke();
  }
  items.forEach(({label},index)=>{
    const x=left+step*(index+.5);
    if(items.length<7||index%Math.ceil(items.length/6)===0||index===items.length-1){
      ctx.fillStyle='#626170';ctx.textAlign='center';ctx.fillText(label,x,bottom+18);ctx.textAlign='left';
    }
  });
  for(const [i,item] of series.entries()){
    const bw=Math.min(24,step*.31);
    ctx.fillStyle=ctx.strokeStyle=item.color;ctx.setLineDash(item.dashed?[6,4]:[]);ctx.lineWidth=2.4;ctx.beginPath();
    let started=false;
    item.values.forEach((value,index)=>{
      if(value===null){started=false;return;}
      const x=left+step*(index+.5);
      if(isLine){if(started)ctx.lineTo(x,y(value));else ctx.moveTo(x,y(value));started=true;}
      else ctx.fillRect(x+(i-series.length/2)*bw,Math.min(y(value),y(0)),bw-2,Math.abs(y(0)-y(value)));
    });
    if(isLine){
      ctx.stroke();ctx.setLineDash([]);
      item.values.forEach((value,index)=>{if(value!==null){ctx.beginPath();ctx.arc(left+step*(index+.5),y(value),2.8,0,2*Math.PI);ctx.fill();}});
    }
    ctx.setLineDash([]);
  }
}
const colors=['#654bb5','#3e8b81','#ce8b4b','#507ab5','#a84e73','#79738d'];
const empty='<p class="note">Sem registros neste recorte.</p>';
let snapshot, pendingQuery=null, filterRestore=null, generation=0, grouping='category', focusGroup='';
let recentRequest=null;
let aiEnabled=false,aiGeneration=0;
function goalObservations(rows){
  return rows.filter(row=>Number.isSafeInteger(row.target)&&row.target>=0&&
    Number.isSafeInteger(row.actual)&&row.actual>0&&
    (row.target===0||BigInt(row.actual)*100n>=BigInt(row.target)*80n))
    .map(row=>({...row,level:row.target===0||row.actual>=row.target?100:80,
      percent:row.target===0?null:Number(BigInt(row.actual)*10000n/BigInt(row.target))/100,
      remaining:Math.max(0,row.target-row.actual),excess:Math.max(0,row.actual-row.target)}))
    .sort((a,b)=>b.level-a.level||b.excess-a.excess||b.actual-a.actual).slice(0,3);
}
async function loadAISetting(){
  const serial=++aiGeneration,owner=workspace;
  aiEnabled=false;$('ai').hidden=true;
  if(!owner||root.hidden)return;
  try{
    const settings=await api('/api/workspaces/'+owner+'/imports/ai-settings',{});
    if(serial!==aiGeneration||workspace!==owner||root.hidden)return;
    aiEnabled=settings.enabled===true;render();
  }catch{/* Analyses remain usable without optional explanations. */}
}
const total=(rows,key='cents')=>rows.reduce((sum,row)=>sum+row[key],0);
const escape=value=>String(value).replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const amount=cents=>cents==null?'—':`<span class="${cents<0?'negative':''}">${money.format(cents/100)}</span>`;
const numeric=cents=>(cents||0)/100;
const keyFor=value=>String(value??0);
const within=(rows,interval)=>rows.filter(row=>row.day>=interval.from&&row.day<=interval.to);
const entryRows=rows=>rows.map(row=>[date(row.day),escape(row.description),amount(row.cents)]);
const entryHeadings=['Data','Lançamento','Valor'];
const names=rows=>new Map(rows.map(row=>[String(row.id),row.name]));
const options=(id,rows)=>{
  const field=$(id), initial=typeof filterRestore?.[id]==='string'?filterRestore[id]:field.value;
  field.replaceChildren(field.options[0],...rows.map(row=>new Option(row.name,row.id)));
  if([...field.options].some(option=>option.value===initial))field.value=initial;
};
function localDay(monthShift=0,end=false){
  const [year,month]=currentFinanceDay().slice(0,7).split('-').map(Number);
  return new Date(Date.UTC(year,month-1+monthShift+(end?1:0),end?0:1)).toISOString().slice(0,10);
}
function range(months){
  $('start').value=localDay(1-months);
  $('end').value=localDay(0,true);
}
function reset(){
  cancelPeriodQuery();
  snapshot=null;
  clearRecentRequest();
  filterRestore=null;
  grouping='category';
  focusGroup='';
  range(3);
  for(const id of fields.slice(2))$(id).selectedIndex=0;
  $('error').textContent='';
  $('tiles').replaceChildren();
  root.querySelector('.grid').hidden=true;
}
function cancelPeriodQuery(){
  pendingQuery?.controller.abort();
  pendingQuery=null;
}
function clearRecentRequest(){
  recentRequest?.controller.abort();
  recentRequest=null;
}
function renderRecent(report,filters){
  const container=$('recent');
  if(filters.status==='planned'||!fields.slice(2,-1).some(id=>filters[id])){
    clearRecentRequest();
    const rows=filters.status==='planned'?[]:report.recent;
    container.innerHTML=table(entryRows(rows),entryHeadings);
    return;
  }
  const params=new URLSearchParams();
  for(const id of fields.slice(0,-1))if(filters[id])params.set(id,filters[id]);
  const path='/api/workspaces/'+workspace+'/dashboard-recent?'+params;
  if(recentRequest?.path===path)return;
  clearRecentRequest();
  const controller=new AbortController();
  const request=recentRequest={path,controller};
  const paint=rows=>container.innerHTML=table(entryRows(rows),entryHeadings);
  container.textContent='Carregando lançamentos…';
  api(path,undefined,controller.signal).then(result=>{
    if(recentRequest===request)paint(result.rows);
  }).catch(error=>{
    if(recentRequest!==request||controller.signal.aborted)return;
    if(error.status===401){resetSession();return;}
    container.textContent=error.message;
    recentRequest=null;
  });
}
function updateOptions(report){
  options('account',report.accounts);
  options('card',report.cards);
  options('category',[...report.categories.filter(row=>!row.parent),{id:0,name:'Sem categoria'}]);
  const rootId=$('category').value;
  options('subcategory',[...report.categories.filter(row=>row.parent&&(!rootId||keyFor(row.parent)===rootId)),{id:0,name:'Sem subcategoria'}]);
  options('contact',[...report.contacts,{id:0,name:'Sem contato'}]);
  filterRestore=null;
}
function render(){
  if(root.hidden||!snapshot)return;
  const f=filters(), report=snapshot;
  if(f.start!==report.start||f.end!==report.end)return;
  const {today}=report;
  $('period-label').textContent=date(f.start)+' a '+date(f.end)+' · valores em reais';
  for(const button of root.querySelectorAll('[data-months]')){
    button.setAttribute('aria-pressed',String(f.start===localDay(1-Number(button.dataset.months))&&f.end===localDay(0,true)));
  }
  for(const button of root.querySelectorAll('[data-group]')){
    const group=button.dataset.group==='sub'?'subcategory':button.dataset.group;
    button.setAttribute('aria-pressed',String(group===grouping));
  }
  const accountNames=names(report.accounts), categoryNames=names(report.categories), contactNames=names(report.contacts);
  const label=(group,id)=>(group==='contact'?contactNames:categoryNames).get(id)||
    ({category:'Sem categoria',subcategory:'Sem subcategoria',contact:'Sem contato'})[group];
  const matches=(id,value)=>!f[id]||f[id]===keyFor(value);
  const matchesState=row=>f.status==='all'||f.status===row.state;
  const selected=report.economic.filter(row=>matches('account',row.account)&&matches('card',row.card)&&
    matches('category',row.category)&&matches('subcategory',row.subcategory)&&matches('contact',row.contact)&&matchesState(row));
  const chosen=within(selected,{from:f.start,to:f.end});
  const incomes=chosen.filter(row=>row.kind==='income'), expenses=chosen.filter(row=>row.kind==='expense');
  const intervals=buckets(f.start,f.end);
  const explicitAccounts=report.accounts.filter(row=>matches('account',row.id));
  const cashByAccount=new Map(explicitAccounts.map(account=>[account.id,[]]));
  const dailyCash=new Map();
  for(const row of report.cash){
    const accountCash=cashByAccount.get(row.account);
    if(!accountCash)continue;
    accountCash.push(row);
    const total=dailyCash.get(row.day)??{actual:0,planned:0};
    total[row.state]+=row.cents;
    dailyCash.set(row.day,total);
  }
  const openingTotal=explicitAccounts.reduce((sum,row)=>sum+(report.opening[row.id]??0),0);
  const cashAt=(cutoff,forecast,account=null)=>{
    if(account===null){
      let balance=openingTotal;
      for(const [day,amount] of dailyCash){
        if(day<=cutoff)balance+=amount.actual+(forecast?amount.planned:0);
      }
      return balance;
    }
    return cashByAccount.get(account.id).reduce(
      (balance,row)=>row.day<=cutoff&&(forecast||row.state==='actual')?balance+row.cents:balance,
      report.opening[account.id]??0);
  };
  const confirmedEnd=cashAt([f.end,today].sort()[0],false);
  const projectedEnd=cashAt(f.end,true);
  const actual=intervals.map(interval=>f.status==='planned'||interval.from>today?null:cashAt([interval.to,today].sort()[0],false));
  const projected=intervals.map(interval=>f.status==='actual'||interval.to<today?null:cashAt(interval.to,true));
  const projectedLine=[...projected], firstForecast=projected.findIndex(value=>value!==null);
  if(firstForecast>0&&actual[firstForecast-1]!==null)projectedLine[firstForecast-1]=actual[firstForecast-1];
  const incoming=intervals.map(interval=>total(within(incomes,interval)));
  const outgoing=intervals.map(interval=>total(within(expenses,interval)));
  const filteredCards=report.cards.filter(card=>matches('card',card.id)&&matches('account',card.payment_account));
  const open=filteredCards.map(card=>({ ...card,
    due:card.invoices[0]?.due,
    committed:card.invoices.reduce((sum,invoice)=>sum+Math.max(0,
      (f.status==='planned'?0:invoice.confirmed)+(f.status==='actual'?0:invoice.planned)),0),
  }));
  const hasPrevious=explicitAccounts.some(row=>row.initial_day&&row.initial_day<=report.previous);
  const previous=total(selected.filter(row=>row.day<f.start));
  const difference=total(chosen)-previous;
  const comparison=hasPrevious?`<small title="${date(report.previous)} a ${date(addDays(f.start,-1))}">${difference>0?'+':''}${amount(difference)} vs. período anterior</small>`:'';
  const tile=(title,cents,extra='')=>`<div class="tile"><span>${title}</span><strong>${amount(cents)}</strong>${extra}</div>`;
  $('tiles').innerHTML=tile('Saldo confirmado em conta',confirmedEnd)+tile('Saldo projetado em conta',projectedEnd)+
    tile('Resultado do recorte',total(chosen),comparison)+tile('Comprometido nos cartões',total(open,'committed'));
  $('balances').innerHTML=table(intervals.map(({label},i)=>[label,amount(actual[i]),amount(projected[i])]),['Período','Confirmado','Projetado']);
  $('result-values').innerHTML=table(intervals.map(({label},i)=>[label,amount(incoming[i]),amount(outgoing[i])]),['Período','Receitas','Despesas']);
  $('account-balances').innerHTML=table(explicitAccounts.map(account=>[escape(account.name),
    amount(cashAt([f.end,today].sort()[0],false,account)),amount(cashAt(f.end,true,account))]),['Conta','Confirmado','Projetado']);
  const w=report.wealth;
  $('wealth').innerHTML=table([['Caixa e saldos positivos',amount(w.cash_assets_cents)],['Investimentos com cotação',amount(w.position_assets_cents)],
    ['Passivos cobertos',amount(-w.covered_liabilities_cents)],['Patrimônio líquido',amount(w.net_cents)]],['Posição em '+date(w.day),'Valor'])+
    (w.net_cents===null?'<p class="note">Há saldos ou cotações sem cobertura nesta data.</p>':'');

  function groupsFor(group, rows=expenses){
    const totals=new Map();
    for(const row of rows){
      const id=keyFor(row[group]);
      totals.set(id,(totals.get(id)||0)-row.cents);
    }
    return [...totals].sort((a,b)=>Math.abs(b[1])-Math.abs(a[1]));
  }
  const composition=groupsFor('category').filter(([,value])=>value>0);
  const compositionTotal=composition.reduce((sum,[,value])=>sum+value,0);
  $('donut').innerHTML=composition.length?`<div class="ring" role="img" aria-label="Distribuição das despesas"><span>Total<strong>${amount(-compositionTotal)}</strong></span></div><div class="rank">${composition.map(([id,value],i)=>
    `<button type="button" data-category="${id}" aria-pressed="${f.category===id}"><span class="key">${escape(label('category',id))}</span><strong>${Math.round(value/compositionTotal*100)}%</strong></button>`).join('')}</div>`:empty;
  if(composition.length){
    let angle=0;
    const segments=composition.map(([,value],i)=>{
      const from=angle;
      angle+=100*value/compositionTotal;
      return `${colors[i%colors.length]} ${from}% ${angle}%`;
    });
    $('donut').querySelector('.ring').style.background='conic-gradient('+segments.join(',')+')';
    $('donut').querySelectorAll('.key').forEach((node,i)=>node.style.setProperty('--key',colors[i%colors.length]));
  }
  const groups=groupsFor(grouping);
  const maxGroup=Math.max(1,...groups.map(([,value])=>Math.abs(value)));
  $('breakdown').innerHTML=groups.length?`<div class="rank">${groups.map(([id,value])=>
    `<button type="button" data-detail="${id}" aria-pressed="${focusGroup===id}"><span>${escape(label(grouping,id))}</span>
    <strong>${amount(-value)}</strong><span class="track"><b data-width="${Math.abs(value)*100/maxGroup}"></b></span></button>`).join('')}</div>`:empty;
  if(!groups.some(([id])=>id===focusGroup))focusGroup='';
  const detail=$('group-detail');
  detail.hidden=!focusGroup;
  if(focusGroup){
    $('group-title').textContent='Evolução · '+label(grouping,focusGroup);
    const focusRows=expenses.filter(row=>keyFor(row[grouping])===focusGroup);
    const values=intervals.map(interval=>total(within(focusRows,interval)));
    $('group-values').innerHTML=table(intervals.map((interval,i)=>[interval.label,amount(values[i])]),['Período','Despesas']);
    if(detail.open)draw('group-chart',intervals,[{values:values.map(numeric),color:'#ae4053'}],false);
  }
  $('invoice').innerHTML=open.length?open.map(item=>`<div class="card-line"><strong>${escape(item.name)}</strong>
    <div class="label-pair"><span>Comprometido ${amount(-item.committed)}</span><span>Disponível ${amount(item.available)}</span></div>
    <div class="track"><b data-width="${Math.min(100,Math.max(0,item.limit-item.available)*100/(item.limit||1))}"></b></div>
    <small>${item.due?'Vencimento '+date(item.due)+' · ':''}Limite ${amount(item.limit)}</small></div>`).join(''):empty;
  const goalExpenses=expenses.filter(row=>row.budget_eligible!==false);
  const goalMap=new Map(groupsFor(f.subcategory?'subcategory':'category',goalExpenses));
  const expenseTargets=report.expense_targets??report.targets;
  const goals=report.categories.filter(row=>(row.kinds??[row.kind]).includes('expense')&&expenseTargets[row.id]!=null&&
    (f.subcategory?keyFor(row.id)===f.subcategory:!row.parent&&matches('category',row.id)));
  $('goals').innerHTML=goals.length?goals.map(({id,name})=>{
    const goal=expenseTargets[id], used=goalMap.get(keyFor(id))||0, progress=goal?100*used/goal:null;
    return `<div class="card-line"><div class="label-pair"><strong>${escape(name)}</strong><span>${amount(-used)} de ${amount(goal)}</span></div>
      <div class="track"><b data-width="${Math.min(100,Math.max(0,progress??0))}" class="${progress>100?'over-goal':''}"></b></div>
      <small>${progress===null?'Meta sem valor':Math.round(progress)+'% da meta'}</small></div>`;
  }).join(''):'<p class="note">Sem metas de despesas neste recorte.</p>';
  const ai=$('ai');ai.hidden=!aiEnabled;ai.replaceChildren();
  if(aiEnabled){
    const title=document.createElement('p');title.textContent='Observações adicionais · '+date(f.start)+' a '+date(f.end);ai.append(title);
    const basis=document.createElement('p');basis.className='note';
    basis.textContent='Somente despesas realizadas registradas no recorte selecionado, comparadas à meta proporcional aos dias. Estas observações usam os valores calculados pelo aplicativo.';ai.append(basis);
    if(f.status==='planned'){
      const message=document.createElement('p');message.textContent='O filtro está em Só previsto. Escolha um recorte com realizado para analisar o consumo das metas.';ai.append(message);
    }else{
      const actualByGoal=new Map();
      for(const row of goalExpenses.filter(row=>row.state==='actual')){
        const id=keyFor(row[f.subcategory?'subcategory':'category']);
        actualByGoal.set(id,(actualByGoal.get(id)||0)-row.cents);
      }
      const observations=goalObservations(goals.map(row=>({name:row.name,target:expenseTargets[row.id],actual:actualByGoal.get(keyFor(row.id))||0})));
      for(const row of observations){
        const line=document.createElement('p');
        line.innerHTML='<strong>'+escape(row.name)+'</strong> · '+amount(-row.actual)+
          (row.percent===null?' com limite zero.': ' · '+row.percent.toLocaleString('pt-BR')+'% da meta proporcional de '+amount(row.target)+'.')+
          (row.target>0?(row.excess>0?' Excedente: '+amount(-row.excess)+'.':' Restam '+amount(row.remaining)+'.'):'');
        ai.append(line);
      }
      if(!observations.length){const message=document.createElement('p');message.textContent=goals.length?'Nenhuma das metas disponíveis atingiu 80% com as despesas realizadas deste recorte.':'Sem metas disponíveis para analisar neste recorte.';ai.append(message);}
    }
  }
  for(const bar of root.querySelectorAll('[data-width]'))bar.style.width=bar.dataset.width+'%';
  const agenda=chosen.filter(row=>row.state==='planned'&&!row.card&&row.description);
  if(f.status!=='actual'&&!f.category&&!f.subcategory&&!f.contact)agenda.push(...report.agenda.filter(row=>matches('account',row.account)&&matches('card',row.card)));
  $('agenda').innerHTML=table(entryRows(agenda.sort((a,b)=>a.day.localeCompare(b.day)).slice(0,12)),entryHeadings);
  renderRecent(report,f);
  draw('cash-chart',intervals,[{values:actual.map(v=>v===null?null:numeric(v)),color:'#5644b2'},
    {values:projectedLine.map(v=>v===null?null:numeric(v)),color:'#8f79d3',dashed:true}],true);
  const leveResult=$('result-chart-leve');
  const light=document.documentElement.dataset.layout==='leve'&&typeof leveLineChart==='function';
  leveResult.hidden=!light;
  $('result-chart').hidden=light;
  $('result-chart').nextElementSibling.hidden=light;
  if(light){
    const figure=leveLineChart(intervals.map(interval=>interval.label),[
      {name:'Receitas',values:incoming,color:'#2f6f9f'},
      {name:'Despesas',values:outgoing,color:'#ae4053'},
    ],{title:'Receitas e despesas'});
    if(figure)leveResult.replaceChildren(figure);
    else leveResult.replaceChildren();
  }else{
    leveResult.replaceChildren();
    draw('result-chart',intervals,[{values:incoming.map(numeric),color:'#328173'},
      {values:outgoing.map(numeric),color:'#ae4053'}],false);
  }
}
async function load(){
  if(root.hidden||!workspace)return;
  const owner=workspace;
  const {start,end}=filters();
  if(pendingQuery?.serial===generation&&pendingQuery.owner===owner&&pendingQuery.start===start&&pendingQuery.end===end)return;
  const serial=++generation;
  cancelPeriodQuery();
  const grid=root.querySelector('.grid');
  const days=(Date.parse(end)-Date.parse(start))/86400000+1;
  const invalidOrder=!start||!end||days<1;
  const outsideRange=!(days<=366)||start.length!==10||end.length!==10||start.slice(0,4)<'1902'||end.slice(0,4)>'9998';
  if(invalidOrder||outsideRange){
    clearRecentRequest();
    grid.hidden=true;
    $('tiles').replaceChildren();
    $('error').textContent=invalidOrder?'Escolha uma data inicial igual ou anterior à data final.':'Escolha um período em ordem com até 366 dias.';
    return;
  }
  if(snapshot?.start===start&&snapshot?.end===end){
    $('error').textContent='';
    grid.hidden=false;
    render();
    return;
  }
  grid.hidden=true;
  clearRecentRequest();
  $('tiles').replaceChildren();
  $('error').textContent='Carregando análises financeiras…';
  const controller=new AbortController();
  pendingQuery={owner,start,end,serial,controller};
  try{
    const result=await api('/api/workspaces/'+owner+'/dashboard?'+new URLSearchParams({start,end}),undefined,controller.signal);
    if(serial!==generation||workspace!==owner)return;
    snapshot=result;
    updateOptions(result);
    $('error').textContent='';
    grid.hidden=false;
    render();
  }catch(error){
    if(serial!==generation||workspace!==owner||controller.signal.aborted)return;
    if(error.status===401)return resetSession();
    $('error').textContent=error.message;
  }finally{
    if(pendingQuery?.serial===serial)pendingQuery=null;
  }
}
for(const id of fields)$(id).addEventListener('change',()=>{
  focusGroup='';
  if(id==='category'&&snapshot)updateOptions(snapshot);
  void load();
});
$('presets').addEventListener('click',event=>{const months=Number(event.target.dataset.months);if(months){range(months);void load();}});
$('group-tabs').addEventListener('click',event=>{if(event.target.dataset.group){grouping=event.target.dataset.group==='sub'?'subcategory':event.target.dataset.group;focusGroup='';render();}});
$('donut').addEventListener('click',event=>{const id=event.target.closest('[data-category]')?.dataset.category;if(id){$('category').value=$('category').value===id?'':id;$('category').dispatchEvent(new Event('change'));}});
$('breakdown').addEventListener('click',event=>{const id=event.target.closest('[data-detail]')?.dataset.detail;if(id){focusGroup=focusGroup===id?'':id;$('group-detail').open=Boolean(focusGroup);render();}});
$('group-detail').addEventListener('toggle',()=>{if($('group-detail').open)render();});
$('reset').addEventListener('click',()=>{reset();void load();});
window.addEventListener('terakron:save-dashboard',event=>{
  const values=filters();
  for(const id of ['account','card','category','subcategory','contact']){
    if(typeof filterRestore?.[id]==='string')values[id]=filterRestore[id];
  }
  Object.assign(event.detail,values,{grouping});
});
window.addEventListener('terakron:workspace',event=>{
  aiGeneration++;aiEnabled=false;$('ai').hidden=true;$('ai').replaceChildren();
  generation++;reset();
  for(const id of ['account','card','category','subcategory','contact']){
    const field=$(id);
    field.replaceChildren(field.options[0]);
  }
  for(const id of ['period-label','balances','donut','result-values','breakdown','group-title','group-values',
    'invoice','goals','account-balances','wealth','agenda','recent'])$(id).replaceChildren();
  for(const canvas of root.querySelectorAll('canvas'))canvas.width=canvas.width;
  $('group-detail').open=false;
  const saved=event.detail?.dashboardFilters;
  if(!saved)return;
  const {start,end}=saved;
  if(typeof start==='string'&&typeof end==='string'&&
    /^\d{4}-\d{2}-\d{2}$/.test(start)&&/^\d{4}-\d{2}-\d{2}$/.test(end)){
    const span=(Date.parse(end)-Date.parse(start))/86400000;
    if(span>=0&&span<366&&start.slice(0,4)>='1902'&&end.slice(0,4)<='9998'){
      $('start').value=start;$('end').value=end;
      if(!$('start').value||!$('end').value)range(3);
    }
  }
  if(['all','actual','planned'].includes(saved.status))$('status').value=saved.status;
  if(['category','subcategory','contact'].includes(saved.grouping))grouping=saved.grouping;
  filterRestore=saved;
});
window.addEventListener('terakron:dashboard',()=>{if(!$('start').value)range(3);void loadAISetting();void load();});
window.addEventListener('terakron:ai-setting-changed',event=>{if(event.detail?.workspace===workspace){aiGeneration++;aiEnabled=event.detail.enabled===true;render();}});
window.addEventListener('terakron:refresh',()=>{generation++;snapshot=null;cancelPeriodQuery();clearRecentRequest();void load();});
window.addEventListener('resize',render);
})();
