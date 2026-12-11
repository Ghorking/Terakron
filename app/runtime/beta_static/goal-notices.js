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
  view.addEventListener('click',()=>{if(!current)return;document.getElementById('budget-month').value=current.month;document.getElementById('show-budget').click();});
  window.addEventListener('terakron:goal-notices',event=>{
    const detail=event.detail;if(!detail?.owner||!Array.isArray(detail.notices))return;
    if(owner!==detail.owner){owner=detail.owner;queue=[];current=null;}
    queue.push(...detail.notices.filter(n=>Number.isInteger(n.target_cents)&&n.target_cents>=0&&Number.isInteger(n.actual_cents)&&/^\d{4}-\d{2}$/.test(n.month)));
    if(!current)show();
  });
  window.addEventListener('terakron:workspace',()=>{owner=null;queue=[];current=null;host.hidden=true;});
})();
