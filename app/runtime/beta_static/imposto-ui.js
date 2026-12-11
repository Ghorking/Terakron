'use strict';
// r79: Imposto de renda (Em teste) — apuração mensal com detalhe e ajustes salvos, e auxílio à declaração anual.
(function(){
  const MONTHS=['janeiro','fevereiro','março','abril','maio','junho','julho','agosto','setembro','outubro','novembro','dezembro'];
  const state={monthlyYear:null,annualYear:null,annualEx:false,gcapYear:null};
  function el(tag,text,cls){const node=document.createElement(tag);if(text!=null)node.textContent=text;if(cls)node.className=cls;return node}
  function badge(){const b=el('span','Em teste','badge-test');b.title='Função em teste: confira os valores no programa da Receita Federal';return b}
  function money(ctx,cents,target){const span=target||el('span');if(cents==null){span.textContent='—';return span}ctx.signed(cents,span);return span}
  function parseMoney(text){
    let v=String(text||'').replace(/R\$|\s/g,'');if(!v)return null;
    if(v.includes(','))v=v.replace(/\./g,'').replace(',','.');
    const n=Number(v);if(!Number.isFinite(n)||n<0)throw new Error('Informe um valor em reais, sem sinal negativo.');
    return Math.round(n*100);
  }
  function monthName(month){const [y,m]=month.split('-');return MONTHS[Number(m)-1]+' de '+y}
  function yearSelect(first,last,value,onchange){
    const select=el('select');select.setAttribute('aria-label','Ano');
    for(let y=last;y>=first;y--)select.add(new Option(String(y),String(y),false,y===value));
    select.onchange=()=>onchange(Number(select.value));return select;
  }
  function header(ctx,title,extra){
    const head=el('div',null,'investment-tax-head');const h=el('h3',title);h.append(' ',badge());head.append(h,...extra);
    ctx.body.append(head);
  }
  function query(ctx,extra){const p=new URLSearchParams(extra||{});if(ctx.account.value)p.set('account',ctx.account.value);const s=p.toString();return s?'?'+s:''}

  async function monthly(ctx){
    const now=new Date();const current=now.getFullYear();
    const year=state.monthlyYear||current;
    ctx.body.replaceChildren(el('p','Calculando a apuração…'));
    const data=await ctx.api(ctx.base+'investment-review/ir-apuracao/'+year+'-12'+query(ctx));
    if(!ctx.latest())return;
    ctx.body.replaceChildren();
    header(ctx,'Apuração mensal',[yearSelect(data.first_year,current,year,y=>{state.monthlyYear=y;ctx.refresh()})]);
    ctx.body.append(el('p',data.notice,'investment-tax-notice'));
    if(!data.editable)ctx.body.append(el('p','Com uma conta escolhida a apuração fica só para consulta. Escolha Todas as contas para salvar ajustes.','investment-tax-info'));
    const lastMonth=year<current?12:now.getMonth()+1;
    const closed=data.months.slice(0,year<current?12:now.getMonth());
    const next=closed.find(m=>!m.saved&&(m.operations||m.due||m.accumulated||m.carried_in))||closed.find(m=>!m.saved);
    if(next){
      ctx.body.append(el('p','Salve as apurações em ordem: os ajustes de um mês alteram os meses seguintes.','investment-tax-info'));
      const card=el('section',null,'investment-tax-next');
      const title=el('h4','Próxima apuração: '+monthName(next.month));
      const open=el('button','Detalhar apuração','primary');open.type='button';open.onclick=()=>detail(ctx,next.month,year);
      card.append(title,open,facts(ctx,next));ctx.body.append(card);
    }
    const list=el('div',null,'investment-tax-months');
    for(const m of data.months.slice(0,lastMonth).reverse()){
      const card=el('article',null,'investment-tax-month');
      const h=el('h4',m.label);
      const status=el('span',m.saved?'Salva':m.month.slice(5)==String(now.getMonth()+1).padStart(2,'0')&&year===current?'Em andamento':'Em aberto','investment-tax-status'+(m.saved?' saved':''));
      h.append(' ',status);
      const actions=el('div',null,'investment-tax-actions');
      const look=ctx.icon('search','Detalhar a apuração de '+m.label,()=>detail(ctx,m.month,year));actions.append(look);
      if(m.saved&&data.editable)actions.append(ctx.icon('trash','Descartar os ajustes salvos de '+m.label,async()=>{
        if(!confirm('Descartar os ajustes salvos de '+m.label+'? A apuração volta ao cálculo automático.'))return;
        await ctx.api(ctx.base+'invest-tax-month',{month:m.month,adjustments:'remover',request_key:crypto.randomUUID()});ctx.refresh();
      }));
      card.append(h,actions,facts(ctx,m));list.append(card);
    }
    ctx.body.append(list);
  }
  function facts(ctx,m){
    const dl=el('dl',null,'investment-tax-facts');
    for(const [label,value] of [['Imposto devido',money(ctx,m.total)],['Vencimento',el('span',ctx.noteDay(m.due_day))]]){
      const f=el('div');f.append(el('dt',label));const dd=el('dd');dd.append(value);f.append(dd);dl.append(f);
    }
    if(m.accumulated){const f=el('div');f.append(el('dt','Acumulado para o mês seguinte'));const dd=el('dd');dd.append(money(ctx,m.accumulated));f.append(dd);dl.append(f)}
    return dl;
  }

  async function detail(ctx,month,year){
    const dialog=el('dialog',null,'investment-tax-dialog');dialog.setAttribute('aria-label','Apuração de Imposto de Renda');
    document.body.append(dialog);dialog.addEventListener('close',()=>dialog.remove(),{once:true});
    dialog.append(el('p','Carregando apuração…'));dialog.showModal();
    let data,notes;
    try{[data,notes]=await Promise.all([ctx.api(ctx.base+'investment-review/ir-apuracao/'+year+'-12'+query(ctx)),
      ctx.api(ctx.base+'investment-review/ir/'+month+query(ctx)).catch(()=>null)])}
    catch(error){dialog.replaceChildren(el('p',error.message));return}
    const m=data.months.find(x=>x.month===month);
    const draft={...m.adjustments};
    dialog.replaceChildren();
    const top=el('header',null,'investment-tax-dialog-head');
    const close=ctx.icon('close','Fechar',()=>dialog.close());
    const title=el('h3','Apuração de Imposto de Renda · '+m.label);title.append(' ',badge());
    const save=el('button','Salvar','primary');save.type='button';save.disabled=!data.editable;
    if(!data.editable)save.title='Escolha Todas as contas para salvar a apuração.';
    const message=el('p',null,'investment-tax-message');message.setAttribute('role','status');
    top.append(close,title,save);dialog.append(top,message);
    const layout=el('div',null,'investment-tax-layout');const main=el('section');const side=el('aside',null,'investment-tax-side');
    layout.append(main,side);dialog.append(layout);
    const tabs=el('div',null,'investment-tax-tabs');tabs.setAttribute('role','tablist');
    const summary=el('div'),operations=el('div');operations.hidden=true;
    for(const [label,panel] of [['Resumo',summary],['Operações',operations]]){
      const b=el('button',label);b.type='button';b.setAttribute('role','tab');b.setAttribute('aria-selected',String(panel===summary));
      b.onclick=()=>{for(const x of tabs.children)x.setAttribute('aria-selected',String(x===b));summary.hidden=panel!==summary;operations.hidden=panel!==operations};
      tabs.append(b);
    }
    main.append(tabs,summary,operations);
    function row(target,label,cents,{key,indent,strong}={}){
      const line=el('div',null,'tax-row'+(indent?' indent':'')+(strong?' strong':''));
      const name=el('span',label);const value=el('span',null,'tax-value');
      const show=()=>{value.replaceChildren(money(ctx,key&&key in draft?draft[key]:cents))};show();
      line.append(name);
      if(key&&data.editable){
        const edit=ctx.icon('edit','Editar '+label,()=>{
          const input=el('input');input.inputMode='decimal';input.setAttribute('aria-label',label);
          const start=key in draft?draft[key]:cents;input.value=start==null?'':(start/100).toLocaleString('pt-BR',{minimumFractionDigits:2});
          value.replaceChildren(input);input.focus();input.select();
          const commit=()=>{try{const v=parseMoney(input.value);if(v==null)delete draft[key];else draft[key]=v;message.textContent='Ajuste anotado. Salve para recalcular a apuração.';show()}catch(error){message.textContent=error.message;input.focus()}};
          input.onchange=commit;input.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();commit()}if(e.key==='Escape'){e.preventDefault();show()}};
        });
        edit.classList.add('tax-edit');name.append(' ',edit);
      }
      line.append(value);target.append(line);
    }
    function pool(key,title,rate){
      const p=m.pools[key];const box=el('section',null,'tax-section');box.append(el('h4',title));
      if(key==='comum')row(box,'Total de vendas de ações considerado no limite de isenção',m.stock_sales);
      row(box,key==='fii'?'Resultado do mês':'Resultados apurados',p.result,{strong:true});
      for(const [kind,value] of Object.entries(p.by_kind))row(box,kind,value,{indent:true});
      if(key==='comum'&&m.exempt_gain)row(box,'Ganho isento em ações (vendas até R$ 20 mil)',m.exempt_gain,{indent:true});
      row(box,'Perdas acumuladas de meses anteriores',p.losses_before,{key:key+'.losses'});
      row(box,'Base do IR',p.base);row(box,rate+'% IR',p.tax);
      row(box,'IRRF do mês (descontado da nota)',p.irrf_note);
      row(box,'IRRF do mês (não descontado da nota)',p.irrf_extra,{key:key+'.irrf_extra'});
      row(box,'IRRF (acumulado)',p.irrf_balance,{key:key+'.irrf_balance'});
      summary.append(box);
    }
    pool('comum','Operações normais',15);pool('daytrade','Operações day trade',20);pool('fii','Fundos imobiliários · FIIs e Fiagros',20);
    const pending=[...m.uncovered.map(u=>ctx.noteDay(u.day)+' · '+u.name+' · '+u.reason),...m.outside.map(o=>ctx.noteDay(o.day)+' · '+o.name+' · '+o.kind+' fica fora da apuração automática')];
    if(pending.length){const d=el('details',null,'investment-tax-pending');d.append(el('summary','Conferir '+pending.length+' operação(ões) fora do cálculo'));for(const t of pending)d.append(el('p',t));summary.append(d)}
    // Operações do mês: vendas, day trades e notas confirmadas.
    const scroll=(headers,rows)=>{const wrap=el('div',null,'investment-tax-scroll');const t=el('table');const h=t.createTHead().insertRow();for(const x of headers){const th=el('th',x);th.scope='col';h.append(th)}const b=t.createTBody();for(const r of rows){const tr=b.insertRow();for(const c of r){const td=tr.insertCell();td.append(c)}}wrap.append(t);return wrap};
    operations.append(el('h4','Vendas'));
    if(m.sales.length)operations.append(scroll(['Data','Ativo','Classe','Quantidade','Valor de venda','Custo médio','Resultado','Origem'],m.sales.map(s=>[
      ctx.noteDay(s.day),s.name,s.kind,Number(s.quantity).toLocaleString('pt-BR',{maximumFractionDigits:8}),money(ctx,s.proceeds),money(ctx,s.cost),
      s.gain==null?el('span',s.reason||'Não apurado'):money(ctx,s.gain),s.source==='nota'?'Nota '+(s.note||''):'Resgate'])));
    else operations.append(el('p','Nenhuma venda no mês.'));
    if(m.day_trades.length){operations.append(el('h4','Day trade'));operations.append(scroll(['Data','Ativo','Classe','Resultado','Nota'],m.day_trades.map(t=>[ctx.noteDay(t.day),t.name,t.kind,money(ctx,t.result),String(t.note||'')])))}
    operations.append(el('h4','Notas do mês'));
    if(notes?.notes?.length)operations.append(scroll(['Pregão','Nota','Compras','Vendas','Custos','IRRF'],notes.notes.map(n=>{
      const link=el('button',String(n.number),'investment-review-link');link.type='button';link.title='Abrir a nota '+n.number;link.onclick=()=>{dialog.close();ctx.openNote(n.id)};
      return [ctx.noteDay(n.day),link,money(ctx,n.buys),money(ctx,n.sales),money(ctx,n.fees),money(ctx,n.regular+n.day_trade)]})));
    else operations.append(el('p','Nenhuma nota confirmada no mês.'));
    // Painel IR apurado.
    side.append(el('h4','IR apurado'));
    const total=el('span');
    const sideRow=(label,node)=>{const r=el('div',null,'tax-row');r.append(el('span',label),node);side.append(r);return r};
    sideRow('Período de apuração',el('span',ctx.noteDay(m.period_end)));
    sideRow('Vencimento',el('span',ctx.noteDay(m.due_day)));
    sideRow('IR calculado',money(ctx,m.tax));
    sideRow('IR a pagar',money(ctx,m.due));
    for(const [key,label] of [['penalty','Multa'],['interest','Juros/Encargos']]){
      const input=el('input');input.inputMode='decimal';input.setAttribute('aria-label',label);input.disabled=!data.editable;
      if(draft[key])input.value=(draft[key]/100).toLocaleString('pt-BR',{minimumFractionDigits:2});
      input.onchange=()=>{try{const v=parseMoney(input.value);if(v==null)delete draft[key];else draft[key]=v;message.textContent='';updateTotal()}catch(error){message.textContent=error.message;input.focus()}};
      sideRow(label,input);
    }
    const carried=el('span');money(ctx,m.carried_in,carried);sideRow('IR meses anteriores (acumulado)',carried);
    sideRow('Valor total a pagar',total).classList.add('strong');
    function updateTotal(){money(ctx,m.due+(draft.penalty||0)+(draft.interest||0),total)}updateTotal();
    if(m.darf)side.append(el('p','DARF código 6015 · vencimento '+ctx.noteDay(m.darf.due_day),'investment-tax-info'));
    else if(m.accumulated)side.append(el('p','Abaixo de R$ 10,00: o valor passa para o mês seguinte.','investment-tax-info'));
    save.onclick=async()=>{
      save.disabled=true;message.textContent='Salvando…';
      try{await ctx.api(ctx.base+'invest-tax-month',{month,adjustments:JSON.stringify(draft),request_key:crypto.randomUUID()});
        dialog.close();await ctx.refresh();detail(ctx,month,year);}
      catch(error){message.textContent=error.message;save.disabled=false}
    };
  }

  async function annual(ctx){
    const current=new Date().getFullYear();
    const year=state.annualYear||current-1;
    ctx.body.replaceChildren(el('p','Montando o auxílio à declaração…'));
    const data=await ctx.api(ctx.base+'investment-review/ir-anual/'+year+'-12'+query(ctx,state.annualEx?{ex:'1'}:null));
    if(!ctx.latest())return;
    ctx.body.replaceChildren();
    header(ctx,'Declaração anual',[yearSelect(Math.min(data.first_year,year),current,year,y=>{state.annualYear=y;ctx.refresh()})]);
    ctx.body.append(el('p',data.notice,'investment-tax-notice'));
    const filter=ctx.account.value?ctx.account.selectedOptions[0].textContent:'Todas as contas';
    ctx.body.append(el('p','Contas filtradas: '+filter,'investment-tax-info'));
    const section=(title)=>{const s=el('section',null,'investment-tax-annual');s.append(el('h3',title));ctx.body.append(s);return s};
    const scroll=(target,headers,rows,foot)=>{const wrap=el('div',null,'investment-tax-scroll');const t=el('table');const h=t.createTHead().insertRow();for(const x of headers){const th=el('th',x);th.scope='col';h.append(th)}const b=t.createTBody();for(const r of rows){const tr=b.insertRow();for(const c of r){const td=tr.insertCell();td.append(c)}}if(foot){const tr=t.createTFoot().insertRow();for(const c of foot){const td=tr.insertCell();td.append(c)}}wrap.append(t);target.append(wrap)};
    const asset=(name,cnpj)=>{const s=el('span');s.append(el('strong',name));if(cnpj)s.append(el('small',' '+cnpj,'tax-cnpj'));return s};
    const qty=v=>Number(v).toLocaleString('pt-BR',{maximumFractionDigits:8});
    const accountName=id=>Array.from(ctx.account.options).find(o=>o.value===String(id))?.textContent||'';
    // Bens e direitos.
    const goods=section('Bens e direitos');goods.append(el('h4','Posição em '+ctx.noteDay(year+'-12-31')));
    if(!data.groups.length)goods.append(el('p','Nenhuma posição no ano.'));
    for(const g of data.groups){
      const h=el('h4',g.label+(g.code?' · código '+g.code:''),'tax-group');goods.append(h);
      scroll(goods,['Ativo','Conta','Quantidade','Preço médio','Situação em '+ctx.noteDay((year-1)+'-12-31'),'Situação em '+ctx.noteDay(year+'-12-31'),'Saldo de mercado'],
        g.rows.map(r=>[asset(r.name,r.cnpj),accountName(r.account),qty(r.quantity),r.average==null?'—':Number(r.average).toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:8}),
          money(ctx,r.previous),money(ctx,r.current),money(ctx,r.market)]),
        ['Total','','','','',money(ctx,g.current),money(ctx,g.market||null)]);
    }
    if(data.in_transit.length){
      const transit=section('Créditos em trânsito');
      transit.append(el('p','Proventos com data no ano e pagamento depois de 31/12.','investment-tax-info'));
      for(const a of data.in_transit)scroll(transit,['Conta · '+a.account,'Pagamento','Valor'],a.items.map(i=>[i.label,ctx.noteDay(i.settlement),money(ctx,i.cents)]),['Total','',money(ctx,a.cents)]);
    }
    // Rendimentos.
    const income=section('Rendimentos com tributação exclusiva e isentos');
    const basis=el('fieldset',null,'investment-tax-basis');basis.append(el('legend','Apurar proventos pela'));
    for(const [label,ex] of [['Data de pagamento',false],['Data com (ex)',true]]){
      const l=el('label');const r=el('input');r.type='radio';r.name='tax-basis';r.checked=state.annualEx===ex;
      r.onchange=()=>{state.annualEx=ex;ctx.refresh()};l.append(r,' '+label);basis.append(l);
    }
    income.append(basis,el('p','CDB, Tesouro Direto, fundos e outros títulos de renda fixa não entram aqui: use os informes de rendimentos de cada instituição.','investment-tax-info'));
    for(const [title,groups] of [['Rendimentos isentos e não tributáveis',data.exempt],['Rendimentos sujeitos à tributação exclusiva',data.exclusive],['Outros proventos',data.other]]){
      if(!groups.length)continue;
      income.append(el('h4',title,'tax-group'));
      for(const g of groups){
        if(!g.assets.length){scroll(income,[g.label,'Valor'],[],['Total',money(ctx,g.cents)]);continue}
        scroll(income,[g.label,'Valor'],g.assets.map(a=>[asset(a.name,a.cnpj),money(ctx,a.cents)]),['Total',money(ctx,g.cents)]);
      }
    }
    if(!data.exempt.length&&!data.exclusive.length&&!data.other.length)income.append(el('p','Nenhum provento no ano.'));
    // Renda variável.
    const variable=section('Renda variável');
    variable.append(el('h4','Perdas acumuladas até dez/'+(year-1)));
    scroll(variable,['Normais','Day trade','FIIs'],[[money(ctx,-data.losses_before.comum),money(ctx,-data.losses_before.daytrade),money(ctx,-data.losses_before.fii)]]);
    variable.append(el('h4','Resumo das apurações em '+year));
    variable.append(el('p','Antes de usar estes valores, confira os detalhes de cada mês em Apuração mensal.','investment-tax-info'));
    const months=['Jan','Fev','Mar','Abr','Mai','Jun','Jul','Ago','Set','Out','Nov','Dez'];
    const rows=[['Normais · Ações, ETFs e BDRs','comum'],['Normais · IRRF','comum_irrf'],['Day trade · Ações e ETFs','daytrade'],['Day trade · IRRF','daytrade_irrf'],
      ['Normais + Day trade · IR devido','due'],['FIIs · Ganho/Perda','fii'],['FIIs · IRRF','fii_irrf'],['FIIs · IR devido','fii_due'],['Rendimentos isentos com ações','exempt']];
    const num=c=>{const s=el('span',(c/100).toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2}));if(c<0)s.className='negative';return s};
    scroll(variable,['Operações (R$)',...months,'Total'],rows.map(([label,key])=>[label,...data.summary.map(s=>num(s[key])),num(data.summary.reduce((t,s)=>t+s[key],0))]));
    variable.lastElementChild.classList.add('tax-summary');
    variable.append(el('h4','Perdas acumuladas até dez/'+year));
    scroll(variable,['Normais','Day trade','FIIs'],[[money(ctx,-data.losses_after.comum),money(ctx,-data.losses_after.daytrade),money(ctx,-data.losses_after.fii)]]);
    if(data.warnings.length){const d=el('details',null,'investment-tax-pending');d.append(el('summary','Conferir '+data.warnings.length+' aviso(s)'));for(const t of data.warnings)d.append(el('p',t));ctx.body.append(d)}
  }
  // P_IR_GCAP_01 (11/12/2026): ganho de capital na venda de bens fora da bolsa, no estilo do programa GCAP.
  function gtable(headers,rows){const wrap=el('div',null,'investment-tax-scroll');const t=el('table');const h=t.createTHead().insertRow();for(const x of headers){const th=el('th',x);th.scope='col';h.append(th)}const b=t.createTBody();for(const r of rows){const tr=b.insertRow();for(const c of r){const td=tr.insertCell();td.append(c)}}wrap.append(t);return wrap}
  function brDay(iso){return iso?iso.split('-').reverse().join('/'):'—'}
  function cents(text){return text==null?'':(text/100).toFixed(2).replace('.',',')}
  async function gcap(ctx){
    const current=new Date().getFullYear();const year=state.gcapYear||current;
    ctx.body.replaceChildren(el('p','Carregando as vendas…'));
    const data=await ctx.api(ctx.base+'investment-review/gcap/'+year+'-12');
    if(!ctx.latest())return;
    ctx.body.replaceChildren();
    const add=el('button','+ Nova venda');add.type='button';add.onclick=()=>gcapDialog(ctx,null,data.kinds);
    header(ctx,'GCAP · Ganho de capital',[yearSelect(current-10,current,year,y=>{state.gcapYear=y;ctx.refresh()}),add]);
    ctx.body.append(el('p','Vendas de bens fora da bolsa (imóvel, veículo, criptoativo e outros). O imposto usa as alíquotas progressivas de 15% a 22,5% sobre o ganho; criptoativos ficam isentos quando as vendas do mês somam até R$ 35.000,00. Isenções de imóvel e reinvestimento não são aplicadas: confira no programa GCAP da Receita.','investment-tax-info'));
    if(!data.sales.length){ctx.body.append(el('p','Nenhuma venda registrada em '+year+'.'));return}
    ctx.body.append(el('h4','Resumo mensal'));
    ctx.body.append(gtable(['Mês','Vendas','Ganho','Imposto','Vencimento'],data.months.map(m=>[monthName(m.month),money(ctx,m.sale_cents),money(ctx,m.gain_cents),money(ctx,m.tax_cents),brDay(m.due_day)])));
    ctx.body.append(el('h4','Vendas'));
    ctx.body.append(gtable(['Venda','Bem','Tipo','Aquisição','Custo','Valor da venda','Despesas','Ganho','Imposto',''],data.sales.map(s=>{
      const actions=el('span',null,'investment-tax-actions');
      actions.append(ctx.icon('edit','Editar venda de '+s.asset,()=>gcapDialog(ctx,s,data.kinds)),
        ctx.icon('trash','Excluir venda de '+s.asset,async()=>{if(!confirm('Excluir a venda de '+s.asset+'?'))return;
          try{await ctx.api(ctx.base+'invest-gcap-remove',{id:String(s.id),request_key:crypto.randomUUID()});ctx.refresh()}catch(e){alert(e.message)}}));
      return [brDay(s.sold),s.asset,s.kind_label,brDay(s.acquired),money(ctx,s.cost_cents),money(ctx,s.sale_cents),money(ctx,s.expenses_cents),money(ctx,s.gain_cents),s.exempt?'Isento':money(ctx,s.tax_cents),actions];
    })));
    const total=el('p',null,'investment-tax-info');total.append('Imposto estimado em '+year+': ',money(ctx,data.total_tax_cents));ctx.body.append(total);
  }
  function gcapDialog(ctx,sale,kinds){
    const dialog=el('dialog');dialog.className='investment-tax-dialog';
    const form=el('form');form.method='dialog';
    const head=el('div',null,'row statement-header investment-tax-dialog-head');head.append(el('h2',sale?'Editar venda':'Nova venda'));
    const close=el('button','×','icon');close.type='button';close.setAttribute('aria-label','Fechar');close.onclick=()=>dialog.close();head.append(close);
    const field=(label,input)=>{const l=el('label',label+' ');l.append(input);return l};
    const input=(name,type,value)=>{const i=el('input');i.name=name;i.type=type;i.value=value??'';if(type==='text')i.inputMode=name==='asset'?'text':'decimal';return i};
    const kind=el('select');kind.name='kind';for(const [k,label] of Object.entries(kinds))kind.add(new Option(label,k,false,sale?.kind===k));
    const grid=el('div',null,'investment-tax-basis');
    grid.append(field('Bem vendido',input('asset','text',sale?.asset)),field('Tipo',kind),
      field('Data da aquisição',input('acquired','date',sale?.acquired)),field('Custo de aquisição (R$)',input('cost','text',cents(sale?.cost_cents))),
      field('Data da venda',input('sold','date',sale?.sold)),field('Valor da venda (R$)',input('sale','text',cents(sale?.sale_cents))),
      field('Despesas da venda (R$)',input('expenses','text',sale?cents(sale.expenses_cents):'')));
    const error=el('p',null,'form-error');error.setAttribute('role','alert');error.hidden=true;
    const actions=el('div',null,'actions');const cancel=el('button','Cancelar','cancel');cancel.type='button';cancel.onclick=()=>dialog.close();
    const save=el('button','Salvar venda','primary');save.type='submit';actions.append(cancel,save);
    form.append(head,grid,error,actions);dialog.append(form);document.body.append(dialog);
    dialog.addEventListener('close',()=>dialog.remove());
    form.onsubmit=async event=>{
      event.preventDefault();error.hidden=true;save.disabled=true;
      const f=form.elements;
      try{
        await ctx.api(ctx.base+'invest-gcap-save',{id:sale?String(sale.id):'',asset:f.asset.value,kind:f.kind.value,acquired:f.acquired.value,cost:f.cost.value,sold:f.sold.value,sale:f.sale.value,expenses:f.expenses.value,request_key:crypto.randomUUID()});
        dialog.close();ctx.refresh();
      }catch(e){error.textContent=e.message;error.hidden=false;const target=e.field&&f[e.field];if(target)target.focus()}
      finally{save.disabled=false}
    };
    dialog.showModal();form.elements.asset.focus();
  }
  window.TeraKronTax={monthly,annual,gcap,parseMoney};})();
