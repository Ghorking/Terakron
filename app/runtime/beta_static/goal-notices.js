/* Confirmed-write notifications. No timers, polling, financial writes or AI calls. */
(()=>{
  const host=document.createElement('aside');host.id='goal-notice-toast';host.hidden=true;
  host.setAttribute('role','status');host.setAttribute('aria-live','polite');host.setAttribute('aria-atomic','true');
  const header=document.createElement('div'),title=document.createElement('strong'),close=document.createElement('button');
  header.className='goal-notice-heading';close.type='button';close.textContent='×';close.className='goal-notice-close';close.setAttribute('aria-label','Fechar aviso da meta');
  const text=document.createElement('p'),actions=document.createElement('div'),view=document.createElement('button'),period=document.createElement('small');
  view.type='button';view.textContent='Ver meta';view.className='secondary';actions.className='goal-notice-actions';
  header.append(title,close);actions.append(view,period);host.append(header,text,actions);document.body.append(host);
  let queue=[],current=null,owner=null;
  const money=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'});
  function show(){
    current=queue.shift()||null;host.hidden=!current;if(!current)return;
    const expense=current.kind==='expense',over=current.actual_cents>current.target_cents;
    title.textContent=current.category+(expense?(current.level===80?' está perto do limite':over?' ultrapassou o limite':' atingiu o limite'):(current.level===80?' está perto da meta de receita':over?' superou a meta de receita':' atingiu a meta de receita'));
    host.classList.toggle('goal-notice-positive',!expense&&current.level===100);
    const percentage=current.target_cents>0?(current.actual_cents*100/current.target_cents).toLocaleString('pt-BR',{maximumFractionDigits:1}):null;
    text.textContent=money.format(current.actual_cents/100)+' de '+money.format(current.target_cents/100)+(percentage===null?' · limite zero.':' · '+percentage+'% '+(expense?'do limite.':'da meta.'));
    const [year,month]=current.month.split('-').map(Number);
    period.textContent=new Intl.DateTimeFormat('pt-BR',{month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(Date.UTC(year,month-1,1)));
  }
  close.addEventListener('click',show);
  // 1.0089 r29 (P_META_VER_DETALHE_01): Ver meta abre o Orçamento no mês do aviso, rola até a categoria,
  // destaca a linha e abre o detalhamento (lançamentos ou subcategorias), sem precisar procurar.
  function findGoalRow(notice,allowStale){
    const types={expense:'Despesa',income:'Receita'};
    return [...document.querySelectorAll('#budget-table tbody tr.budget-root')].find(line=>(allowStale||!line.dataset.goalStale)&&
      line.querySelector('.budget-category-name')?.textContent.replace(/ \(arquivada\)$/,'')===notice.category
      && (!notice.kind||line.querySelector('.budget-type')?.textContent===types[notice.kind]));
  }
  async function focusGoal(notice){
    for(let attempt=0;attempt<40;attempt++){
      await new Promise(resolve=>setTimeout(resolve,150));
      const line=findGoalRow(notice,attempt>25);
      if(!line){
        const kind=document.getElementById('budget-kind');
        if(attempt===20&&kind?.value){kind.value='';kind.dispatchEvent(new Event('change',{bubbles:true}));document.getElementById('show-budget').click();}
        continue;
      }
      const toggle=line.querySelector('.table-actions button.icon[aria-expanded]');
      if(toggle?.getAttribute('aria-expanded')==='false')toggle.click();
      line.scrollIntoView({block:'center',behavior:'smooth'});
      document.querySelectorAll('#budget-table .goal-row-focus').forEach(row=>row.classList.remove('goal-row-focus'));
      line.classList.add('goal-row-focus');setTimeout(()=>line.classList.remove('goal-row-focus'),4000);
      (toggle||line.querySelector('button'))?.focus({preventScroll:true});
      return;
    }
  }
  view.addEventListener('click',()=>{if(!current)return;const notice=current;document.querySelectorAll('#budget-table tbody tr').forEach(row=>{row.dataset.goalStale='1';});document.getElementById('budget-month').value=notice.month;document.getElementById('show-budget').click();focusGoal(notice);});
  window.addEventListener('terakron:goal-notices',event=>{
    const detail=event.detail;if(!detail?.owner||!Array.isArray(detail.notices))return;
    if(owner!==detail.owner){owner=detail.owner;queue=[];current=null;}
    queue.push(...detail.notices.filter(n=>Number.isInteger(n.target_cents)&&n.target_cents>=0&&Number.isInteger(n.actual_cents)&&/^\d{4}-\d{2}$/.test(n.month)));
    if(!current)show();
  });
  window.addEventListener('terakron:workspace',()=>{owner=null;queue=[];current=null;host.hidden=true;});
})();
