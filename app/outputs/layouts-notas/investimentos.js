const investmentNavigation = new WeakMap();

function setupInvestmentMenu(side, workspaceLayout, hub, content, manage) {
  const entries=new Map([...side.children].map(button=>[button.textContent,button]));
  const shortcuts=[
    ['Importar notas de corretagem','portfolio-note-open'],
    ['Operação em conta','portfolio-cash'],
    // r41: Eventos ganha acesso próprio; o pop-up Cadastros e consultas saiu do menu (cada operação tem lugar próprio).
    ['Eventos',()=>manage('event-add')],
    // r73: nota de BTC ao lado da nota de corretagem (mesmo padrão). Usa a conta escolhida em Proventos.
    ['Importar nota de BTC',()=>{
      [...side.children].find(button=>button.dataset.area==='Proventos')?.click();
      let tries=0;
      const wait=setInterval(()=>{
        const bridge=document.querySelector('.investment-btc-note-bridge');
        if(bridge||++tries>40){clearInterval(wait);bridge?.click();}
      },100);
    }]
  ];
  for(const [label,id] of shortcuts){
    const button=document.createElement('button');
    button.type='button';
    button.textContent=label;
    button.onclick=typeof id==='function'?id:()=>byId(id).click();
    entries.set(label,button);
  }
  const areas=[
    ['Visão geral',['Visão geral']],
    ['Carteira',['Carteira','Estratégias']],
    ['Desempenho',['Evolução','Análise por período','Índices','Resultados financeiros','Balanço patrimonial']],
    ['Proventos',['Proventos']],
    ['Movimentações',['Histórico de operações','Histórico de notas','Importar notas de corretagem','Importar nota de BTC','Extrato da conta','Operação em conta','Eventos','Documentos']],
    ['Impostos',['Apuração mensal','Declaração anual','GCAP']],
    ['Cadastros',['Contas','Ativos','Cotações','Automações']]
  ];
  const tabs=document.createElement('nav');
  tabs.className='investment-area-tabs';
  side.replaceChildren();
  side.setAttribute('aria-label','Áreas de Investimentos');
  // r41: ＋ Novo, visível em qualquer área: comprar/aplicar, vender/resgatar e provento.
  const quick=document.createElement('details');quick.className='investment-quick-add';
  const quickLabel=document.createElement('summary');quickLabel.textContent='＋ Novo';quickLabel.title='Nova operação de investimento';quick.append(quickLabel);
  const quickMenu=document.createElement('div');quickMenu.className='investment-quick-menu';
  for(const [label,mode] of [['Comprar ou aplicar','fund-new'],['Vender ou resgatar','investment-exit'],['Registrar provento','payout-new']]){
    const item=document.createElement('button');item.type='button';item.textContent=label;
    item.onclick=()=>{quick.open=false;manage(mode);};quickMenu.append(item);
  }
  quick.append(quickMenu);
  // r42: o menu ＋ Novo fecha ao clicar fora dele.
  document.addEventListener('click',event=>{if(quick.open&&!quick.contains(event.target))quick.open=false;});
  quick.addEventListener('keydown',event=>{if(event.key==='Escape'&&quick.open){quick.open=false;quickLabel.focus();}});
  function select(section,entry){
    for(const button of side.children){
      if(button.dataset.area===section)button.setAttribute('aria-current','page');
      else button.removeAttribute('aria-current');
    }
    for(const button of tabs.children){
      if(button.textContent===entry)button.setAttribute('aria-current','page');
      else button.removeAttribute('aria-current');
    }
  }
  for(const [section,destinations] of areas){
    const parent=document.createElement('button');
    parent.type='button';
    parent.textContent=section;
    parent.dataset.area=section;
    parent.onclick=()=>open(section,destinations,destinations[0]);
    // r78: Imposto de renda liberado com o selo Em teste (apuração de conferência).
    if(section==='Impostos'){
      const badge=document.createElement('span');badge.className='badge-test';badge.textContent='Em teste';
      parent.append(' ',badge);parent.title='Imposto de renda · função em teste';
    }
    side.append(parent);
    for(const name of destinations){
      entries.get(name).addEventListener('click',()=>select(section,name));
    }
  }
  function open(section,destinations,entry){
    tabs.setAttribute('aria-label','Consultas de '+section);
    tabs.hidden=destinations.length===1;
    tabs.replaceChildren(...destinations.map(name=>entries.get(name)));
    select(section,entry);
    entries.get(entry).click();
  }
  // r43: ＋ Novo fica fora do menu lateral, à direita do título de Investimentos.
  quick.classList.add('investment-quick-header');
  byId('portfolio-title').parentElement.querySelectorAll('.investment-quick-header').forEach(node=>node.remove());
  byId('portfolio-title').parentElement.append(quick);
  select('Visão geral','Visão geral');
  tabs.hidden=true;
  content.insertBefore(tabs,content.lastElementChild);
  workspaceLayout.prepend(side);
  hub.append(workspaceLayout);
  investmentNavigation.set(side,{home:workspaceLayout,content,tabs,navigate(section,entry){
    const targets=areas.find(([name])=>name===section)?.[1];
    if(targets?.includes(entry))open(section,targets,entry);
  }});
  byId('investment-note-home').classList.add('investment-organized');
}


function investmentDistribution(positions, records, signed) {
  const section = document.createElement('section');
  section.className = 'investment-distribution';
  const heading = document.createElement('h3');
  heading.textContent = 'Distribuição da carteira';
  section.append(heading);
  const groups = new Map();
  for (const position of positions) {
    const kind = records.assets.find(asset => asset.id === position.asset)?.kind || 'Outros';
    const current = groups.get(kind) || { value: 0, missing:0, covered:0 };
    if (position.cents == null) current.missing++;
    else { current.value += position.cents; current.covered++; }
    groups.set(kind, current);
  }
  if (!groups.size) {
    const empty = document.createElement('p');
    empty.textContent = 'Nenhuma posição registrada para esta seleção.';
    section.append(empty);
  }
  const total = [...groups.values()].reduce((sum, group) => sum + group.value, 0);
  const complete = total > 0 && [...groups.values()].every(group => group.missing === 0 && group.value >= 0);
  if (total > 0 && [...groups.values()].every(group => group.value >= 0)) {
    const donut = leveDonut([...groups].map(([kind, group]) => ({label: kind, cents: group.value})),
      {title: 'Distribuição da carteira por classe', center: complete ? 'Carteira' : 'Com cotação'});
    if (donut) {
      section.append(donut);
      if (!complete) {
        const note = document.createElement('small');
        note.className = 'leve-chart-note';
        note.textContent = 'Posições sem cotação ficam fora do gráfico.';
        section.append(note);
      }
    }
  }
  const sortedGroups = [...groups].sort(([leftName, left], [rightName, right]) =>
    Number(Boolean(right.covered)) - Number(Boolean(left.covered)) ||
    right.value - left.value || leftName.localeCompare(rightName, 'pt-BR'));
  const missingGroups = document.createElement('ul');
  let missingPositions = 0;
  for (const [kind, group] of sortedGroups) {
    const row = document.createElement('p');
    row.className = 'investment-distribution-class';
    const label = document.createElement('span');
    const value = document.createElement('strong');
    label.textContent = kind;
    if (group.covered) signed(group.value, value);
    else value.textContent = 'Sem cotação';
    row.append(label, value);
    if (group.covered && total > 0) {
      const share = (group.value / total).toLocaleString('pt-BR', {style:'percent',maximumFractionDigits:2});
      const participation = document.createElement('small');
      participation.className = 'investment-distribution-share';
      participation.textContent = ' · ' + share + (complete ? '' : ' do valor coberto');
      row.append(participation);
    }
    if (group.missing) {
      missingPositions += group.missing;
      const item = document.createElement('li');
      item.textContent = kind + ' · ' + group.missing + ' sem cotação';
      missingGroups.append(item);
      const missing = document.createElement('small');
      missing.className = 'investment-distribution-missing';
      missing.textContent = ' · ' + group.missing + ' sem cotação';
      row.append(missing);
    }
    section.append(row);
  }
  if (missingPositions) {
    const details = document.createElement('details');
    details.className = 'investment-distribution-coverage';
    const summary = document.createElement('summary');
    summary.textContent = missingPositions === 1 ? '1 posição sem cotação' : missingPositions + ' posições sem cotação';
    details.append(summary, missingGroups);
    section.append(details);
  }
  return section;
}

function investmentPositionCard(pos, name, accountName, quote, missing, onNotes, signed, money, noteDay, kind, openAsset) {
  const card = document.createElement('article');
  card.className = 'investment-position-card';
  const title = document.createElement('h4');
  if (openAsset) {
    const link=document.createElement('a');
    link.href='#ativo-'+pos.asset;
    link.textContent=name;
    link.onclick=event=>{event.preventDefault();openAsset();};
    title.append(link);
  } else title.textContent = name;
  // 1.0089 r34 (P_LOTE19_35): cotação com mais de 7 dias fica destacada com a data da última cotação.
  if (quote && quote.day && !['CDB','RDB','LCA','LCI','LC','LIG','CRA','CRI','LF','Debênture'].includes(kind)) {
    const today = new Date(), ref = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
    const age = (ref - Date.parse(String(quote.day).slice(0, 10) + 'T00:00:00Z')) / 86400000;
    if (age > 7) {
      const stale = document.createElement('span');
      stale.className = 'investment-stale-quote';
      stale.textContent = 'cotação de ' + noteDay(quote.day);
      stale.title = 'Última cotação há ' + Math.round(age) + ' dias. Registre uma cotação mais recente para atualizar o valor.';
      title.append(' ', stale);
    }
  }
  const account = document.createElement('p');
  account.className = 'investment-position-account';
  account.textContent = accountName || '';
  const fields = document.createElement('dl');
  function field(label, text, cents) {
    const item = document.createElement('div');
    const term = document.createElement('dt');
    const value = document.createElement('dd');
    term.textContent = label;
    if (cents == null) value.textContent = text;
    else signed(cents, value);
    item.append(term, value);
    fields.append(item);
    return value;
  }
  const quoteValue = pos.unit_price == null ? 'Indisponível' :
    new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',maximumFractionDigits:8}).format(pos.unit_price);
  const principalOnly = ['CDB','RDB','LCA','LCI','LC','LIG','CRA','CRI','LF','Debênture'].includes(kind);
  if (principalOnly) field('Principal aplicado', 'Indisponível', pos.cost_cents);
  else field('Quantidade', String(pos.quantity).replace('.', ','));
  const estimate = pos.estimated_value;
  if (estimate) field('Origem do valor', estimate.source);
  else field('Cotação', quoteValue);
  if (!principalOnly) field('Custo', 'Indisponível', pos.cost_cents);
  field(estimate ? 'Valor atual estimado' : 'Valor atual', 'Sem cobertura', pos.cents);
  const gain = pos.cost_cents == null || pos.cents == null ? null : pos.cents - pos.cost_cents;
  if (pos.cost_cents == null && pos.cents != null) {
    const value = field('Resultado', 'R$ 0,00');
    value.classList.add('investment-result-unknown');
    const hint = document.createElement('span');
    hint.className = 'investment-result-hint';
    hint.textContent = ' *';
    hint.tabIndex = 0;
    hint.setAttribute('role', 'note');
    hint.setAttribute('aria-label', 'Resultado não apurado: custo de aquisição desconhecido.');
    hint.dataset.tooltip = 'Resultado não apurado: custo de aquisição desconhecido.';
    value.append(hint);
  } else field(estimate ? 'Resultado estimado' : 'Resultado', 'Indisponível', gain);
  card.append(title, account, fields);
  if (estimate) {
    const detail = document.createElement('details'), summary = document.createElement('summary');
    summary.textContent = 'Conferir cálculo e origem';
    const value = document.createElement('p');
    value.className = 'investment-position-source';
    value.textContent = 'Estimativa bruta em '+noteDay(estimate.day)+
      (estimate.accrual_through?' · Correção calculada até '+noteDay(estimate.accrual_through):
       estimate.index_day?' · Último índice publicado: '+noteDay(estimate.index_day):' · Principal liquidado na data.');
    detail.append(summary,value);
    card.append(detail);
  }
  if (pos.value_reason || (!quote && missing)) {
    const source = document.createElement('p');
    source.className = 'investment-position-source';
    source.textContent = pos.value_reason || missing;
    card.append(source);
  }
  if (pos.cost_reason) {
    const reason = document.createElement('p');
    reason.className = 'investment-position-source';
    reason.textContent = pos.cost_reason;
    reason.title = pos.cost_reason;
    card.append(reason);
  }
  const notes = document.createElement('button');
  notes.type = 'button';
  notes.textContent = 'Consultar notas deste ativo';
  notes.onclick = onNotes;
  card.append(notes);
  return card;
}

function investmentEvolution(base, end, account, current, money, noteDay) {
  const section = document.createElement('section');
  section.className = 'investment-evolution';
  const heading = document.createElement('h3');
  heading.textContent = 'Evolução do valor da carteira';
  const status = document.createElement('p');
  status.className = 'investment-evolution-status';
  status.textContent = 'Carregando evolução…';
  section.append(heading, status);
  async function load() {
    const date = new Date(end + '-01T12:00:00Z');
    date.setUTCMonth(date.getUTCMonth() - 11);
    const query = new URLSearchParams({start:date.toISOString().slice(0,7),end,market:'1'});
    if (account) query.set('account', account);
    try {
      const result = await api(base + 'investment-history?' + query);
      if (!current()) return;
      const points = result.points;
      // 08/12/2026: com cobertura parcial, mostra a evolução das posições com cotação em vez de nada.
      const partial = points.some(point => point.cents == null && point.covered_cents != null);
      const valueOf = point => point.cents ?? (partial ? point.covered_cents : null) ?? null;
      if (!points.some(point => valueOf(point) != null)) {
        status.textContent = 'Sem posições com cotação no período.';
        return;
      }
      const firstKnown = points.findIndex(point => valueOf(point) != null || point.cost_cents != null);
      const charted = points.slice(Math.max(0, firstKnown));
      const labels = charted.map(point => noteDay(point.day).slice(3));
      const costs = charted.map(point => point.cost_cents ?? null);
      const series = [{name: partial ? 'Posições com cotação' : 'Valor de mercado', values: charted.map(valueOf), color: '#2f6f9f'}];
      if (costs.some(value => value != null)) series.push({name: 'Custo', values: costs, color: '#8a9aa8', dashed: true});
      const canvas = leveLineChart(labels, series, {title: 'Valor de mercado e custo da carteira por mês'});
      canvas.classList.add('investment-evolution-chart');
      status.textContent = (partial ? 'Cobertura parcial: soma das posições com cotação ou estimativa' : 'Valor de mercado e custo') + ' por mês · ' + noteDay(charted[0].day) + ' a ' + noteDay(charted.at(-1).day);
      const details = document.createElement('details');
      const summary = document.createElement('summary');
      summary.textContent = 'Ver valores mensais';
      const list = document.createElement('dl');
      for (const point of points) {
        const term = document.createElement('dt'), value = document.createElement('dd');
        term.textContent = noteDay(point.day);
        value.textContent = (point.cents != null ? money.format(point.cents / 100) : point.covered_cents != null ? money.format(point.covered_cents / 100) + ' (parcial)' : 'Sem cobertura') +
          (point.cost_cents == null ? '' : ' · custo ' + money.format(point.cost_cents / 100));
        if ((point.cents ?? point.covered_cents) < 0) value.className = 'negative';
        list.append(term, value);
      }
      details.append(summary, list);
      section.append(canvas, details);
    } catch (error) {
      if (current()) status.textContent = 'Evolução indisponível: ' + error.message;
    }
  }
  load();
  return section;
}

function investmentPositionTable(kind, element) {
  const principal=['CDB','RDB','LCA','LCI','LC','LIG','CRA','CRI','LF','Debênture'].includes(kind);
  const wrap=element('div');
  wrap.className='investment-position-table';
  wrap.tabIndex=0;
  wrap.setAttribute('role','region');
  wrap.setAttribute('aria-label','Posições de '+kind);
  const table=element('table');
  const head=table.createTHead().insertRow();
  for(const label of ['Ativo',principal?'Principal aplicado':'Custo apurado','Valor atual','Resultado','Situação']){
    const cell=element('th',label);cell.scope='col';head.append(cell);
  }
  wrap.append(table);
  const rows=table.createTBody();
  function append(position,card,signed){
    const row=rows.insertRow();
    row.dataset.missing=String(position.cents==null);
    const identity=row.insertCell();
    const heading=card.querySelector('h4');
    const assetLink=heading.querySelector('a');
    if(assetLink){
      const fullName=assetLink.textContent;
      const compactName=fullName.replace(/^(CDB|RDB|LCA|LCI|LC|LIG|CRA|CRI|LF|Debênture)\s*[·-]\s*/i,'').split(/\s+·\s+/)[0];
      const shortLabel=element('span',compactName);
      shortLabel.className='position-compact-name';
      const fullLabel=element('span',fullName);
      fullLabel.className='position-full-name';
      assetLink.replaceChildren(shortLabel,fullLabel);
      assetLink.setAttribute('aria-label',fullName);
      assetLink.title=fullName;
    }
    identity.append(heading,card.querySelector('.investment-position-account'));
    const details=element('details');
    const detailSummary=element('summary');
    const detailAccount=element('span', card.querySelector('.investment-position-account')?.textContent || '');
    detailAccount.className='position-mobile-account';
    const detailLabel=element('span','Dados, cálculo e notas');
    detailSummary.append(detailAccount, detailLabel);
    details.append(detailSummary,...card.children);
    const mobileValue=element('div');
    mobileValue.className='position-mobile-value';
    const valueLabel=element('span',position.estimated_value?'Valor atual estimado':'Valor atual');
    const current=element('strong','Sem cobertura');
    if(position.cents!=null)signed(position.cents,current);
    mobileValue.append(valueLabel,current);
    identity.append(mobileValue,details);
    function amount(cents,missing){
      const cell=row.insertCell();
      if(cents==null)cell.textContent=missing;else signed(cents,cell);
      cell.classList.add('investment-table-number');
    }
    amount(position.cost_cents,'Indisponível');
    amount(position.cents,'Sem cobertura');
    amount(position.cents!=null&&position.cost_cents!=null?position.cents-position.cost_cents:null,'Indisponível');
    const situation=element('span',position.cents==null?'Sem cobertura':position.estimated_value?'Estimado pelo contrato':'Com cotação');
    situation.className='investment-asset-coverage';
    situation.classList.toggle('has-gap',position.cents==null);
    row.insertCell().append(situation);
    group(position,row,signed);
  }
  // r74: o mesmo ativo em várias contas vira uma linha só (soma das contas), com as contas num expansor.
  const groups=new Map();
  function group(position,row,signed){
    const key=String(position.asset??row.querySelector('a[href^="#ativo-"]')?.getAttribute('href')??'');
    if(!key)return;
    const entry=groups.get(key)||{rows:[],positions:[],summary:null};groups.set(key,entry);
    entry.rows.push(row);entry.positions.push(position);
    if(entry.rows.length<2)return;
    if(!entry.summary){
      const summary=element('tr');summary.className='position-asset-summary';
      entry.rows[0].before(summary);entry.summary=summary;
    }
    const summary=entry.summary;summary.replaceChildren();
    const sum=field=>entry.positions.every(p=>p[field]!=null)?entry.positions.reduce((s,p)=>s+p[field],0):null;
    const identity=summary.insertCell();
    const link=entry.rows[0].querySelector('h4')?.cloneNode(true);
    // 1.0089 r6: a cópia do nome perde o clique; repassa ao link original para abrir a página do ativo.
    const original=entry.rows[0].querySelector('h4 a[href^="#ativo-"]'),copy=link?.querySelector('a[href^="#ativo-"]');
    if(original&&copy)copy.onclick=event=>{event.preventDefault();original.click();};
    const toggle=element('button');toggle.type='button';toggle.className='position-accounts-toggle';
    const open=entry.rows[0].hidden===false&&entry.open;
    toggle.textContent=(entry.open?'▾ ':'▸ ')+entry.rows.length+' contas';
    toggle.setAttribute('aria-expanded',String(Boolean(entry.open)));
    toggle.title='Mostrar a posição em cada conta';
    toggle.onclick=()=>{entry.open=!entry.open;for(const r of entry.rows)r.hidden=!entry.open;toggle.textContent=(entry.open?'▾ ':'▸ ')+entry.rows.length+' contas';toggle.setAttribute('aria-expanded',String(entry.open));};
    if(link)identity.append(link);identity.append(toggle);
    const cell=cents=>{const c=summary.insertCell();c.classList.add('investment-table-number');if(cents==null)c.textContent='Indisponível';else signed(cents,c);};
    const cost=sum('cost_cents'),value=sum('cents');
    cell(cost);cell(value);cell(cost!=null&&value!=null?value-cost:null);
    const covered=entry.positions.filter(p=>p.cents!=null).length;
    const situation=element('span',covered===entry.positions.length?'Com cotação':covered?'Cobertura parcial':'Sem cobertura');
    situation.className='investment-asset-coverage';situation.classList.toggle('has-gap',covered<entry.positions.length);
    summary.insertCell().append(situation);
    for(const r of entry.rows){r.classList.add('position-account-row');r.hidden=!entry.open;}
  }
  return {wrap,append};
}


function mobilePortfolioPoint(point, selected){
  if(!point||selected===null)return point;
  const holdings=point.holdings.filter(p=>selected.has(String(p.account)));
  const covered=holdings.filter(p=>p.cents!=null);
  const total=covered.reduce((sum,p)=>sum+p.cents,0);
  const ids=new Set(holdings.map(p=>String(p.asset)));
  const subset=items=>Object.fromEntries(Object.entries(items||{}).filter(([id])=>ids.has(id)));
  return {...point,holdings,covered_cents:covered.length?total:null,cents:holdings.length&&covered.length===holdings.length?total:null,
    estimated_positions:holdings.filter(p=>p.estimated_value).length,quotes:subset(point.quotes),missing:subset(point.missing)};
}
function mobilePortfolioTools(body,account,state,refresh,element,action){
  const tools=element('div');tools.className='mobile-portfolio-tools';
  const available=Array.from(account.options).filter(o=>o.value);
  const choices=state.accounts??(account.value?new Set([account.value]):new Set(available.map(o=>o.value)));
  const filter=action(choices.size===available.length?'Todas as contas':choices.size===1?available.find(o=>choices.has(o.value))?.textContent||'Conta':'Contas ('+choices.size+')',()=>{
    const dialog=element('dialog');dialog.className='mobile-portfolio-sheet';dialog.setAttribute('aria-label','Contas da Carteira');
    dialog.append(element('h3','Contas da Carteira'));const inputs=[];
    for(const option of available){
      const label=element('label'),box=element('input');box.type='checkbox';box.value=option.value;box.checked=choices.has(option.value);
      label.append(box,document.createTextNode(option.textContent));dialog.append(label);inputs.push(box);
    }
    const actions=element('div');actions.append(action('Voltar',()=>dialog.close()),action('Aplicar seleção',()=>{
      const checked=inputs.filter(box=>box.checked).map(box=>box.value);
      account.value=checked.length===1?checked[0]:'';
      state.accounts=checked.length===available.length||checked.length===1?null:new Set(checked);
      dialog.close();refresh();
    }));dialog.append(actions);dialog.onclose=()=>{dialog.remove();if(filter.isConnected)filter.focus()};body.append(dialog);dialog.showModal();
  });
  filter.setAttribute('aria-haspopup','dialog');
  const toggle=action('',()=>{state.masked=!state.masked;mask()});
  function mask(){body.classList.toggle('masked-portfolio',state.masked);toggle.textContent=state.masked?'Mostrar valores':'Ocultar valores';toggle.setAttribute('aria-pressed',String(state.masked))}
  mask();
  const toolbar=account.closest('.toolbar');
  if(toolbar){
    toolbar.querySelectorAll(':scope > .portfolio-account-compact').forEach(item=>item.remove());
    const field=element('label','Conta');field.className='portfolio-account-compact';field.append(filter);
    toolbar.prepend(field);tools.append(toggle);
  }else tools.append(filter,toggle);
  body.prepend(tools);
}
