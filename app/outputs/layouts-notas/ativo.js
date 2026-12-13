function investmentAssetPage(options) {
  const {body, toolbar, catalogue, initial, cutoff, account, base, element, action, money, noteDay,
    openCorrection, openNote, register, back, refresh, active} = options;
  // r49: classes aceitas pelo servidor (investment_records.CLASSES).
  const ASSET_CLASSES=['Fundo','Fundo de renda fixa','Fundo multimercado','Fundo de ações','Fundo cambial','FMP-FGTS','Ação','FII','FIAGRO','FI-Infra','FIP','BDR','ETF','ETF de renda fixa','Tesouro Direto','CDB','RDB','LCA','LCI','LC','LIG','CRA','CRI','LF','Debênture','Derivativo','Opção','Direito de subscrição','Contrato a termo','Mercado futuro','Criptomoeda','Moeda','Imóvel','Outros ativos','PGBL','VGBL','COE','Ação no exterior'];
  const page=element('section');
  page.className='investment-asset-page';
  const title=element('h2');
  title.tabIndex=-1;
  const header=element('header');
  const nav=element('form');
  nav.className='investment-asset-search';
  nav.setAttribute('role','search');
  nav.setAttribute('aria-label','Buscar ativo na Carteira');
  const previous=action('‹',()=>choose(selected-1));
  const next=action('›',()=>choose(selected+1));
  previous.setAttribute('aria-label','Ativo anterior');
  next.setAttribute('aria-label','Próximo ativo');
  const label=element('label','Código ou ticker na Carteira');
  const input=element('input');
  input.type='search';
  input.autocomplete='off';
  const list=element('datalist');
  list.id='investment-asset-search-codes';
  input.setAttribute('list',list.id);
  label.append(input);
  const submit=element('button','Buscar');
  submit.type='submit';
  const notice=element('p');
  notice.setAttribute('role','status');
  const matches=element('div');
  matches.className='investment-asset-match-list';
  const switches=element('div');
  switches.className='investment-asset-switches';
  switches.append(previous,label,next,submit,list);
  nav.append(switches,notice,matches);
  toolbar.querySelector('.investment-asset-search')?.remove();
  toolbar.append(nav);
  const identity=element('div'), termsLine=element('p');
  termsLine.className='investment-asset-terms';
  identity.append(title,termsLine);
  const coverage=element('span');
  coverage.className='investment-asset-coverage';
  const operations=element('details');
  operations.className='investment-asset-register';
  operations.append(element('summary','Novo lançamento'));
  const optionsPanel=element('div');
  const operationButtons=[];
  for(const [label,mode,fixedLabel] of [['Nova aplicação','fund-new','Aplicação'],
    ['Vender ou resgatar','investment-exit','Resgate'],['Registrar provento','payout-new','Cupom de juros'],
    ['Transferência de custódia','custody','Transferência de custódia'],
    // 1.0089 r4: eventos corporativos (desdobramento, grupamento, conversão...) direto do ativo, com conta e ativo preenchidos.
    ['Evento corporativo','event','Evento corporativo'],
    // 1.0089 r20 (P_LOTE19_36): cotação manual direto da página do ativo.
    ['Registrar cotação','quote-add','Registrar cotação']]){
    const button=action(label,()=>{
      operations.open=false;
      register(mode,catalogue[selected]);
    });
    operationButtons.push({button,label,fixedLabel,mode});
    optionsPanel.append(button);
  }
  operations.append(optionsPanel);
  const controls=element('div');
  controls.className='investment-asset-header-actions';
  const termsEdit=action('Editar condições do título',()=>openTermsEditor(catalogue[selected]));
  termsEdit.className='investment-review-link investment-terms-edit';
  termsEdit.title='Corrigir indexador, taxa, vencimento ou emissor sem movimentar o caixa';
  const editPosition=action('Editar posição inicial',()=>openInitialPositionEditor(catalogue[selected]));
  const editablePositions=item=>(options.initialPositions||[]).filter(row=>
    row.asset===item.id&&row.initial_value&&(!account||String(row.account)===account));
  // r41: editar o cadastro do ativo direto da página do ativo.
  // r43: Editar ativo reúne todos os dados. Renda fixa: cadastro do título com a posição inicial (data, quantidade, valor e aplicado)
  // ou, quando veio de aplicação, condições com data e valor aplicados. Demais ativos: nome, classe e identificadores.
  // r49: um só Editar ativo (pedido do Wilson): cadastro, condições, aplicação e posições na mesma janela.
  const editAsset=action('✎ Editar ativo',()=>openTermsEditor(catalogue[selected]));
  editAsset.className='investment-review-link investment-asset-edit';editAsset.title='Editar cadastro, condições do título e posições do ativo';
  controls.append(coverage,editAsset,operations);
  header.append(identity,controls);
  const rateLabels={cdi:'% do CDI',fixed:'% a.a. prefixado',ipca:'% a.a. + IPCA','cdi-plus':'% a.a. + CDI',
    selic:'% da Selic',igpm:'% a.a. + IGP-M',tr:'% a.a. + TR'};
  const rate=terms=>terms.rate!=null&&rateLabels[terms.rate_type]?
    String(terms.rate).replace('.',',')+rateLabels[terms.rate_type]:'';
  const sections=element('div');
  sections.className='investment-asset-sections';
  const summary=action('Resumo',()=>show('summary'));
  const history=action('Histórico de operações',()=>show('history'));
  const returns=action('Rentabilidade',()=>show('returns'));
  // r69: Eventos corporativos publicados pela B3 (proventos, bonificações e desdobramentos) desde 01/01/2026.
  const corporate=action('Eventos corporativos',()=>show('events'));
  sections.append(summary,history,returns,corporate);
  const content=element('div');
  const backLink=action('← Carteira',back);backLink.className='investment-back';page.append(backLink,header,sections,content);
  body.replaceChildren(page);
  let selected=Math.max(0,catalogue.findIndex(item=>item.id===initial));
  let tab=options.tab||'summary',generation=0,returnMonths=12;
  const normalize=value=>value.trim().toLocaleUpperCase('pt-BR');
  // r41: uma sugestão por ativo (antes, ticker e ISIN apareciam como duas linhas com o mesmo nome).
  const knownCodes=new Set();
  for(const item of catalogue){
    const codes=item.codes.filter(code=>!knownCodes.has(normalize(code)));
    if(!codes.length){const choice=element('option');choice.value=item.name;list.append(choice);continue;}
    for(const code of codes)knownCodes.add(normalize(code));
    const choice=element('option');
    choice.value=codes[0];
    const extra=[item.name,...codes.slice(1)].filter(text=>normalize(text)!==normalize(codes[0]));
    if(extra.length)choice.label=codes[0]+' · '+extra.join(' · ');
    list.append(choice);
  }
  nav.onsubmit=event=>{
    event.preventDefault();
    const code=normalize(input.value);
    matches.replaceChildren();
    let found=catalogue.map((item,index)=>({item,index})).filter(({item})=>item.codes.some(value=>normalize(value)===code));
    // r49: sem código exato, procura por parte do nome, ticker ou ISIN, sem diferenciar maiúsculas e acentos.
    const plain=text=>String(text||'').normalize('NFD').replace(/\p{M}/gu,'').toLocaleUpperCase('pt-BR');
    if(!found.length&&code)found=catalogue.map((item,index)=>({item,index})).filter(({item})=>[item.name,...item.codes].some(value=>plain(value).includes(plain(code))));
    if(found.length===1){choose(found[0].index);return;}
    notice.textContent=found.length?'Mais de um ativo usa esse código. Escolha o ativo.':
      code?'Nenhum ativo da Carteira com esse nome, código ou ticker.':'Informe o código ou ticker.';
    for(const {item,index} of found)matches.append(action(item.name,()=>choose(index)));
  };
  function choose(index){
    if(!catalogue[index])return;
    selected=index;
    const item=catalogue[index];
    const privateTitle=item.fixed&&!('title' in item.terms);
    for(const {button,label,fixedLabel,mode} of operationButtons){
      button.textContent=privateTitle?fixedLabel:label;
      button.hidden=(privateTitle&&mode==='event')||(item.fixed&&mode==='quote-add'); // r70: transferência de custódia para qualquer ativo (antes só títulos privados)
    }
    editPosition.hidden=!privateTitle||!editablePositions(item).length;
    title.textContent=item.terms.issuer?item.kind+' · '+item.terms.issuer:item.name;
    termsLine.textContent=[item.fullName&&item.fullName!==item.name?item.fullName:'',rate(item.terms),item.terms.expiry?'Vence em '+noteDay(item.terms.expiry):'',...item.codes].filter(Boolean).join(' · ');
    const covered=item.positions.filter(position=>position.cents!=null);
    coverage.textContent=!covered.length?'Sem cobertura':covered.length<item.positions.length?'Cobertura parcial':
      covered.some(position=>position.estimated_value)?'Inclui estimativa':'Com cotação';
    coverage.classList.toggle('has-gap',covered.length<item.positions.length);
    termsEdit.hidden=!item.fixed;
    input.value=item.codes[0]||'';
    input.placeholder=item.name;
    previous.disabled=index===0;
    next.disabled=index===catalogue.length-1;
    notice.textContent='';
    matches.replaceChildren();
    show(tab);
  }
  function field(list,label,value){
    const group=element('div');
    group.append(element('dt',label),element('dd',value));
    list.append(group);
  }
  function positionComparison(item, principal){
    const panel=element('section');
    panel.className='investment-position-comparison';
    const heading=element('div'), modes=element('fieldset');
    heading.className='investment-position-heading';
    modes.setAttribute('aria-label','Custos de aquisição');
    heading.append(element('h3','Posição atual'),modes);
    const viewport=element('div'), table=element('table'), message=element('small');
    viewport.className='investment-position-scroll';
    table.setAttribute('aria-label','Posição por conta e total');
    viewport.append(table);
    message.setAttribute('role','status');
    panel.append(heading,viewport,message);
    let withFees=true, withoutFees=null, pending=null, payouts=null;
    const qty=new Intl.NumberFormat('pt-BR',{maximumFractionDigits:8});
    const price=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',maximumFractionDigits:6});
    const percent=new Intl.NumberFormat('pt-BR',{style:'percent',maximumFractionDigits:2});
    const real=cents=>money.format(cents/100);
    const rows=item.positions;
    function render(){
      const costs=rows.map(row=>{
        if(withFees)return row.cost_cents;
        const alternate=withoutFees?.find(p=>String(p.account)===String(row.account));
        return alternate && Number(alternate.quantity)===Number(row.quantity)?alternate.cost_cents:null;
      });
      const quantities=rows.map(p=>p.quantity==null?null:Number(p.quantity));
      const values=rows.map(p=>p.cents);
      const complete=series=>[...series,series.length&&series.every(Number.isFinite)?series.reduce((a,b)=>a+b,0):null];
      const bases=complete(costs), sizes=complete(quantities), current=complete(values);
      const results=bases.map((basis,i)=>basis!=null&&current[i]!=null?current[i]-basis:null);
      const thead=element('thead'), header=element('tr'), tbody=element('tbody');
      for(const name of ['Indicador',...rows.map(p=>p.accountName),'Total']){
        const cell=element('th',name);cell.scope='col';header.append(cell);
      }
      thead.append(header);
      function line(label,numbers,format){
        const row=element('tr'), th=element('th',label);
        th.scope='row';row.append(th);
        for(const n of numbers){
          const cell=element('td',Number.isFinite(n)?format(n):'—');
          if(n<0)cell.classList.add('negative');
          row.append(cell);
        }
        tbody.append(row);
      }
      if(!principal){
        line('Quantidade',sizes,n=>qty.format(n));
        line('Custo médio',bases.map((b,i)=>b!=null&&sizes[i]>0?b/100/sizes[i]:null),n=>price.format(n));
      }
      line(principal?'Principal aplicado':'Valor investido',bases,real);
      line(rows.some(p=>p.estimated_value)?'Valor atual estimado':'Valor atual',current,real);
      line('Resultado',results,real);
      line('Variação',results.map((r,i)=>r!=null&&bases[i]>0?r/bases[i]:null),n=>percent.format(n));
      line('Proventos recebidos',complete(rows.map(p=>payouts?(payouts.get(String(p.account))||0):null)),real);
      table.replaceChildren(thead,tbody);
    }
    async function select(include){
      withFees=include;
      message.textContent='';
      render();
      if(include)return;
      if(!withoutFees){
        message.textContent='Consultando custos da nota…';
        const params=new URLSearchParams({asset:item.id});
        if(account)params.set('account',account);
        try{
          pending??=api(base+'investment-review/custos-posicao/'+cutoff+'?'+params);
          withoutFees=(await pending).positions;
        }catch(error){
          if(!withFees){
            message.textContent='Não foi possível consultar os custos. ';
            message.append(action('Tentar novamente',()=>select(false)));
          }
          return;
        }finally{pending=null;}
      }
      if(!withFees){
        message.textContent='Taxas de compra identificadas nas notas foram excluídas. Posições informadas usam o custo cadastrado.';
        render();
      }
    }
    for(const [include,label] of [[true,'Com custos'],[false,'Sem custos']]){
      const wrap=element('label'), radio=element('input');
      radio.type='radio';radio.name='position-cost-mode-'+item.id;radio.checked=include;
      wrap.append(radio,label);modes.append(wrap);
      radio.addEventListener('change',()=>select(include));
    }
    const quote=rows.find(p=>p.unit_price!=null&&p.quote?.day);
    if(quote && rows.every(p=>p.unit_price===quote.unit_price&&p.quote?.day===quote.quote.day))
      panel.append(element('small','Cotação usada · '+price.format(Number(quote.unit_price))+' em '+noteDay(quote.quote.day)));
    render();
    return {panel,showPayouts(receipts){payouts=receipts;render();}};
  }
  function renderSummary(item){
    const info=element('dl');
    info.className='investment-asset-fields';
    field(info,'Classe',item.kind);
    if(item.codes.length)field(info,'Código ou ticker',item.codes.join(' · '));
    // 1.0089 r17 (P_LOTE19_16/30): apelido visível e editável na página do ativo; em branco remove o apelido.
    {field(info,'Apelido',item.nickname||'—');const dd=info.lastElementChild?.querySelector('dd');
     if(dd){const edit=action('✎',()=>{
        const input=element('input');input.type='text';input.maxLength=40;input.value=item.nickname||'';input.setAttribute('aria-label','Apelido do ativo');
        const save=action('Salvar',async()=>{save.disabled=true;try{await api(base+'asset-nickname',{asset:String(item.id),nickname:input.value.replace(/\s+/g,' ').trim(),request_key:crypto.randomUUID()});
            item.nickname=input.value.replace(/\s+/g,' ').trim();dd.replaceChildren(item.nickname||'—',' ',edit);/* 1.0089 r22 (P_APELIDO_SALVAR_01): continua na página do ativo, com o apelido novo. */const ok=element('small',' Apelido salvo.');ok.className='investment-nickname-saved';dd.append(ok);setTimeout(()=>{(options.reloadPosition||refresh)?.(item.id,tab);},900);}catch(error){note.textContent=error.message;save.disabled=false;}});
        const cancel=action('Cancelar',()=>dd.replaceChildren(item.nickname||'—',' ',edit));
        const note=element('small','Em branco remove o apelido.');
        input.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();save.click();}if(e.key==='Escape'){e.preventDefault();e.stopPropagation();cancel.click();}});
        dd.replaceChildren(input,' ',save,' ',cancel,' ',note);input.focus();});
      edit.className='investment-review-link investment-nickname-edit';edit.title='Editar apelido';edit.setAttribute('aria-label','Editar apelido');dd.append(' ',edit);}}
    if(item.terms.issuer)field(info,'Emissor',item.terms.issuer);
    if(item.terms.expiry)field(info,'Vencimento',noteDay(item.terms.expiry));
    if(rate(item.terms))field(info,'Taxa contratada',rate(item.terms));
    const principal=['CDB','RDB','LCI','LCA','LC','LF','LIG','CRI','CRA','Debênture'].includes(item.kind);
    const metrics=element('dl');
    metrics.className='investment-asset-metrics';
    function total(label,rows,amount,unavailable){
      const partial=rows.length&&rows.length<item.positions.length;
      field(metrics,label+(partial?' · parcial':''),rows.length?money.format(rows.reduce((sum,row)=>sum+amount(row),0)/100):unavailable);
    }
    total(principal?'Principal aplicado':'Custo apurado',item.positions.filter(row=>row.cost_cents!=null),row=>row.cost_cents,'Indisponível');
    total(item.positions.some(row=>row.estimated_value)?'Valor atual com estimativas':'Valor atual',
      item.positions.filter(row=>row.cents!=null),row=>row.cents,'Sem cobertura');
    total('Resultado',item.positions.filter(row=>row.cost_cents!=null&&row.cents!=null),
      row=>row.cents-row.cost_cents,'Indisponível');
    const registration=element('section'),positions=element('section');
    registration.className=positions.className='investment-detail-panel';
    registration.append(element('h3','Cadastro'),info);
    if(item.termsHistory?.length){
      const changes=element('details');
      changes.className='investment-terms-history';
      changes.append(element('summary','Alterações das condições ('+item.termsHistory.length+')'));
      const lines=element('ul');
      for(const change of item.termsHistory)lines.append(element('li',noteDay(change.day)+' · '+change.before+' → '+change.after));
      changes.append(lines);
      registration.append(changes);
    }
    const comparison=item.positions.length?positionComparison(item,principal):null;
    const details=element('details');
    details.append(element('summary','Detalhes por conta'));
    if(comparison)positions.append(comparison.panel,details);
    else positions.append(element('h3','Posição por conta'));
    content.append(metrics,registration,positions);
    // 1.0089 r15 (P_LOTE19_50): copiar um resumo em texto do ativo (para anotar ou compartilhar).
    {const copy=action('⧉ Copiar resumo',async()=>{
       const lines=[title.textContent.trim()];
       for(const dl of [info,metrics])for(const dt of dl.querySelectorAll('dt'))lines.push(dt.textContent+': '+(dt.nextElementSibling?.textContent||''));
       if(positions.innerText.trim())lines.push('',positions.innerText.trim().replace(/\n{2,}/g,'\n'));
       if(!details.open){
         for(const heading of details.querySelectorAll('h4')){
           lines.push('',heading.textContent);
           for(const term of heading.nextElementSibling.querySelectorAll('dt')){
             const value=term.nextElementSibling.cloneNode(true);
             for(const br of value.querySelectorAll('br'))br.replaceWith(' ');
             lines.push(term.textContent+': '+value.textContent.trim());
           }
         }
       }
       try{await navigator.clipboard.writeText(lines.join('\n'));copy.textContent='✓ Copiado';}catch(error){copy.textContent='Não foi possível copiar';}
       setTimeout(()=>{copy.textContent='⧉ Copiar resumo';},2000);});
     copy.className='investment-review-link investment-copy-summary';copy.title='Copiar o resumo do ativo como texto';metrics.after(copy);}
    // 1.0089 r15 (P_LOTE19_05/06): proventos recebidos no ano e em 12 meses, e rendimento sobre o custo.
    (async()=>{
      try{
        const now=cutoff;
        const result=await api(base+'investment-review/proventos-historico/'+now+'?asset='+encodeURIComponent(item.id)+(account?'&account='+encodeURIComponent(account):''));
        if(!metrics.isConnected)return;
        const sum=points=>points.reduce((s,p)=>s+Object.values(p.values).reduce((a,b)=>a+b,0),0);
        const year=now.slice(0,4),last12=sum(result.points),ytd=sum(result.points.filter(p=>p.month.startsWith(year)));
        field(metrics,'Proventos em '+year,money.format(ytd/100));
        field(metrics,'Proventos em 12 meses',money.format(last12/100));
        const costRows=item.positions.filter(row=>row.cost_cents!=null),cost=costRows.reduce((s,r)=>s+r.cost_cents,0);
        if(cost>0&&last12>0)field(metrics,'Rendimento sobre o custo (12 meses)',(last12/cost*100).toLocaleString('pt-BR',{maximumFractionDigits:2})+'%');
      }catch(error){}
    })();
    const pct=new Intl.NumberFormat('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2,signDisplay:'exceptZero'});
    for(const position of item.positions){
      const values=element('dl');
      values.className='investment-asset-fields';
      const principal=['CDB','RDB','LCI','LCA','LC','LF','LIG','CRI','CRA','Debênture'].includes(item.kind);
      if(!principal&&position.quantity!=null)field(values,'Quantidade',String(position.quantity).replace('.',','));
      field(values,principal?'Principal aplicado':'Custo apurado',
        position.cost_cents==null?'Indisponível':money.format(position.cost_cents/100));
      // 1.0089 r22 (P_PRECO_MEDIO_POSICAO_01): preço médio = custo apurado ÷ quantidade.
      if(!principal&&position.cost_cents!=null&&Number(position.quantity)>0)field(values,'Preço médio',new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',minimumFractionDigits:2,maximumFractionDigits:6}).format(position.cost_cents/100/Number(position.quantity)));
      if(position.unit_price!=null){field(values,'Cotação',new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',maximumFractionDigits:8}).format(position.unit_price));
        // 1.0089 r22 (P_COTACAO_FECHAMENTO_01): data e origem da cotação usada, para conferir com o fechamento.
        const q=position.quote;if(q?.day){const dd=values.lastElementChild?.querySelector('dd');if(dd){const small=element('small',(/b3|cotahist/i.test(q.source||'')?'fechamento de ':'')+noteDay(q.day)+(q.source?' · '+q.source:''));small.className='investment-quote-day';dd.append(document.createElement('br'),small);}}}
      field(values,position.estimated_value?'Valor atual estimado':'Valor atual',position.cents==null?'Sem cobertura':money.format(position.cents/100));
      if(position.estimated_value)field(values,'Origem do valor',position.estimated_value.source);
      if(position.cents!=null&&position.cost_cents!=null)field(values,'Resultado',money.format((position.cents-position.cost_cents)/100));
      // 1.0089 r29 (P_ATIVO_POSICAO_ATUAL_01): variação sobre o custo em cada conta.
      if(position.cents!=null&&position.cost_cents>0)field(values,'Variação',pct.format((position.cents-position.cost_cents)/position.cost_cents*100)+'%');
      for(const term of values.querySelectorAll('dd'))if(term.textContent.startsWith('-'))term.classList.add('negative');
      details.append(element('h4',position.accountName),values);
      // 1.0089 r30 (P_ATIVO_POSICAO_ATUAL_01): proventos dos últimos 12 meses em cada conta.
      if(item.positions.length>1&&position.account!=null)(async()=>{
        try{
          const now=cutoff;
          const result=await api(base+'investment-review/proventos-historico/'+now+'?asset='+encodeURIComponent(item.id)+'&account='+encodeURIComponent(position.account));
          if(!values.isConnected)return;
          const total=result.points.reduce((s,p)=>s+Object.values(p.values).reduce((a,b)=>a+b,0),0);
          field(values,'Proventos em 12 meses',money.format(total/100));
          if(total<0)values.lastElementChild?.querySelector('dd')?.classList.add('negative');
        }catch(error){}
      })();
    }
    // 1.0089 r29 (P_ATIVO_POSICAO_ATUAL_01): com mais de uma conta, o total consolidado do ativo.
    if(item.positions.length>1){
      const principal=['CDB','RDB','LCI','LCA','LC','LF','LIG','CRI','CRA','Debênture'].includes(item.kind);
      const all=item.positions,sumOf=key=>all.reduce((s,r)=>s+Number(r[key]||0),0);
      const quantity=all.every(r=>r.quantity!=null)?sumOf('quantity'):null;
      const cost=all.every(r=>r.cost_cents!=null)?sumOf('cost_cents'):null;
      const value=all.every(r=>r.cents!=null)?sumOf('cents'):null;
      const total=element('dl');total.className='investment-asset-fields investment-asset-total';
      if(!principal&&quantity!=null)field(total,'Quantidade',String(Math.round(quantity*1e8)/1e8).replace('.',','));
      field(total,principal?'Principal aplicado':'Valor investido (custo)',cost==null?'Indisponível':money.format(cost/100));
      if(!principal&&cost!=null&&quantity>0)field(total,'Preço médio',new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',minimumFractionDigits:2,maximumFractionDigits:6}).format(cost/100/quantity));
      field(total,'Valor atual',value==null?'Parcial ou sem cobertura':money.format(value/100));
      if(value!=null&&cost!=null)field(total,'Resultado',money.format((value-cost)/100));
      if(value!=null&&cost>0)field(total,'Variação',pct.format((value-cost)/cost*100)+'%');
      for(const term of total.querySelectorAll('dd'))if(term.textContent.startsWith('-'))term.classList.add('negative');
      details.append(element('h4','Total do ativo'),total);
    }
    // 1.0089 r30 (P_ATIVO_RESUMO_FINANCEIRO_01 / TIR de P_RENTAB_INDICADORES_01): resumo de caixa desde a primeira
    // operação, por conta e total, a partir do extrato de operações do ativo; TIR anual com o valor atual como resgate.
    {
      // 1.0089 r41 (gráficos do ativo): rentabilidade de 12 meses também no Resumo, com a tabela por período.
      {
        const chartBox=element('div');chartBox.className='asset-return-chart asset-summary-return';
        const chartStatus=element('p','Consultando rentabilidade e referências…');chartStatus.className='muted';chartStatus.setAttribute('role','status');
        const more=element('button','Ver 3, 6 ou 12 meses na aba Rentabilidade');more.type='button';more.className='investment-review-link';
        more.addEventListener('click',()=>{[...document.querySelectorAll('button,a')].find(e=>e.textContent.trim()==='Rentabilidade'&&e.offsetParent)?.click();});
        positions.append(element('h4','Rentabilidade · 12 meses'),chartStatus,chartBox,more);
        (async()=>{
          try{
            const params=new URLSearchParams({asset:item.id,months:12});
            if(account)params.set('account',account);
            const result=await api(base+'investment-review/rentabilidade/'+cutoff+'?'+params);
            if(!chartBox.isConnected)return;
            chartStatus.textContent=noteDay(result.dates[0])+' a '+noteDay(result.dates.at(-1))+' · Fechamentos mensais';
            drawAssetReturn(chartBox,result,element,noteDay);
          }catch(error){if(chartBox.isConnected)chartStatus.textContent='Rentabilidade indisponível: '+error.message;}
        })();
      }
      const box=element('div');box.className='investment-financial-summary';
      positions.append(element('h4','Resumo financeiro'),box);
      const loading=element('p','Calculando…');box.append(loading);
      (async()=>{
        try{
          const params=new URLSearchParams({asset:item.id});
          if(account)params.set('account',account);
          const data=await api(base+'investment-review/historico/'+cutoff+'?'+params);
          if(!box.isConnected)return;
          const valid=data.operations.filter(o=>o.cents!=null&&!o.snapshot&&!o.reversed&&
            (!o.settlement||o.settlement<=data.as_of)&&(!o.status||o.status==='recebido')&&!/estorn|excluíd|previst|crédito alterado|débito alterado/i.test(o.label||''));
          const received=new Map();
          for(const row of valid){
            if(row.payout_type||/^Provento|Rendimento|Dividendo|JCP|Juros/.test(row.label)){
              const key=String(row.account);
              received.set(key,(received.get(key)||0)+row.cents);
            }
          }
          comparison?.showPayouts(received);
          const accounts=[...new Set(valid.map(o=>o.account==null?'':String(o.account)))];
          const nameOf=id=>item.positions.find(p=>String(p.account)===id)?.accountName||(id?'Conta '+id:'Sem conta');
          const summarize=list=>{
            const s={buys:0,sales:0,payouts:0,daytrade:0,irrf:0,costs:0};
            for(const o of list){
              const fees=Number(o.fee_cents||0);
              const c=Number(o.cents)-fees;
              s.costs+=fees;
              if(o.payout_type||/^Provento|Rendimento|Dividendo|JCP|Juros/.test(o.label))s.payouts+=c;
              else if(c<0)s.buys+=c;else s.sales+=c;
              if(/Day trade/.test(o.label))s.daytrade+=c;
              if(o.costs){s.irrf+=Number(o.costs.irrf||0);s.costs+=Number(o.costs.iof||0)+Number(o.costs.other||0);}
            }
            s.net=s.buys+s.sales+s.payouts;return s;
          };
          const xirr=flows=>{
            const daily=new Map();
            for(const [day,cents] of flows)daily.set(day,(daily.get(day)||0)+cents);
            const dated=[...daily].filter(([,cents])=>cents!==0).sort(([a],[b])=>a.localeCompare(b));
            if(dated.length<2||!dated.some(([,c])=>c<0)||!dated.some(([,c])=>c>0))return null;
            const first=Date.parse(dated[0][0]);
            const values=dated.map(([day,cents])=>[(Date.parse(day)-first)/(365*864e5),cents]);
            const npv=rate=>values.reduce((sum,[years,cents])=>sum+cents/Math.pow(1+rate,years),0);
            let low=-0.99,high=10;
            const left=npv(low),right=npv(high);
            if(!Number.isFinite(left)||!Number.isFinite(right)||Math.sign(left)===Math.sign(right))return null;
            if(left===0)return low;
            if(right===0)return high;
            for(let i=0;i<100;i++){
              const mid=(low+high)/2,value=npv(mid);
              if(value===0)return mid;
              if(Math.sign(value)===Math.sign(left))low=mid;else high=mid;
            }
            return (low+high)/2;
          };
          const current=item.positions.every(r=>r.cents!=null)?item.positions.reduce((s,r)=>s+Number(r.cents),0):null;
          box.replaceChildren();
          const table=element('table');table.className='investment-financial-table';
          const head=table.createTHead().insertRow();
          const cols=[['Conta'],['Compras e aplicações','buys'],['Vendas e resgates','sales'],['Proventos','payouts'],['Day trade','daytrade'],['IRRF','irrf'],['Custos operacionais','costs'],['Total líquido de caixa','net']];
          for(const [label] of cols){const th=element('th',label);if(label!=='Conta')th.className='amount';head.append(th);}
          const body=table.createTBody();
          const line=(label,s)=>{const tr=body.insertRow();tr.insertCell().textContent=label;for(const [,key] of cols.slice(1)){const td=tr.insertCell();td.className='amount';const v=(key==='irrf'||key==='costs')&&s[key]?-s[key]:s[key];td.textContent=money.format(v/100);if(v<0)td.classList.add('negative');}return tr;};
          if(accounts.length>1)for(const id of accounts)line(nameOf(id),summarize(valid.filter(o=>(o.account==null?'':String(o.account))===id)));
          line('Total',summarize(valid)).classList.add('investment-financial-total');
          const wrap=element('div');wrap.className='table-wrap';wrap.append(table);box.append(wrap);
          const flows=valid.map(o=>[o.settlement||o.day,Number(o.cents)-Number(o.fee_cents||0)]);
          if(current!=null)flows.push([data.as_of,current]);
          const rate=current!=null&&!data.unpriced_transfer&&valid.some(o=>Number(o.cents)<0)&&
            !data.operations.some(o=>o.unpriced_adjustment)?xirr(flows):null;
          const dl=element('dl');dl.className='investment-asset-fields';
          field(dl,'TIR (ao ano)',rate==null?(data.unpriced_transfer?'Indisponível nesta conta: transferência de custódia sem valor de mercado registrado na data.':'Indisponível para os fluxos e a posição deste período'):pct.format(rate*100)+'%');
          if(rate!=null&&rate<0)dl.querySelector('dd:last-of-type')?.classList.add('negative');
          box.append(dl,element('p','Valores de caixa das operações registradas desde a primeira compra (posições informadas sem compra não entram). A TIR usa o valor da posição no fim do período consultado. Uma posição informada com quantidade e sem fluxo de compra correspondente impede a apuração. Os valores de caixa já descontam os custos rateados nas notas. O IRRF aparece quando informado para a operação.'));
          box.lastElementChild.className='muted investment-financial-note';
          // 1.0089 r40 (P_ATIVO_RESUMO_FINANCEIRO_01): resultado apurado pelo custo médio, day trade, proventos e IRRF.
          try{
            const result=await api(base+'investment-review/resultado-vendas/'+cutoff+'?'+params);
            if(!box.isConnected)return;
            const byAccount=result.accounts||{};
            const ids=[...new Set([...Object.keys(byAccount),...accounts.filter(Boolean)])];
            const rowsOf=id=>{
              const r=byAccount[id]||{gain:0,sales:0,daytrade:0};
              const s=summarize(valid.filter(o=>(o.account==null?'':String(o.account))===id));
              const total=r.gain==null?null:Number(r.gain)+Number(r.daytrade||0)+s.payouts-s.irrf;
              return {gain:r.gain==null?null:Number(r.gain),sales:Number(r.sales||0),daytrade:Number(r.daytrade||0),payouts:s.payouts,irrf:s.irrf,costs:s.costs,total};
            };
            const sum=list=>list.reduce((a,r)=>({gain:a.gain==null||r.gain==null?null:a.gain+r.gain,sales:a.sales+r.sales,daytrade:a.daytrade+r.daytrade,payouts:a.payouts+r.payouts,irrf:a.irrf+r.irrf,costs:a.costs+r.costs,total:a.total==null||r.total==null?null:a.total+r.total}),{gain:0,sales:0,daytrade:0,payouts:0,irrf:0,costs:0,total:0});
            const per=ids.map(id=>[id,rowsOf(id)]);
            const total=sum(per.map(([,r])=>r));
            const result_table=element('table');result_table.className='investment-financial-table investment-result-table';
            const rcols=[['Conta'],['Vendas (custo médio)','gain'],['Day trade','daytrade'],['Proventos','payouts'],['IRRF','irrf'],['Custos','costs'],['Total líquido','total']];
            const rh=result_table.createTHead().insertRow();
            for(const [label] of rcols){const th=element('th',label);if(label!=='Conta')th.className='amount';rh.append(th);}
            const rb=result_table.createTBody();
            const rline=(label,r)=>{const tr=rb.insertRow();tr.insertCell().textContent=label;for(const [,key] of rcols.slice(1)){const td=tr.insertCell();td.className='amount';let v=r[key];if((key==='irrf'||key==='costs')&&v)v=-v;td.textContent=v==null?'—':money.format(v/100);if(v==null)td.title='Há venda sem custo de aquisição ou sem valor informado; o resultado não pode ser apurado.';if(v<0)td.classList.add('negative');}return tr;};
            if(per.length>1)for(const [id,r] of per)rline(nameOf(id),r);
            rline('Total',total).classList.add('investment-financial-total');
            const rwrap=element('div');rwrap.className='table-wrap';rwrap.append(result_table);
            box.append(element('h5','Resultado desde a primeira compra'),rwrap,element('p',`Resultado apurado pelo custo médio de ${total.sales} venda${total.sales===1?'':'s'}, já com custos. IRRF e custos aparecem para conferência e já estão descontados. O total líquido soma vendas, day trade e proventos e desconta o IRRF; não inclui o resultado da posição em carteira.`));
            box.lastElementChild.className='muted investment-financial-note';
          }catch(error){if(box.isConnected)box.append(Object.assign(element('p','Resultado das vendas indisponível: '+error.message),{className:'muted investment-financial-note'}));}
        }catch(error){if(box.isConnected)loading.textContent='Resumo indisponível: '+error.message;}
      })();
    }
    for(const value of metrics.querySelectorAll('dd'))if(value.textContent.startsWith('-'))value.classList.add('negative');
  }
  function renderReturn(item,request){
    const heading=element('h3','Rentabilidade acumulada');
    const period=element('select');
    for(const count of [3,6,12])period.add(new Option(count+' meses',count));
    period.value=String(returnMonths);
    const label=element('label','Período ');
    label.append(period);
    const status=element('p');
    status.setAttribute('role','status');
    const chart=element('div');
    chart.className='asset-return-chart';
    content.append(heading,label,status,chart);
    let query=0;
    async function load(){
      const current=++query;
      returnMonths=Number(period.value);
      status.textContent='Consultando rentabilidade e referências…';
      chart.replaceChildren();
      const params=new URLSearchParams({asset:item.id,months:returnMonths});
      if(account)params.set('account',account);
      try{
        const result=await api(base+'investment-review/rentabilidade/'+cutoff+'?'+params);
        if(!active()||!chart.isConnected||request!==generation||current!==query)return;
        const last=result.dates.at(-1);
        status.textContent=noteDay(result.dates[0])+' a '+noteDay(last)+' · Fechamentos mensais'+
          (result.estimated?' · Inclui estimativa bruta contratual':'');
        drawAssetReturn(chart,result,element,noteDay);
      }catch(error){
        if(active()&&chart.isConnected&&request===generation&&current===query)status.textContent=error.message;
      }
    }
    period.onchange=load;
    load();
  }

  async function renderEvents(item,request){
    const loading=element('p','Consultando a B3…');loading.setAttribute('role','status');content.append(loading);
    let data;
    try{data=await api(base+'investment-review/proventos-b3/'+new Date().toLocaleDateString('sv-SE').slice(0,7)+'?asset='+encodeURIComponent(item.id));}
    catch(error){if(request===generation)loading.textContent=error.message;return;}
    if(!active()||!page.isConnected||request!==generation)return;
    content.replaceChildren();
    const panel=element('section');panel.className='investment-detail-panel investment-asset-events';
    panel.append(element('h3','Proventos publicados pela B3 desde 01/01/2026'));
    const labels={dividend:'Dividendo',jcp:'JCP',yield:'Rendimento',restitution:'Restituição de capital',amortization:'Amortização'};
    const rows=data.rows||[];
    if(rows.length){
      // r69: caixa por linha (e marcar todas) para registrar os novos ou atualizar os divergentes, um a um ou em lote.
      const tools=window.terakronPayoutTools;
      const table=element('table');table.className='investment-merge-compare investment-asset-events-table';
      const head=element('tr'),all=element('input');all.type='checkbox';all.setAttribute('aria-label','Marcar todos');
      const first=element('th');first.append(all);head.append(first);
      for(const t of ['Tipo','Data-com','Pagamento','Qtd.','Valor/cota','Líquido','Conta','Situação'])head.append(element('th',t));table.append(head);
      const checks=[];
      for(const row of rows){
        const tr=element('tr'),cell=element('td'),check=element('input');check.type='checkbox';
        const actionable=!row.registered||row.divergent;check.disabled=!actionable;check.setAttribute('aria-label','Selecionar '+noteDay(row.payment_day));
        cell.append(check);tr.append(cell);
        const net=row.divergent?money.format(Number(row.registered_net))+' → '+money.format(Number(row.net)):money.format(Number(row.net));
        for(const t of [labels[row.payout_type]||row.payout_type,noteDay(row.com_day),noteDay(row.payment_day),row.quantity.replace('.',','),
          Number(row.rate).toLocaleString('pt-BR',{maximumFractionDigits:6}),net,row.account_name])tr.append(element('td',t));
        const state=element('td',row.divergent?'Divergente':row.registered?'Registrado':'A registrar');
        if(row.divergent){state.className='investment-event-divergent';state.title='Valor registrado '+money.format(Number(row.registered_net))+'; pela posição atual na data-com, '+money.format(Number(row.net))+'.';
          // 1.0089 r2: Atualizar (valor da B3) e Excluir sempre disponíveis no divergente, pela operação de origem em pop-up.
          const change=window.terakronInvestmentChange,refresh=async()=>{if(request===generation&&tab==='events')show('events');};
          const payoutRow={entry_id:row.entry_id,label:labels[row.payout_type]||'Provento',name:item.name,suggested_cents:Math.round(Number(row.net)*100)};
          if(change||tools){const fix=action('Atualizar',()=>change?change(payoutRow,'edit',refresh):tools.correct(payoutRow));fix.className='investment-review-link';state.append(' ',fix);}
          if(change){const drop=action('Excluir',()=>change(payoutRow,'delete',refresh));drop.className='investment-review-link';drop.title='Excluir o provento registrado';state.append(' ',drop);}}
        tr.append(state);table.append(tr);checks.push([check,row,state]);
      }
      const sync=()=>{const live=checks.filter(([c])=>!c.disabled);all.checked=live.length>0&&live.every(([c])=>c.checked);
        const chosen=live.filter(([c])=>c.checked);go.disabled=!chosen.length;
        go.textContent=chosen.length?'Registrar / atualizar '+chosen.length+' selecionado(s)':'Registrar / atualizar selecionados';};
      all.onchange=()=>{for(const [c] of checks)if(!c.disabled)c.checked=all.checked;sync();};
      const wrap=element('div');wrap.className='table-wrap';wrap.append(table);
      const status=element('p');status.setAttribute('role','status');status.style.whiteSpace='pre-line';
      const go=action('Registrar / atualizar selecionados',async()=>{
        if(!tools){status.textContent='Atualize a página para usar esta ação.';return;}
        const chosen=checks.filter(([c])=>c.checked&&!c.disabled);
        const updates=chosen.filter(([,r])=>r.divergent);
        if(updates.length&&!confirm('Atualizar '+updates.length+' provento(s) para o valor calculado pela posição atual? O lançamento do Extrato acompanha a mudança.'))return;
        go.disabled=true;let done=0;const failed=[];
        for(const [check,row,state] of chosen){
          status.textContent=(done+failed.length+1)+' de '+chosen.length+'…';
          try{
            if(row.divergent){
              const values={day:row.com_day,settlement:row.payment_day,amount:String(row.net),quantity:'',receipt:'B3 '+row.ticker+' '+row.com_day,payout_type:row.payout_type};
              const opened=await tools.api('investment-operation-change-preview',{entry_id:row.entry_id,action:'open'});
              values.receipt=opened.receipt??values.receipt;values.day=opened.day||values.day;values.quantity=opened.quantity||'';
              const plan=await tools.api('investment-operation-change-preview',{entry_id:row.entry_id,action:'edit',values});
              if(plan.needs_reconciliation)throw new Error('o lançamento está conciliado; use Atualizar nesta linha');
              await tools.api('investment-operation-change',{entry_id:row.entry_id,action:'edit',values,revision:plan.revision,reason:'Recalculado pela posição na data-com (B3)',confirm_reconciled:false,request_key:crypto.randomUUID()});
              state.textContent='Atualizado';
            }else{
              const values={payout_type:row.payout_type,asset:String(row.asset),cash_account:String(row.account),day:row.com_day,
                settlement_day:row.payment_day,proceeds:String(row.net),receipt:'B3 '+row.ticker+' '+row.com_day};
              const preview=await tools.api('investment-payout-preview',values);
              if(preview.matches.length>1)throw new Error('mais de um crédito compatível no Extrato; registre pelo Registrar provento');
              const one=preview.matches[0];
              await tools.api('investment-payout',{...values,cash_choice:one?'link':'create',settlement_revision:preview.revision,
                ...(one?{cash_candidate:one.id}:{}),request_key:crypto.randomUUID()});
              state.textContent=one?'Registrado · crédito vinculado':'Registrado';
            }
            done++;check.checked=false;check.disabled=true;
          }catch(error){failed.push(noteDay(row.payment_day)+': '+error.message);}
        }
        status.textContent=done+' concluído(s).'+(failed.length?'\nNão feitos:\n'+failed.join('\n'):'');sync();
      });
      go.className='primary';
      for(const [c] of checks)c.onchange=sync;
      const bar=element('div');bar.className='investment-asset-events-actions';bar.append(status,go);
      panel.append(wrap,bar);sync();
    }else panel.append(element('p',(data.skipped||[]).length?'A B3 não respondeu para este ativo: '+data.skipped.map(s=>s.reason).join('; ')+'.':'Nenhum provento publicado com posição sua na data-com.'));
    const stock=data.stock||[];
    const others=element('section');others.className='investment-detail-panel';
    others.append(element('h3','Bonificações, desdobramentos e grupamentos'));
    if(stock.length){const list=element('ul');for(const s of stock)list.append(element('li',[s.label,'data-com '+noteDay(s.com_day),'fator '+s.factor].join(' · ')));others.append(list,element('small','A quantidade ainda não é ajustada automaticamente; registre o evento pelo Cadastros → Eventos, se precisar.'));}
    else others.append(element('p','Nenhum evento em ações publicado desde 01/01/2026.'));
    content.append(panel,others,element('small','Fonte: B3, dados públicos das companhias e fundos listados. A quantidade é a sua posição ao fim da data-com.'));
  }
  async function show(section){
    tab=section;
    summary.setAttribute('aria-pressed',String(tab==='summary'));
    history.setAttribute('aria-pressed',String(tab==='history'));
    returns.setAttribute('aria-pressed',String(tab==='returns'));
    corporate.setAttribute('aria-pressed',String(tab==='events'));
    const request=++generation;
    const item=catalogue[selected];
    content.replaceChildren();
    if(tab==='summary'){renderSummary(item);return;}
    if(tab==='events'){renderEvents(item,request);return;}
    if(tab==='returns'){renderReturn(item,request);return;}
    const loading=element('p','Consultando operações…');
    loading.setAttribute('role','status');
    content.append(loading);
    const params=new URLSearchParams({asset:item.id});
    if(account)params.set('account',account);
    try {
      const data=await api(base+'investment-review/historico/'+cutoff+'?'+params);
      if(!active()||!page.isConnected||request!==generation)return;
      content.replaceChildren();
      if(!data.operations.length){content.append(element('p','Nenhuma operação deste ativo até a data selecionada.'));return;}
      // 07/12/2026: extrato de quantidade, no formato do extrato de conta (mais recentes primeiro).
      const units=new Intl.NumberFormat('pt-BR',{maximumFractionDigits:8});
      const principal=['CDB','RDB','LCI','LCA','LC','LF','LIG','CRI','CRA','Debênture'].includes(item.kind);
      const show=value=>principal?money.format(value):units.format(value);
      const wrap=element('div');wrap.className='table-wrap investment-quantity-ledger';
      const table=element('table'),head=table.createTHead().insertRow();
      for(const label of ['Data','Operação','Conta','Entrada','Saída',principal?'Saldo (principal)':'Saldo (quantidade)','Valor','Liquidação','']){
        const th=element('th',label);if(['Entrada','Saída','Valor'].includes(label)||label.startsWith('Saldo'))th.className='amount';head.append(th);
      }
      const body=table.createTBody();
      let shown=null,shownDay=null,shownDelta=0;
      for(const row of data.operations){
        let balance=row.balance_day;
        if(shownDay===row.day&&shown!=null)balance=shown-shownDelta;
        shown=balance;shownDay=row.day;shownDelta=row.delta||0;
        const line=body.insertRow();
        if(row.reversed)line.className='investment-row-reversed';
        line.insertCell().textContent=noteDay(row.day);
        const label=line.insertCell();label.textContent=row.label;
        if(row.note){
          label.append(' · ');
          const link=action('Nota '+row.number,()=>openNote(row.note));
          link.className='investment-review-link';link.title='Abrir a nota '+row.number;label.append(link);
        }
        // 1.0089 r2: conta/corretora de cada operação, para achar a linha certa antes de editar ou excluir.
        const holder=line.insertCell();holder.className='investment-history-account';
        holder.textContent=row.account==null?'—':((options.allAccounts||options.accounts||[]).find(a=>String(a.id)===String(row.account))?.name||'Conta '+row.account);
        const inflow=line.insertCell(),outflow=line.insertCell(),saldo=line.insertCell(),value=line.insertCell();
        inflow.className=outflow.className=saldo.className=value.className='amount';
        if(row.snapshot)inflow.textContent='Posição '+show(Number(row.quantity));
        else if(row.delta>0)inflow.textContent=show(row.delta);
        else if(row.delta<0){outflow.textContent=show(-row.delta);outflow.classList.add('negative');}
        else if(row.quantity!=null&&row.quantity!=='')inflow.textContent=show(Math.abs(Number(row.quantity)))+(row.reversed?' (estornada)':'');
        saldo.textContent=balance==null?'—':show(balance);
        if(balance<0)saldo.classList.add('negative');
        if(row.cents==null)value.textContent='—';
        else{value.textContent=money.format(row.cents/100);if(row.cents<0)value.classList.add('negative');}
        // 1.0089 r2: composição do resgate/venda (bruto, IRRF, IOF, despesas) abaixo do líquido.
        if(row.costs){const parts=['Bruto '+money.format(row.costs.gross/100)];for(const [k,l] of [['irrf','IRRF'],['iof','IOF'],['other','Despesas']])if(row.costs[k])parts.push(l+' '+money.format(row.costs[k]/100));
          const small=element('small',parts.join(' · '));small.className='investment-history-costs';value.append(document.createElement('br'),small);}
        line.insertCell().textContent=row.settlement?noteDay(row.settlement):'—';
        const actions=line.insertCell();actions.className='table-actions';
        if(row.attachment_id){
          const link=element('a','Comprovante');
          link.href=base+'attachments/'+row.attachment_id;link.target='_blank';link.rel='noopener noreferrer';
          actions.append(link);
        }
        if(row.entry_id&&!row.reversed){
          const edit=action('Editar',()=>openCorrection(row,'edit',()=>refresh(item.id,tab)));
          const undo=action('Excluir',()=>openCorrection(row,'delete',()=>refresh(item.id,tab)));
          edit.className=undo.className='investment-review-link';
          actions.append(edit,undo);
        }
      }
      // 1.0089 r21 (P_LOTE19_49): linha do tempo filtrável por tipo (operações, proventos, posições e eventos).
      const kindOf=row=>row.payout_type?'payout':(row.snapshot||/evento|desdobr|grupament|bonific|incorpor|convers|transfer|subscri|cis[aã]o/i.test(row.label||''))?'event':'operation';
      [...body.rows].forEach((line,index)=>{line.dataset.kind=kindOf(data.operations[index]);});
      const kinds=new Set(data.operations.map(kindOf));
      const tools=element('div');tools.className='investment-asset-timeline-tools';
      if(kinds.size>1){
        const label=element('label','Mostrar ');const pick=element('select');
        for(const [v,text] of [['','Tudo'],['operation','Compras, vendas e resgates'],['payout','Proventos'],['event','Posições e eventos']])if(!v||kinds.has(v))pick.add(new Option(text,v));
        pick.onchange=()=>{for(const line of body.rows)line.hidden=!!pick.value&&line.dataset.kind!==pick.value;};
        label.append(pick);tools.append(label);
      }
      // 1.0089 r21 (P_LOTE19_23): gráfico simples da quantidade ao longo do tempo.
      if(!principal){
        const byDay=new Map();for(const row of [...data.operations].reverse())if(row.balance_day!=null&&row.balance_day!=='')byDay.set(row.day,Number(row.balance_day));
        const points=[...byDay.entries()].sort((x,y)=>x[0]<y[0]?-1:1);
        if(points.length>=2){
          const W=520,H=90,P=6,max=Math.max(...points.map(p=>p[1]),1),min=Math.min(0,...points.map(p=>p[1]));
          const t0=Date.parse(points[0][0]),t1=Math.max(Date.parse(points[points.length-1][0]),t0+1);
          const x=d=>P+(Date.parse(d)-t0)/(t1-t0)*(W-2*P),y=v=>H-P-(v-min)/(max-min||1)*(H-2*P);
          let path='M'+x(points[0][0]).toFixed(1)+' '+y(points[0][1]).toFixed(1);
          for(let i=1;i<points.length;i++)path+=' H'+x(points[i][0]).toFixed(1)+' V'+y(points[i][1]).toFixed(1);
          const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
          svg.setAttribute('viewBox','0 0 '+W+' '+H);svg.setAttribute('class','investment-quantity-chart');svg.setAttribute('role','img');
          svg.setAttribute('aria-label','Quantidade de '+noteDay(points[0][0])+' ('+units.format(points[0][1])+') a '+noteDay(points[points.length-1][0])+' ('+units.format(points[points.length-1][1])+')');
          const line=document.createElementNS(ns,'path');line.setAttribute('d',path);svg.append(line);
          for(const [d,v] of points){const dot=document.createElementNS(ns,'circle');dot.setAttribute('cx',x(d).toFixed(1));dot.setAttribute('cy',y(v).toFixed(1));dot.setAttribute('r','2.5');
            const tip=document.createElementNS(ns,'title');tip.textContent=noteDay(d)+' · '+units.format(v);dot.append(tip);svg.append(dot);}
          const figure=element('figure');figure.className='investment-quantity-figure';
          figure.append(svg,element('figcaption','Quantidade ao longo do tempo: '+units.format(points[0][1])+' em '+noteDay(points[0][0])+' → '+units.format(points[points.length-1][1])+' em '+noteDay(points[points.length-1][0])+'.'));
          content.append(figure);
        }
      }
      // 1.0089 r21 (P_LOTE19_21): lista dos comprovantes do ativo.
      const receipts=data.operations.filter(row=>row.attachment_id);
      if(receipts.length){
        const box=element('details');box.className='investment-asset-receipts';
        box.append(element('summary','Comprovantes deste ativo ('+receipts.length+')'));
        const list=element('ul');
        for(const row of receipts){const li=element('li',noteDay(row.day)+' · '+row.label+(row.cents!=null?' · '+money.format(row.cents/100):'')+' · ');
          const link=element('a','Abrir');link.href=base+'attachments/'+row.attachment_id;link.target='_blank';link.rel='noopener noreferrer';li.append(link);list.append(li);}
        box.append(list);tools.append(box);
      }
      if(tools.childNodes.length)content.append(tools);
      wrap.append(table);
      content.append(wrap,element('small','Saldo após cada operação, considerando posições informadas, aplicações, notas, resgates e eventos corporativos.'));
    } catch(error){
      if(active()&&page.isConnected&&request===generation)loading.textContent=error.message;
    }
  }
  function openInitialPositionEditor(item){
    const rows=editablePositions(item);
    if(!rows.length)return;
    const modal=element('dialog'), form=element('form');
    modal.className='investment-operation-correction investment-terms-dialog';
    modal.setAttribute('aria-label','Editar posição inicial');
    const close=element('button','×');close.type='button';close.className='investment-terms-close';
    close.setAttribute('aria-label','Fechar');close.onclick=()=>modal.close();
    const intro=element('p','O cadastro do título é compartilhado entre suas posições. A edição da posição inicial não movimenta o caixa.');
    const fields=element('div'), terms=element('div'), position=element('div');
    terms.className=position.className='fund-registration-fields';
    fields.append(element('h3','Cadastro do título'),terms,element('h3','Posição inicial'),position);
    const review=element('dl'), status=element('p'), unit=element('p'), buttons=element('div');
    review.className='investment-asset-fields investment-terms-review';review.hidden=true;
    status.setAttribute('role','status');unit.setAttribute('aria-live','polite');
    buttons.className='investment-position-actions';
    const back=element('button','Voltar'), submit=element('button','Conferir alteração');
    back.type='button';submit.type='submit';submit.className='primary';
    buttons.append(back,submit);
    const accounts=options.accounts||[];
    const accountName=id=>accounts.find(a=>String(a.id)===String(id))?.name||'Conta '+id;
    const inputs={};
    function input(parent,key,label,{type='text',choices=null,required=true,numeric=false}={}){
      const wrapper=element('label',label),node=element(choices?'select':'input');
      if(choices)for(const [value,name] of choices)node.add(new Option(name,value));
      else node.type=type;
      node.required=required;
      if(numeric){node.inputMode='decimal';if(!['value','applied'].includes(key))node.setAttribute('data-investment-decimal','');}
      wrapper.append(node);parent.append(wrapper);inputs[key]=node;
      return node;
    }
    const picker=rows.length>1?input(form,'position','Posição a editar',{choices:rows.map((row,i)=>[
      String(i),accountName(row.account)+' · '+noteDay(row.day)])}):null;
    input(terms,'product','Tipo',{choices:['CDB','RDB','LCA','LCI','LC','LIG','CRA','CRI','LF','Debênture'].map(kind=>[kind,kind])});
    input(terms,'issuer','Emissor').maxLength=80;
    input(terms,'cnpj','CNPJ do emissor',{required:false}).maxLength=18;
    input(terms,'code','Código ou ISIN',{required:false}).maxLength=40;
    input(terms,'expiry','Vencimento',{type:'date'});
    input(terms,'rate_type','Indexador',{choices:[
      ['cdi','Percentual do CDI'],['fixed','Prefixado ao ano'],['ipca','IPCA + taxa ao ano'],
      ['cdi-plus','CDI + taxa ao ano'],['selic','Percentual da Selic'],['igpm','IGP-M + taxa ao ano'],['tr','TR + taxa ao ano']]});
    input(terms,'rate','Taxa (%)',{numeric:true});
    input(position,'account','Conta',{choices:accounts.map(a=>[String(a.id),a.name])});
    input(position,'day','Data da posição',{type:'date'});
    input(position,'quantity','Quantidade',{numeric:true});
    input(position,'value','Valor total na data (R$)',{numeric:true});
    input(position,'applied','Valor total aplicado (R$)',{numeric:true,required:false});
    let original=null, baseline=null, command=null, saving=false;
    const normalize=text=>{
      const value=text.trim();
      return (/^\d{1,3}(?:\.\d{3})+(?:,\d+)?$/.test(value)?value.replaceAll('.',''):value).replace(',','.');
    };
    const read=()=>Object.fromEntries(Object.entries(inputs).filter(([key])=>key!=='position')
      .map(([key,node])=>[key,(key==='quantity'||key==='rate')?node.value.trim().replace(',','.'):
        ['applied','value'].includes(key)?normalize(node.value):node.value.trim()]));
    function showUnit(){
      const data=read(), quantity=Number(data.quantity);
      unit.textContent=quantity>0&&data.value&&Number.isFinite(Number(data.value))?'Valor por unidade: '+
        money.format(Number(data.value)/quantity)+(data.applied&&Number.isFinite(Number(data.applied))?
          ' · Custo por unidade: '+money.format(Number(data.applied)/quantity):''):'';
    }
    function load(row){
      original=row;command=null;
      const saved=row.initial_value;
      const total=value=>(Number(value)*Number(saved.quantity)).toFixed(2).replace('.',',');
      const values={...item.terms,product:item.kind,account:row.account,day:row.day,
        quantity:String(saved.quantity).replace('.',','),value:total(saved.value),
        applied:saved.applied===''?'':total(saved.applied),rate:String(item.terms.rate).replace('.',',')};
      for(const [key,node] of Object.entries(inputs))if(key!=='position')node.value=values[key]??'';
      baseline=read();showUnit();status.textContent='';
    }
    if(picker)picker.onchange=()=>load(rows[Number(picker.value)]);
    form.addEventListener('input',showUnit);
    function reviewMode(on){
      fields.hidden=unit.hidden=on;review.hidden=!on;
      if(picker)picker.closest('label').hidden=on;
      submit.textContent=on?'Salvar alteração':'Conferir alteração';
    }
    back.onclick=()=>{if(command){command=null;reviewMode(false);status.textContent='';}else modal.close();};
    form.onsubmit=async event=>{
      event.preventDefault();
      if(saving)return;
      const values=read();
      const changed=Object.keys(values).filter(key=>values[key]!==baseline[key]);
      if(!changed.length){status.textContent='Nenhum campo foi alterado.';return;}
      const confirm=command?'1':'0';
      const payload=command||{...values,asset:String(item.id),original_account:String(original.account),
        original_day:original.day,expected:original.initial_value};
      saving=true;submit.disabled=back.disabled=close.disabled=true;status.textContent='Conferindo…';
      try{
        await api(base+'title-position-edit',{...payload,confirm,request_key:crypto.randomUUID()});
        if(!modal.open)return;
        if(confirm==='1'){
          status.textContent='Alteração salva.';
          modal.close();
          await options.reloadPosition(item.id,tab);
        }else{
          command=payload;
          const display=(key,value)=>value===''?'Em branco':key==='account'?accountName(value):
            ['day','expiry'].includes(key)?noteDay(value):['applied','value'].includes(key)?money.format(Number(value)):value;
          review.replaceChildren();
          for(const key of changed){
            const label=inputs[key].closest('label').firstChild.textContent;
            review.append(element('span',label),element('strong',display(key,baseline[key])+' → '+display(key,values[key])));
          }
          reviewMode(true);status.textContent='';
        }
      }catch(error){if(modal.open)status.textContent=error.message;}
      finally{saving=false;submit.disabled=back.disabled=close.disabled=false;}
    };
    modal.addEventListener('cancel',event=>{if(saving)event.preventDefault();});
    modal.addEventListener('close',()=>modal.remove(),{once:true});
    form.append(fields,unit,review,status,buttons);
    modal.append(close,element('h2','Editar posição inicial'),intro,form);
    document.body.append(modal);
    load(rows[0]);modal.showModal();
  }

  function openTermsEditor(item){
    if(!item)return;
    const treasury='title' in item.terms;
    const modal=element('dialog');
    modal.className='investment-operation-correction investment-terms-dialog investment-asset-editor';
    modal.setAttribute('aria-label','Editar ativo');
    const form=element('form'),fields=element('div'),review=element('dl'),message=element('p'),buttons=element('div');
    fields.className='fund-registration-fields';review.className='investment-asset-fields investment-terms-review';
    buttons.className='investment-position-actions';message.setAttribute('role','status');review.hidden=true;
    const close=element('button','×');close.type='button';close.className='investment-terms-close';
    close.setAttribute('aria-label','Fechar');close.onclick=()=>modal.close();
    const cancel=element('button','Voltar'),submit=element('button','Conferir alteração');
    cancel.type='button';cancel.onclick=()=>modal.close();submit.type='submit';submit.className='primary';
    buttons.append(cancel,submit);
    form.append(fields,review,message,buttons);
    const intro=element('p',item.name+(item.fixed?' · a correção das condições não movimenta o caixa e fica no histórico do ativo.':' · dados do ativo e posição inicial; as operações ficam no Histórico de operações.'));
    modal.append(close,element('h2','Editar ativo'),intro,form);
    document.body.append(modal);
    modal.addEventListener('close',()=>modal.remove(),{once:true});
    modal.showModal();
    // r49: Editar ativo único — cadastro, condições do título, aplicação e posições informadas na mesma janela.
    const record=options.assetRecord?.(item.id)||{};
    const cad=element('div');cad.className='fund-registration-fields investment-edit-cadastro';
    cad.append(element('h3','Cadastro'));
    const cadInputs={};
    const cadInput=(name,label,value,choices)=>{
      const box=element('label',label),node=element(choices?'select':'input');node.name='cad_'+name;
      if(choices)for(const c of choices)node.add(new Option(c,c));else node.type='text';
      node.value=value==null?'':String(value);box.append(node);cad.append(box);cadInputs[name]=node;return node;};
    if(!item.fixed)cadInput('name','Nome',record.name??item.name).maxLength=120;
    const classes=[...ASSET_CLASSES];const currentKind=record.kind||item.kind;
    if(currentKind&&!classes.includes(currentKind))classes.unshift(currentKind);
    cadInput('asset_class','Classe',currentKind,classes);
    cadInput('ticker','Ticker ou código',record.ticker).maxLength=20;
    cadInput('isin','ISIN',record.isin).maxLength=12;
    cadInput('cnpj','CNPJ',record.cnpj).maxLength=18;
    const cadRead=()=>JSON.stringify(Object.fromEntries(Object.entries(cadInputs).map(([k,n])=>[k,n.value.trim()])));
    let cadBase=cadRead(),extraSaved=false;
    const pos=element('div');pos.className='investment-edit-positions';
    pos.append(element('h3','Posição inicial'));
    const accounts=options.accounts||[];
    const accName=id=>accounts.find(a=>String(a.id)===String(id))?.name||'Conta '+id;
    const posRows=(options.initialPositions||[]).filter(r=>r.asset===item.id&&(!account||String(r.account)===account));
    const num=v=>v==null||v===''?'':String(v).replace('.',',');
    const dec=v=>{const c=String(v||'').trim();return (/^\d{1,3}(?:\.\d{3})+(?:,\d+)?$/.test(c)?c.replaceAll('.',''):c).replace(',','.');};
    // r67: só a posição inicial (a informada mais antiga); lançamentos ficam no Histórico de operações (pedido do Wilson).
    // r70: uma linha de posição inicial por conta (a mais antiga de cada corretora); a conta pode ser trocada.
    const sortedRows=[...posRows].sort((x,y)=>String(x.day).localeCompare(String(y.day)));
    const firstRow=sortedRows[0];
    const firstRows=[...new Map(sortedRows.map(r=>[String(r.account),r]).reverse()).values()].reverse()
      .sort((x,y)=>String(x.day).localeCompare(String(y.day)));
    if(!firstRow)pos.append(element('p','Sem posição inicial informada.'));
    const posEdits=[];
    for(const r of firstRows){
      const line=element('div');line.className='fund-registration-fields investment-edit-position-row';
      line.append(element('strong',accName(r.account)));
      if(r.initial_value){
        const open=action('Editar valor da posição inicial',()=>{modal.close();openInitialPositionEditor(item);});
        open.className='investment-review-link';
        const show=(label,value)=>{const box=element('label',label),node=element('input');node.value=value;node.readOnly=true;node.className='investment-locked-field';box.append(node);line.append(box);};
        show('Data da posição',noteDay(r.day));show('Quantidade',num(r.quantity));line.append(open);pos.append(line);continue;
      }
      line.firstChild.remove();
      const accLabel=element('label','Conta'),acc=element('select');
      for(const a of accounts)acc.add(new Option(a.name,String(a.id)));
      if(![...acc.options].some(o=>o.value===String(r.account)))acc.add(new Option(accName(r.account),String(r.account)));
      acc.value=String(r.account);accLabel.append(acc);line.append(accLabel);
      const mk=(label,type,value)=>{const box=element('label',label),node=element('input');node.type=type;node.value=value;box.append(node);line.append(box);return node;};
      const day=mk('Data da posição','date',r.day),qty=mk('Quantidade','text',num(r.quantity)),avg=mk('Preço médio (R$)','text',num(r.average_price));
      for(const node of [qty,avg]){node.inputMode='decimal';node.setAttribute('data-investment-decimal','');}
      const rmLabel=element('label'),rm=element('input');rm.type='checkbox';rmLabel.className='investment-position-remove';rmLabel.title='Remover esta posição ao salvar';rmLabel.append(rm,document.createTextNode(' Remover'));line.append(rmLabel);
      pos.append(line);
      const edit={r,day,qty,avg,rm,acc};edit.base=()=>[acc.value,day.value,qty.value.trim(),avg.value.trim(),rm.checked].join('|');edit.start=edit.base();
      posEdits.push(edit);
    }
    const add=element('details');add.append(element('summary',firstRow?'Adicionar posição inicial em outra conta':'Informar posição inicial'));
    const addLine=element('div');addLine.className='fund-registration-fields';add.append(addLine);
    const addAccLabel=element('label','Conta'),addAcc=element('select');
    for(const a of accounts)addAcc.add(new Option(a.name,String(a.id)));
    if(account)addAcc.value=account;addAccLabel.append(addAcc);addLine.append(addAccLabel);
    const addMk=(label,type)=>{const box=element('label',label),node=element('input');node.type=type;box.append(node);addLine.append(box);return node;};
    const addDay=addMk('Data da posição','date'),addQty=addMk('Quantidade','text'),addAvg=addMk('Preço médio (R$, opcional)','text');
    for(const node of [addQty,addAvg]){node.inputMode='decimal';node.setAttribute('data-investment-decimal','');}
    pos.append(add);
    form.prepend(cad);review.before(pos);
    // O calendário só assume o valor depois que o campo está na página.
    for(const e of posEdits){e.day.value=e.r.day;e.day.dispatchEvent(new Event('change'));e.start=e.base();}
    const extraChanged=()=>cadRead()!==cadBase||posEdits.some(e=>e.base()!==e.start)||addQty.value.trim()!=='';
    async function saveExtra(){
      if(cadRead()!==cadBase){
        const v=Object.fromEntries(Object.entries(cadInputs).map(([k,n])=>[k,n.value.trim()]));
        await api(base+'asset-edit',{asset:String(item.id),name:v.name??record.name??item.name,revision:String(record.revision??''),
          asset_class:v.asset_class,ticker:v.ticker,isin:v.isin,cnpj:v.cnpj,request_key:crypto.randomUUID()});
        cadBase=cadRead();
        if(record.revision!=null)record.revision=Number(record.revision)+1;
      }
      for(const e of posEdits){
        if(e.base()===e.start)continue;
        const body={account:String(e.r.account),asset:String(item.id),original_day:e.r.day,day:e.day.value,quantity:dec(e.qty.value)||String(e.r.quantity),request_key:crypto.randomUUID()};
        if(e.rm.checked){
          if(!window.confirm('Remover a posição de '+noteDay(e.r.day)+' em '+accName(e.r.account)+'?'))continue;
          body.remove='sim';
        }else{
          if(e.avg.value.trim())body.average_price=dec(e.avg.value);
          if(e.acc.value!==String(e.r.account)){
            if(!window.confirm('Mover a posição de '+noteDay(e.r.day)+' de '+accName(e.r.account)+' para '+accName(e.acc.value)+'?'))continue;
            body.new_account=e.acc.value;
          }
        }
        await api(base+'position-edit',body);
        e.r={...e.r,day:e.day.value,account:body.new_account?Number(body.new_account):e.r.account};e.start=e.base();
      }
      if(addQty.value.trim()){
        if(!addDay.value)throw new Error('Informe a data da nova posição.');
        const body={account:addAcc.value,asset:String(item.id),day:addDay.value,quantity:dec(addQty.value),request_key:crypto.randomUUID()};
        if(addAvg.value.trim())body.average_price=dec(addAvg.value);
        await api(base+'position-add',body);
        addQty.value='';addAvg.value='';
      }
      extraSaved=true;
    }
    const inputs={};
    function input(name,label,type,value,options){
      const box=element('label',label);
      const node=element(options?'select':'input');
      node.name=name;
      if(options)for(const [code,text] of options)node.add(new Option(text,code));
      else node.type=type;
      node.value=value==null?'':String(value);
      box.append(node);fields.append(box);inputs[name]=node;
      node.addEventListener('input',()=>{pending=null;review.hidden=true;submit.textContent='Conferir alteração';});
      node.addEventListener('change',()=>{pending=null;review.hidden=true;submit.textContent='Conferir alteração';});
      return node;
    }
    if(item.fixed)fields.append(element('h3','Condições do título'));
    if(!item.fixed){}
    else if(treasury){
      input('title','Título','text',item.terms.title).maxLength=80;
      input('expiry','Vencimento','date',item.terms.expiry);
    }else{
      input('rate_type','Indexador','',item.terms.rate_type,[['cdi','Percentual do CDI'],['fixed','Prefixado ao ano'],
        ['ipca','IPCA + taxa ao ano'],['cdi-plus','CDI + taxa ao ano'],['selic','Percentual da Selic'],
        ['igpm','IGP-M + taxa ao ano'],['tr','TR + taxa ao ano']]);
      const rateInput=input('rate','Taxa contratada (%)','text',item.terms.rate==null?'':String(item.terms.rate).replace('.',','));
      rateInput.inputMode='decimal';rateInput.setAttribute('data-investment-decimal','');rateInput.required=true;
      const expiryInput=input('expiry','Vencimento','date',item.terms.expiry);expiryInput.required=true;
      rateInput.required=false;
      indexerControls(inputs.rate_type,rateInput,expiryInput.closest('label')).fill(item.terms.rate_type,item.terms.rate);
      input('issuer','Emissor','text',item.terms.issuer).maxLength=80;
      input('cnpj','CNPJ do emissor (opcional)','text',item.terms.cnpj).maxLength=18;
      input('code','Código ou ISIN (opcional)','text',item.terms.code).maxLength=40;
    }
    let pending=null,busy=false;
    // 07/12/2026: a mesma janela edita também a aplicação (datas e valor), pelo serviço do Editar operação.
    const appFields=element('div'),appNote=element('p'),appInputs={};
    appFields.className='fund-registration-fields investment-terms-application';appFields.hidden=true;appNote.hidden=true;
    fields.after(appNote,appFields);
    const reconcile=element('input');reconcile.type='checkbox';
    let application=null,appBalance='',appKey='',appText='';
    const decimal=value=>{const compact=value.trim();
      return (/^\d{1,3}(?:\.\d{3})+(?:,\d+)?$/.test(compact)?compact.replaceAll('.',''):compact).replace(',','.');};
    const reset=()=>{pending=null;review.hidden=true;appBalance='';reconcile.checked=false;submit.textContent='Conferir alteração';};
    function appInput(name,label,type,value){
      const box=element('label',label),node=element('input');
      node.name=name;node.type=type;node.value=value;node.required=true;
      box.append(node);appFields.append(box);appInputs[name]=node;
      node.addEventListener('input',reset);node.addEventListener('change',reset);
      return node;
    }
    if(item.fixed&&options.editApplicationInAsset)(async()=>{
      try{
        const params=new URLSearchParams({asset:item.id});
        if(account)params.set('account',account);
        const data=await api(base+'investment-review/historico/'+cutoff+'?'+params);
        const candidates=data.operations.filter(row=>row.entry_id&&!row.reversed&&row.cents<0);
        const opened=[];
        for(const row of candidates){
          const original=await api(base+'investment-operation-change-preview',{entry_id:row.entry_id,action:'open'});
          if(original.operation==='application')opened.push({row,original});
        }
        if(!modal.open)return;
        if(opened.length===1){
          application=opened[0];
          const original=application.original;
          appFields.prepend(element('h3','Aplicação'));
          appInput('app_day','Data do investimento','date',original.day);
          appInput('app_settlement','Liquidação','date',original.settlement);
          const amount=appInput('app_amount','Valor aplicado (R$)','text',(original.cents/100).toFixed(2).replace('.',','));
          amount.inputMode='decimal';
          appFields.hidden=false;
          intro.textContent=item.name+' · as condições não movimentam o caixa; a aplicação atualiza o lançamento vinculado no Extrato, com revisão de saldo.';
        }else if(opened.length>1){
          appNote.textContent='Este título tem '+opened.length+' aplicações. Edite cada uma pelo Histórico de operações (Editar).';
          appNote.hidden=false;
        }
      }catch(error){if(modal.open){appNote.textContent='Aplicação: '+error.message;appNote.hidden=false;}}
    })();
    const initialTerms=()=>JSON.stringify(Object.fromEntries(Object.entries(inputs).map(([name,node])=>[name,node.value.trim()])));
    let termsBaseline='';
    const appValues=()=>application&&{day:appInputs.app_day.value,settlement:appInputs.app_settlement.value,
      amount:decimal(appInputs.app_amount.value),quantity:application.original.quantity,receipt:''};
    const appChanged=()=>{
      if(!application)return false;
      const o=application.original,v=appValues();
      return v.day!==o.day||v.settlement!==o.settlement||Math.round(Number(v.amount)*100)!==o.cents;
    };
    const payload=confirm=>{
      const data={asset:String(item.id),expiry:'',issuer:'',cnpj:'',rate_type:'',rate:'',code:'',title:'',confirm};
      for(const [name,node] of Object.entries(inputs))data[name]=node.value.trim();
      data.rate=data.rate.replace(/\.(?=\d{3}(\D|$))/g,'').replace(',','.');
      return data;
    };
    const describe=terms=>[rate(terms),terms.expiry?'Vence em '+noteDay(terms.expiry):'',terms.issuer||terms.title||''].filter(Boolean).join(' · ');
    const valueText=cents=>cents==null?'Sem estimativa':money.format(cents/100);
    form.onsubmit=async event=>{
      event.preventDefault();
      if(busy)return;
      const termsChanged=initialTerms()!==termsBaseline,applicationChanged=appChanged();
      if(extraChanged()){
        busy=true;submit.disabled=true;message.textContent='Gravando cadastro e posições…';
        try{await saveExtra();}catch(error){message.textContent=error.message;return;}finally{busy=false;submit.disabled=false;}
        if(!modal.open)return;
        if(!termsChanged&&!applicationChanged){modal.close();await options.reloadPosition(item.id,tab);return;}
        message.textContent='Cadastro e posições salvos. Confira as condições.';
      }
      if(!termsChanged&&!applicationChanged){message.textContent=extraSaved?'Cadastro e posições salvos.':'Nenhuma alteração informada.';return;}
      busy=true;submit.disabled=true;message.textContent=pending?'Gravando…':'Conferindo…';
      const confirm=pending?'1':'0';
      try{
        const selection=applicationChanged?{entry_id:application.row.entry_id,action:'edit',values:appValues()}:null;
        if(confirm==='1'&&!termsChanged){
          await saveApplication(selection);
          if(!modal.open)return;
          modal.close();if(extraSaved)options.reloadPosition(item.id,tab);else refresh(item.id,tab);return;
        }
        const result=termsChanged?await api(base+'title-terms-edit',{...payload(confirm),request_key:crypto.randomUUID()}):null;
        if(!modal.open)return;
        if(confirm==='1'){
          message.textContent='Condições atualizadas.';
          const keep=['issuer','code','expiry','rate','rate_type','cnpj','title'];
          options.updateAsset?.(item.id,{name:result.after.name,
            fixed_terms:Object.fromEntries(keep.filter(key=>key in result.after.terms).map(key=>[key,result.after.terms[key]])),
            terms_history:[{day:new Date().toLocaleDateString('sv-SE'),before:result.before.name,after:result.after.name},...(item.termsHistory||[])]});
          if(selection){
            // As condições já foram gravadas; uma nova tentativa grava só a aplicação.
            termsBaseline=initialTerms();
            await saveApplication(selection);
            if(!modal.open)return;
          }
          modal.close();
          if(extraSaved)options.reloadPosition(item.id,tab);else refresh(item.id,tab);
          return;
        }
        review.replaceChildren();
        if(result){
          field(review,'Antes',describe(result.before.terms));
          field(review,'Depois',describe(result.after.terms));
          field(review,'Valor estimado antes',valueText(result.before.cents));
          field(review,'Valor estimado depois',valueText(result.after.cents));
          if(result.before.cents!=null&&result.after.cents!=null)
            field(review,'Diferença',money.format((result.after.cents-result.before.cents)/100));
        }
        if(selection){
          const plan=await api(base+'investment-operation-change-preview',selection);
          if(!modal.open)return;
          application.plan=plan;
          const cash=plan.cash;
          field(review,'Aplicação antes',noteDay(application.original.day)+' · liquidação '+noteDay(application.original.settlement)+' · '+money.format(application.original.cents/100));
          field(review,'Aplicação depois',noteDay(plan.target.day)+' · liquidação '+noteDay(plan.target.settlement)+' · '+money.format(plan.target.cents/100));
          if(cash.effect==='update'){
            field(review,'Extrato',(cash.day?noteDay(cash.day):'Sem data')+' · '+money.format(-cash.cents/100)+' → '+
              noteDay(plan.target.settlement)+' · '+money.format(-plan.target.cents/100));
            if(plan.target.settlement>plan.today)field(review,'Situação','O lançamento ficará previsto no Extrato.');
            if(cash.realize)field(review,'Situação','A previsão será realizada em '+noteDay(plan.target.settlement)+', a data de liquidação informada.');
          }
          for(const text of plan.warnings||[]){const warn=element('p','⚠ '+text);warn.className='investment-date-warning';review.append(warn);}
          if(plan.needs_reconciliation){
            const choice=element('label');choice.append(reconcile,document.createTextNode(' Desfazer a conciliação deste lançamento'));
            review.append(choice);
          }
        }
        for(const value of review.querySelectorAll('dd'))if(value.textContent.trim().startsWith('-'))value.classList.add('negative');
        review.hidden=false;pending=true;
        submit.textContent='Confirmar alteração';
        message.textContent=selection?'Confira o efeito e confirme.':'Confira o efeito e confirme. O caixa não é alterado.';
      }catch(error){
        if(modal.open){
          message.textContent=error.message;
          if(error.balanceConfirmation){appBalance=error.balanceConfirmation;submit.textContent='Confirmar alteração';}
          else{pending=null;submit.textContent='Conferir alteração';}
        }
      }finally{busy=false;submit.disabled=false;}
    };
    async function saveApplication(selection){
      // As condições gravadas antes mudam o nome do ativo e a revisão da prévia: conferir de novo o mesmo efeito.
      const fresh=await api(base+'investment-operation-change-preview',selection);
      const same=(a,b)=>a.target.day===b.target.day&&a.target.settlement===b.target.settlement&&a.target.cents===b.target.cents&&
        a.cash.effect===b.cash.effect&&Boolean(a.cash.realize)===Boolean(b.cash.realize)&&Boolean(a.needs_reconciliation)===Boolean(b.needs_reconciliation);
      if(!same(fresh,application.plan))throw new Error('A aplicação mudou desde a conferência. Confira a alteração novamente.');
      application.plan=fresh;
      const command={...selection,revision:fresh.revision,reason:'',confirm_reconciled:reconcile.checked};
      const text=JSON.stringify(command);
      if(text!==appText){appText=text;appKey=crypto.randomUUID();}
      await api(base+'investment-operation-change',{...command,request_key:appKey,...(appBalance?{balance_confirmation:appBalance}:{})});
      appBalance='';
    }
    termsBaseline=initialTerms();
    (fields.querySelector('[name=fixed_indexer]')||inputs.title||cad.querySelector('input,select'))?.focus();
  }
  choose(selected);
  title.focus();
}



function drawAssetReturn(container,result,element,noteDay){
  const colors=['#24567e','#087c64','#9d398d','#a55d08','#52617c'];
  const percent=new Intl.NumberFormat('pt-BR',{maximumFractionDigits:2,minimumFractionDigits:2});
  const format=value=>value==null?'—':percent.format(value)+'%';
  const legend=element('ul');
  legend.className='asset-return-legend';
  const hidden=new Set();
  const canvas=element('canvas');
  canvas.setAttribute('role','img');
  canvas.setAttribute('aria-label','Gráfico de linhas da rentabilidade acumulada. Os valores também estão na tabela.');
  const table=element('table');
  const head=element('thead'), headRow=element('tr');
  headRow.append(element('th','Fechamento'));
  head.append(headRow);
  result.series.forEach((line,index)=>{
    const key=element('li'),swatch=element('span');
    swatch.style.backgroundColor=colors[index];
    swatch.setAttribute('aria-hidden','true');
    const value=line.values.at(-1);
    const suffix=value==null?' · '+line.status:' · '+format(value);
    // 1.0089 r29 (P_RENTAB_LEGENDA_01): clicar no nome da série esconde ou mostra a linha no gráfico.
    const toggle=element('button');toggle.type='button';toggle.className='asset-return-toggle';
    toggle.setAttribute('aria-pressed','true');toggle.title='Mostrar ou ocultar '+line.name+' no gráfico';
    toggle.append(swatch,element('span',line.name+suffix));
    toggle.addEventListener('click',()=>{
      if(hidden.has(index))hidden.delete(index);else hidden.add(index);
      const on=!hidden.has(index);toggle.setAttribute('aria-pressed',String(on));key.classList.toggle('asset-return-off',!on);
      paint();
    });
    key.append(toggle);
    legend.append(key);
    headRow.append(element('th',line.name));
  });
  const rows=element('tbody');
  result.dates.forEach((day,index)=>{
    const row=element('tr');
    const title=element('th',noteDay(day));
    title.scope='row';
    row.append(title);
    for(const line of result.series){
      const value=line.values[index],cell=element('td',format(value));
      if(value<0)cell.className='negative';
      row.append(cell);
    }
    rows.append(row);
  });
  table.append(head,rows);
  const methods=element('details');
  const scroll=element('div');
  scroll.className='asset-return-table';
  scroll.tabIndex=0;
  scroll.setAttribute('role','region');
  scroll.setAttribute('aria-label','Valores mensais da rentabilidade');
  scroll.append(table);
  methods.append(element('summary','Valores e metodologia'),element('p',
    'O retorno do ativo encadeia os meses e pondera aplicações, retiradas e pagamentos pela data. O gráfico usa fechamentos mensais. As referências do Banco Central são acumuladas por multiplicação. A Poupança usa aniversário no dia 1. Traços indicam dados insuficientes ou ainda sem publicação.'),scroll);
  // 1.0089 r29 (P_RENTAB_INDICADORES_01): indicadores do período a partir das mesmas séries do gráfico.
  // 1.0089 r40: field() existe só no escopo da página do ativo; aqui a versão local evita 'field is not defined'.
  const field=(list,label,value)=>{const group=element('div');group.append(element('dt',label),element('dd',value));list.append(group);};
  const indicators=element('dl');indicators.className='investment-asset-fields asset-return-indicators';
  {
    const asset=result.series[0],cdi=result.series.find(line=>/^CDI\b/.test(line.name));
    const last=line=>{const v=line?.values.filter(value=>value!=null);return v?.length?v.at(-1):null;};
    const own=last(asset),bench=last(cdi);
    const add=(label,text,title)=>{field(indicators,label,text);if(title){const group=indicators.lastElementChild,dd=group.querySelector('dd'),dt=group.querySelector('dt');group.title=title;
      // 1.0089 r40 (P_RENTAB_INDICADORES_01): ajuda (?) visível em cada indicador.
      if(dt){const hint=element('button','?');hint.type='button';hint.className='asset-indicator-help';hint.title=title;hint.setAttribute('aria-label','Ajuda: '+label+'. '+title);hint.addEventListener('click',()=>{const open=group.nextElementSibling?.classList.contains('asset-indicator-tip')?group.nextElementSibling:null;if(open){open.remove();return;}const tip=element('p',title);tip.className='asset-indicator-tip';group.after(tip);});dt.append(' ',hint);}}};
    if(own!=null)add('Rentabilidade no período',format(own),'Variação do ativo no período com proventos recebidos, ponderando aplicações e retiradas pela data');
    if(bench!=null)add('CDI no período',format(bench),'Rentabilidade acumulada do CDI nos mesmos meses do gráfico');
    if(own!=null&&bench!=null&&bench>0)add('% do CDI',percent.format(own/bench*100)+'%','Rentabilidade do ativo dividida pela do CDI no mesmo período');
    // Retornos mensais a partir do acumulado: (1+Rt)/(1+Rt-1)-1.
    const monthly=[];let previous=0;
    for(const value of asset?.values||[]){if(value==null)continue;monthly.push(((1+value/100)/(1+previous/100)-1)*100);previous=value;}
    if(monthly.length>=3){
      const mean=monthly.reduce((s,v)=>s+v,0)/monthly.length;
      const deviation=Math.sqrt(monthly.reduce((s,v)=>s+(v-mean)**2,0)/(monthly.length-1));
      const volatility=deviation*Math.sqrt(12);
      add('Volatilidade (anual)',percent.format(volatility)+'%','Desvio-padrão dos retornos mensais, anualizado');
      if(bench!=null&&volatility>0&&own!=null){
        const months=monthly.length,annual=x=>(Math.pow(1+x/100,12/months)-1)*100;
        add('Índice de Sharpe',(Math.round((annual(own)-annual(bench))/volatility*100)/100).toLocaleString('pt-BR'),'Excesso de retorno anual sobre o CDI dividido pela volatilidade anual');
      }
    }
    for(const value of indicators.querySelectorAll('dd'))if(value.textContent.trim().startsWith('-'))value.classList.add('negative');
  }
  // 1.0089 r41: rentabilidade por período (como no modelo enviado pelo titular), a partir das mesmas séries.
  const periods=element('table');periods.className='investment-financial-table asset-return-periods';
  {
    const n=result.dates.length-1;
    const ph=periods.createTHead().insertRow();ph.append(element('th','Rentabilidade'));
    for(const line of result.series){const th=element('th',line.name.replace(/ · .*/,''));th.className='amount';ph.append(th);}
    const pb=periods.createTBody();
    const options=[[n,noteDay(result.dates[0])+' a '+noteDay(result.dates[n])],[1,'Último mês'],[3,'3 meses'],[6,'6 meses'],[12,'12 meses']].filter(([k],i)=>k>=1&&k<=n&&(i===0||k<n));
    for(const [k,label] of options){
      const tr=pb.insertRow();tr.insertCell().textContent=label;
      for(const line of result.series){
        const end=line.values[n],start=k===n?0:line.values[n-k];
        const td=tr.insertCell();td.className='amount';
        const value=end==null||start==null?null:((1+end/100)/(1+start/100)-1)*100;
        td.textContent=value==null?'—':format(value);if(value<0)td.classList.add('negative');
      }
    }
    if(!options.length)periods.hidden=true;
  }
  const periodsWrap=element('div');periodsWrap.className='table-wrap';periodsWrap.append(periods);
  container.append(canvas,legend,periodsWrap,...(indicators.childElementCount?[indicators]:[]),methods);
  const allValues=result.series.flatMap(line=>line.values.filter(value=>value!=null));
  if(!allValues.length){canvas.hidden=true;return;}
  function paint(){
    // A escala acompanha só as séries visíveis.
    const shown=result.series.flatMap((line,index)=>hidden.has(index)?[]:line.values.filter(value=>value!=null));
    const values=shown.length?shown:[0];
    const width=Math.max(260,Math.round(canvas.getBoundingClientRect().width));
    const height=245,dpr=window.devicePixelRatio||1;
    canvas.width=width*dpr;canvas.height=height*dpr;
    const ctx=canvas.getContext('2d');
    if(!ctx)return;
    ctx.scale(dpr,dpr);
    const lower=Math.min(0,...values),upper=Math.max(0,...values);
    const min=lower===upper?-1:lower,max=lower===upper?1:upper;
    const left=54,right=width-15,top=14,bottom=210;
    const x=index=>left+(right-left)*index/(result.dates.length-1);
    const y=value=>bottom-(bottom-top)*(value-min)/(max-min);
    ctx.font='11px system-ui';
    ctx.fillStyle='#52617c';
    ctx.textAlign='right';
    for(let i=0;i<=4;i++){
      const value=min+(max-min)*i/4;
      const axis=y(value);
      ctx.strokeStyle='#d4e2ef';ctx.lineWidth=1;
      ctx.beginPath();ctx.moveTo(left,axis);ctx.lineTo(right,axis);ctx.stroke();
      ctx.fillText(format(value),left-6,axis+4);
    }
    ctx.textAlign='center';
    const step=Math.max(1,Math.ceil((result.dates.length-1)/Math.max(2,Math.floor((width-70)/95))));
    result.dates.forEach((day,index)=>{
      if(index!==result.dates.length-1&&(index%step||(result.dates.length-1-index)<step))return;
      const label=day.slice(5,7)+'/'+day.slice(0,4);
      ctx.fillText(label,Math.min(right-15,x(index)),bottom+21);
    });
    // 1.0089 r41: área suave sob o ativo; referências de trás para frente para o CDI ficar visível sobre a SELIC.
    const assetLine=result.series[0];
    if(assetLine&&!hidden.has(0)){
      const pts=assetLine.values.map((v,i)=>v==null?null:[x(i),y(v)]).filter(Boolean);
      if(pts.length>1){
        const base0=y(Math.max(min,Math.min(max,0)));
        const grad=ctx.createLinearGradient(0,top,0,bottom);grad.addColorStop(0,'rgba(8,124,100,.18)');grad.addColorStop(1,'rgba(8,124,100,.02)');
        ctx.fillStyle=grad;ctx.beginPath();ctx.moveTo(pts[0][0],base0);for(const [px,py] of pts)ctx.lineTo(px,py);ctx.lineTo(pts.at(-1)[0],base0);ctx.closePath();ctx.fill();
      }
    }
    const order=[...result.series.keys()].slice(1).reverse().concat([0]);
    for(const index of order){
      const line=result.series[index];
      if(hidden.has(index))continue;
      ctx.strokeStyle=colors[index];ctx.lineWidth=index===0?3:2;
      ctx.setLineDash(index===0?[]:[[5,2],[2,3],[8,3],[10,3,2,3]][index-1]);
      ctx.beginPath();
      let previous=false;
      line.values.forEach((value,point)=>{
        if(value==null){previous=false;return;}
        if(previous)ctx.lineTo(x(point),y(value));else ctx.moveTo(x(point),y(value));
        previous=true;
      });
      ctx.stroke();
    }
  }
  paint();
  const observer=new ResizeObserver(()=>{if(container.isConnected)paint();else observer.disconnect();});
  observer.observe(container);
}


