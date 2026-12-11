'use strict';

async function openFinancialReports() {
  const owner=workspace, session=accessGeneration;
  const base='/api/workspaces/'+owner+'/';
  const prior=document.getElementById('financial-reports');
  if(prior?.open)return;
  prior?.remove();
  const el=(tag,text)=>{const node=document.createElement(tag);if(text!=null)node.textContent=text;return node};
  const dialog=el('dialog');dialog.id='financial-reports';dialog.setAttribute('aria-labelledby','report-heading');
  const header=el('header'),heading=el('h2','Relatórios'),close=el('button','Fechar');
  heading.id='report-heading';close.type='button';close.onclick=()=>dialog.close();header.append(heading,close);
  const layout=el('div'),sidebar=el('aside'),panel=el('section'),nav=el('nav');
  layout.className='report-layout';nav.setAttribute('aria-label','Consultas disponíveis');
  const label=(name,field,parent)=>{const l=el('label',name);field.setAttribute('aria-label',name);l.append(field);parent.append(l);return l};
  const search=el('input');search.type='search';label('Pesquisar relatório',search,sidebar);
  const groups={'Patrimônio e Orçamento':['Balanço patrimonial','Evolução do balanço patrimonial','Totais por categoria','Evolução por categoria','Evolução das metas','Comparação entre períodos','Totais por contato','Evolução por contato'],'Controle das Contas':['Fluxo de caixa','Lançamentos de caixa','Contas a pagar','Contas a receber','Contas pagas','Contas recebidas'],'Detalhamento de Receitas e Despesas':['Lançamentos por categoria','Lançamentos por contato']};
  const names=Object.values(groups).flat();
  const select=(name,parent,choices)=>{const node=el('select');for(const [id,text] of choices)node.add(new Option(text,id));label(name,node,parent);return node};
  const group=select('Grupo',sidebar,[['','Todos'],...Object.keys(groups).map(g=>[g,g])]);sidebar.append(nav);
  const title=el('h3'),filters=el('div'),body=el('div');filters.className='report-filters';body.setAttribute('aria-live','polite');
  const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Sao_Paulo',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
  function moveMonth(month,delta){const [y,m]=month.split('-').map(Number);return new Date(Date.UTC(y,m-1+delta,1)).toISOString().slice(0,7)}
  const monthText=s=>new Intl.DateTimeFormat('pt-BR',{month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(s+'-01T12:00:00Z'));
  const months=Array.from({length:120},(_,i)=>{const s=moveMonth(today.slice(0,7),-i);return [s,monthText(s)]});
  const end=select('Competência final',filters,months);
  const duration=select('Período',filters,[[1,'1 mês'],[3,'3 meses'],[6,'6 meses'],[12,'12 meses']]);
  const compare=select('Fim do período A',filters,months);compare.selectedIndex=1;
  const account=select('Conta',filters,[['','Todas as contas']]);
  const basis=select('Critério',filters,[['cash','Caixa'],['accrual','Competência']]);
  const unit=select('Unidade',filters,[['BRL','Reais'],['IPCA','Reais corrigidos pelo IPCA'],['USD','Dólares']]);
  const reference=select('Competência-base do IPCA',filters,months);
  const status=select('Situação',filters,[]);
  const setStatus=values=>{status.replaceChildren(...values.map(([v,t])=>new Option(t,v)))};
  panel.append(title,filters,body);layout.append(sidebar,panel);dialog.append(header,layout);document.body.append(dialog);
  dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();
  const valid=()=>workspace===owner&&accessGeneration===session&&dialog.open;
  let selected=0,version=0;
  const folded=s=>s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
  function menu(){
    nav.replaceChildren();
    for(const [groupName,items] of Object.entries(groups)){
      const matches=items.filter(n=>(!group.value||group.value===groupName)&&folded(n).includes(folded(search.value)));
      if(!matches.length)continue;
      nav.append(el('h4',groupName));
      for(const name of matches){const button=el('button',name);button.type='button';
        if(names[selected]===name)button.setAttribute('aria-current','page');
        button.onclick=()=>{selected=names.indexOf(name);menu();configure();refresh();nav.querySelector('[aria-current]')?.focus()};nav.append(button)}
    }
    if(!nav.children.length)nav.append(el('p','Nenhum relatório encontrado.'));
  }
  const visibility=(node,show)=>node.parentElement.hidden=!show;
  function configure(){
    title.textContent=names[selected];visibility(duration,selected!==0);visibility(account,selected>=2&&selected!==4);
    visibility(compare,selected===5);visibility(basis,[2,3,5,6,7].includes(selected));
    visibility(unit,selected===1);visibility(reference,selected===1&&unit.value==='IPCA');
    visibility(status,selected>=9);setStatus(selected===9?[['','Todas'],['Confirmado','Confirmadas'],['Conciliado','Conciliadas'],['planned','Previstas']]:
      selected===10||selected===11?[['','Todos'],['late','Vencidas'],['future','A vencer']]:
      selected<=13?[['','Todos'],['Confirmado','Confirmado'],['Conciliado','Conciliado']]:[['','Todas'],['actual','Realizadas'],['planned','Previstas']]);
  }
  const caches=new Map();
  function read(route){if(!caches.has(route)){const result=api(base+route).catch(err=>{caches.delete(route);throw err});caches.set(route,result)}return caches.get(route)}
  const dateText=d=>d?d.split('-').reverse().join('/'):'—';
  const brl=c=>c==null?'Sem cobertura':money.format(c/100);
  const pct=(v,base)=>base?((v/Math.abs(base))*100).toLocaleString('pt-BR',{maximumFractionDigits:2})+'%':'—';
  const actual=r=>r.state==='Confirmado'||r.state==='Conciliado';
  const sum=rows=>rows.reduce((v,r)=>v+r.cents,0);
  const amountText=(v,currency)=>currency==='USD'&&v!=null?(v/100).toLocaleString('pt-BR',{style:'currency',currency:'USD'}):brl(v);
  function line(parent,name,cents,note='',currency='BRL'){
    const row=el('div'),nameCell=el('span',name),amount=el('span',amountText(cents,currency));
    if(note)nameCell.append(el('small',note));if(cents<0)amount.className='negative';
    row.className='report-row';row.append(nameCell,amount);parent.append(row);
  }
  function details(parent,label,cents,currency='BRL'){
    const area=el('details'),summary=el('summary',label);
    if(cents!==undefined){
      const amount=el('span',amountText(cents,currency));
      if(cents<0)amount.className='negative';
      summary.append(' · ',amount);
    }
    area.append(summary);parent.append(area);return area;
  }
  function cashLine(area,r){line(area,r.description,r.cents,[dateText(r.day),r.account,r.state,r.is_transfer?'Transferência':''].filter(Boolean).join(' · '))}
  const params=planned=>new URLSearchParams({...account.value?{account_id:account.value}:{},include_planned:planned?'1':'0'});
  function periodMonths(last,n){return Array.from({length:n},(_,i)=>moveMonth(last,i+1-n))}
  function groupBy(rows,key){const result=new Map();for(const row of rows){const k=key(row);if(!result.has(k))result.set(k,[]);result.get(k).push(row)}return result}
  let categoryRows=[],contactRows=[];
  function chart(parent,points,currency){
    const values=points.map(p=>p.value).filter(v=>v!=null);if(!values.length)return;
    const low=Math.min(...values,0),high=Math.max(...values,0),ns='http://www.w3.org/2000/svg';
    const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 500 114');svg.setAttribute('role','img');
    svg.setAttribute('aria-label','Série por competência, com valores na tabela abaixo');svg.classList.add('report-chart');
    let lastPoint;
    for(const [i,p] of points.entries()){
      if(p.value==null){lastPoint=null;continue}
      const x=12+i*476/Math.max(1,points.length-1),y=104-94*(p.value-low)/(high-low||1);
      if(lastPoint){const line=document.createElementNS(ns,'line');
        for(const [a,v] of Object.entries({x1:lastPoint.x,y1:lastPoint.y,x2:x,y2:y}))line.setAttribute(a,v);svg.append(line)}
      const dot=document.createElementNS(ns,'circle');dot.setAttribute('cx',x);dot.setAttribute('cy',y);dot.setAttribute('r',3);
      const text=document.createElementNS(ns,'title');text.textContent=monthText(p.month)+' · '+amountText(p.value,currency);dot.append(text);svg.append(dot);lastPoint={x,y};
    }parent.prepend(svg);
  }
  function category(id){return categoryRows.find(c=>c.id===id)}
  const contactName=id=>contactRows.find(c=>c.id===id)?.name||'Sem contato';
  const catName=id=>category(id)?.label||category(id)?.name||'Sem categoria';
  function categoryRoot(id){const c=category(id);return c?.parent_id||c?.id||null}
  async function draw(out,idx,last,n){
    const keys=periodMonths(last,idx===0?1:n);
    if(idx===0||idx===1){
      let first,prior,indexes=null;const points=[],currency=idx===1?unit.value:'BRL',baseMonth=reference.value;
      if(currency==='IPCA'&&!keys.includes(baseMonth))throw Error('Escolha a competência-base dentro do período exibido.');
      if(currency!=='BRL')indexes=await read('report-index/'+(currency==='USD'?1:433)+'/'+keys[0]+'/'+last);
      for(const k of keys){
        const w=await read('investment-balance/'+k);
        if(idx===0){
          for(const [name,total,cash,positions] of [['Ativo',w.covered_assets_cents,w.cash_assets_cents,w.position_assets_cents],['Passivo',w.covered_liabilities_cents,w.cash_liabilities_cents,w.position_liabilities_cents]]){
            const d=details(out,name,total);line(d,'Contas',cash,pct(cash,total));line(d,'Investimentos',positions,pct(positions,total));
          }
          line(out,'Patrimônio líquido',w.net_cents,'Posição em '+dateText(w.day));
        }else{
          let value=w.net_cents,note=dateText(w.day);
          if(currency==='USD'){
            const rate=indexes.months[k];value=rate&&value!=null?Math.round(value/Number(rate.value)):null;
            note=rate?indexes.source+' · '+dateText(rate.day)+' · R$ '+rate.value.replace('.',',')+' por US$':'Câmbio indisponível';
          }else if(currency==='IPCA'){
            const rates=keys.filter(m=>m>(k<baseMonth?k:baseMonth)&&m<=(k>baseMonth?k:baseMonth));
            const covered=indexes.months[k]&&indexes.months[baseMonth]&&rates.every(m=>indexes.months[m]);
            const factor=covered?rates.reduce((f,m)=>f*(1+Number(indexes.months[m].value)/100),1):null;
            value=factor!=null&&value!=null?Math.round(k<=baseMonth?value*factor:value/factor):null;
            note=covered?indexes.source+' · Base '+monthText(baseMonth):'Índice indisponível para a conversão';
          }
          if(k===keys[0])first=value;points.push({month:k,value});
          const d=details(out,monthText(k),value,currency);
          line(d,'Fechamento',value,note,currency);
          line(d,'Variação no mês',prior!=null&&value!=null?value-prior:null,prior&&value!=null?pct(value-prior,prior):'',currency);
          line(d,'Variação acumulada',first!=null&&value!=null?value-first:null,first&&value!=null?pct(value-first,first):'',currency);
          prior=value;
        }
        if(!w.cash_covered||Object.keys(w.missing_positions||{}).length)out.append(el('p','Cobertura parcial em '+monthText(k)));
      }
      if(idx===1)chart(out,points,currency);return;
    }
    if(idx===4){
      for(const k of keys){const data=await read('budget/'+k),month=details(out,monthText(k));month.open=keys.length===1;
        for(const r of data.rows){const g=details(month,r.name+' · '+(r.kind==='income'?'Receita':'Despesa'));for(const item of [r,...r.children]){
          const scope=item===r?g:details(g,item.name);
          if(item.planned==null)scope.append(el('p','Sem meta para a competência'));else line(scope,'Meta',item.planned);
          line(scope,'Realizado',item.actual);
        }}
      } return;
    }
    const withPlanning=idx>=9;
    async function ledger(k){return read('report-ledger/'+k+'?'+params(withPlanning))}
    if(idx>=8&&idx<=13){
      let total=0,count=0;const points=[];
      for(const k of keys){const data=await ledger(k),period=details(out,monthText(k));period.open=keys.length===1;
        if(idx===8||idx===9){
          const s=data.summary;
          line(period,'Saldo anterior',s.previous);if(s.initial)line(period,'Saldo inicial no período',s.initial);
          if(idx===8){line(period,'Entradas',s.income+s.transfer_in);line(period,'Saídas',-s.expense-s.transfer_out);line(period,'Resultado',s.income+s.transfer_in-s.expense-s.transfer_out)}
          else{let balance=s.previous;const openings=await read('accounts');
            const applicable=openings.filter(a=>(!account.value||a.id===Number(account.value))&&!a.card_id&&a.account_type!=='card'&&a.initial_day?.startsWith(k));
            const daily=[...data.rows,...applicable.map(a=>({day:a.initial_day,cents:a.initial_cents,description:'Saldo inicial',account:a.name,state:'Abertura'}))].sort((a,b)=>a.day.localeCompare(b.day)||Number(b.state==='Abertura')-Number(a.state==='Abertura'));
            for(const r of daily){
              const realized=actual(r)||r.state==='Abertura';
              if(realized&&balance!=null)balance+=r.cents;
              const visible=!status.value||r.state===status.value||(status.value==='planned'&&!realized);
              if(!visible)continue;
              cashLine(period,r);
              if(realized)line(period,'Saldo realizado',balance);
            }
          }
          line(period,'Saldo final realizado',s.final);points.push({month:k,value:s.final});continue;
        }
        const planned=idx<=11,expense=idx===10||idx===12;
        const rows=data.rows.filter(r=>!r.is_transfer&&(expense?r.cents<0:r.cents>0)&&actual(r)!==planned&&(!status.value||(planned?(status.value==='late'?r.day<today:r.day>=today):r.state===status.value)));
        for(const r of rows)cashLine(period,r);line(period,'Subtotal',sum(rows));total+=sum(rows);count+=rows.length;
      }
      if(idx>=10)line(out,'Total',total,count+' lançamento(s)');if(idx===8)chart(out,points,'BRL');return;
    }
    const useContact=[6,7,15].includes(idx), categorize=r=>useContact?contactName(r.contact_id):catName(categoryRoot(r.category_id));
    async function entries(k){
      if(idx<8&&basis.value==='accrual'){
        const lastDay=new Date(Date.UTC(Number(k.slice(0,4)),Number(k.slice(5,7)),0)).toISOString().slice(0,10);
        const data=await read('dashboard?start='+k+'-01&end='+lastDay);
        return data.economic.filter(r=>r.state==='actual'&&r.day.startsWith(k)&&(!account.value||String(r.account)===account.value)).map(r=>({...r,category_id:r.subcategory||r.category,contact_id:r.contact}));
      }
      const data=await ledger(k);
      return data.rows.filter(r=>!r.is_transfer&&(idx<14?actual(r):!status.value||actual(r)===(status.value==='actual'))).map(r=>({...r,kind:r.cents<0?'expense':'income'}));
    }
    const values=[];for(const k of keys)values.push(...await entries(k));
    if(idx===5){
      const older=[];for(const k of periodMonths(compare.value,n))older.push(...await entries(k));
      const key=r=>(r.kind==='income'?'Receita · ':'Despesa · ')+categorize(r);
      const a=groupBy(older,key),b=groupBy(values,key);
      for(const name of new Set([...a.keys(),...b.keys()])){const va=sum(a.get(name)||[]),vb=sum(b.get(name)||[]);const d=details(out,name);line(d,'Período A',va);line(d,'Período B',vb);line(d,'Diferença',vb-va,pct(vb-va,va))}return;
    }
    for(const kind of ['income','expense']){
      const rows=values.filter(r=>r.kind===kind),gross=sum(rows);
      const partition=details(out,kind==='income'?'Receitas':'Despesas',gross);partition.open=true;
      for(const [name,items] of groupBy(rows,categorize)){
        const total=sum(items),area=details(partition,name,total);
        if(idx===2||idx===6){line(area,'Participação no grupo',total,pct(Math.abs(total),gross));
          if(!useContact)for(const [sub,subrows] of groupBy(items,r=>catName(r.category_id)))line(area,sub,sum(subrows));
        }else if(idx===3||idx===7){for(const k of keys)line(area,monthText(k),sum(items.filter(row=>row.day.startsWith(k))));line(area,'Média mensal',Math.round(total/keys.length));line(area,'Total',total)}
        else if(useContact){for(const r of items)cashLine(area,r)}
        else for(const [sub,subrows] of groupBy(items,r=>catName(r.category_id))){const d=details(area,sub,sum(subrows));for(const r of subrows)cashLine(d,r)}
      }
    }
  }
  async function refresh(){const request=++version,idx=selected,result=el('div');body.textContent='Consultando…';
    try{await draw(result,idx,end.value,Number(duration.value));if(!result.children.length)result.append(el('p','Nenhum lançamento corresponde aos filtros.'));if(valid()&&request===version)body.replaceChildren(...result.childNodes)}
    catch(error){if(valid()&&request===version)body.textContent=error.message}
  }
  search.oninput=menu;group.onchange=menu;filters.onchange=event=>{
    if(event.target===end)reference.value=end.value;
    visibility(reference,selected===1&&unit.value==='IPCA');refresh();
  };menu();configure();
  try{const [accounts,categories,contacts]=await Promise.all(['accounts','categories','contacts'].map(read));if(!valid())return;
    categoryRows=categories;contactRows=contacts;
    for(const a of accounts.filter(a=>!a.card_id&&a.account_type!=='card'))account.add(new Option(a.name,a.id));await refresh()
  }catch(error){if(valid())body.textContent=error.message}
}
