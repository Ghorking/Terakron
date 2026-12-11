/* Gráficos do tema Leve: SVG leve, linhas finas, até cinco cores, valores em R$ por foco/toque. */
const LEVE_CHART_COLORS=['#2f6f9f','#4f9a80','#c99a3c','#8a74b8','#c0776a'];
const LEVE_CHART_OTHER='#b7c4cf';
const leveChartMoney=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'});
function levePayoutChart(points, labels) {
  const kinds=[['dividend','Dividendos'],['jcp','JCP'],['yield','Rendimentos'],['coupon','Cupons de juros'],['amortization','Amortização']];
  const sum=values=>kinds.reduce((total,[kind])=>total+(values[kind]||0),0);
  const maximum=Math.max(1,...points.map(point=>sum(point.values)));
  const figure=document.createElement('figure');
  figure.className='leve-chart leve-payouts';
  const svg=leveSvg('svg',{viewBox:'0 0 480 122',role:'group','aria-label':'Proventos recebidos por mês e tipo'});
  const legend=document.createElement('ul'),axis=document.createElement('div');
  legend.className='leve-chart-legend leve-chart-legend-inline';axis.className='leve-chart-axis';
  for(const [i,[,name]] of kinds.entries()){
    const item=document.createElement('li'),dot=document.createElement('span');
    dot.className='leve-chart-dot';dot.style.backgroundColor=LEVE_CHART_COLORS[i];
    item.append(dot,name);legend.append(item);
  }
  for(const label of [labels[0],labels.at(-1)]){
    const tick=document.createElement('span');tick.textContent=label;axis.append(tick);
  }
  const tip=leveChartTip(figure),step=480/points.length;
  for(const [i,point] of points.entries()){
    let bottom=120;
    for(const [j,[kind,name]] of kinds.entries()){
      const value=point.values[kind];
      if(!value)continue;
      const height=value/maximum*112;
      const bar=leveSvg('rect',{x:step*(i+.12),y:bottom-height,width:step*.76,height,fill:LEVE_CHART_COLORS[j]});
      tip(bar,labels[i]+' · '+name+' · '+leveChartMoney.format(value/100));
      svg.append(bar);bottom-=height;
    }
  }
  figure.prepend(legend,svg,axis);
  return figure;
}
function leveSvg(tag,attributes={}){
  const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [name,value] of Object.entries(attributes))node.setAttribute(name,String(value));
  return node;
}
function leveChartTip(figure){
  const tip=document.createElement('p');tip.className='leve-chart-tip';tip.setAttribute('aria-live','polite');
  figure.append(tip);
  return (node,text)=>{
    node.setAttribute('tabindex','0');node.setAttribute('role','img');node.setAttribute('aria-label',text);
    const title=leveSvg('title');title.textContent=text;node.append(title);
    const show=()=>{tip.textContent=text;};
    node.addEventListener('mouseenter',show);node.addEventListener('focus',show);node.addEventListener('click',show);
  };
}
/* items: [{label, cents}] com valores positivos. */
function leveDonut(items,{title,center}={}){
  const figure=document.createElement('figure');figure.className='leve-chart leve-donut';
  const valid=items.filter(item=>item.cents>0).sort((a,b)=>b.cents-a.cents);
  const total=valid.reduce((sum,item)=>sum+item.cents,0);
  if(!total)return null;
  const shown=valid.length>5?[...valid.slice(0,4),{label:'Outros',cents:valid.slice(4).reduce((s,i)=>s+i.cents,0),other:true}]:valid;
  const svg=leveSvg('svg',{viewBox:'0 0 120 120',class:'leve-donut-svg'});
  svg.setAttribute('aria-label',(title||'Distribuição')+': '+shown.map(i=>i.label+' '+Math.round(i.cents*100/total)+'%').join(', '));
  svg.setAttribute('role','img');
  const tip=leveChartTip(figure);
  const radius=46,length=2*Math.PI*radius;let offset=0;
  svg.append(leveSvg('circle',{cx:60,cy:60,r:radius,fill:'none',stroke:'#eef3f6','stroke-width':14}));
  shown.forEach((item,index)=>{
    const share=item.cents/total,color=item.other?LEVE_CHART_OTHER:LEVE_CHART_COLORS[index];
    const arc=leveSvg('circle',{cx:60,cy:60,r:radius,fill:'none',stroke:color,'stroke-width':14,
      'stroke-dasharray':`${Math.max(share*length-1.2,0.6)} ${length}`,'stroke-dashoffset':-offset,transform:'rotate(-90 60 60)'});
    tip(arc,item.label+' · '+leveChartMoney.format(item.cents/100)+' · '+(share*100).toFixed(1).replace('.',',')+'%');
    svg.append(arc);offset+=share*length;item.color=color;
  });
  const label=leveSvg('text',{x:60,y:57,'text-anchor':'middle',class:'leve-donut-caption'});label.textContent=center||'Total';
  const value=leveSvg('text',{x:60,y:71,'text-anchor':'middle',class:'leve-donut-total'});
  value.textContent=leveChartMoney.format(total/100).replace(/\s/g,' ');
  svg.append(label,value);
  const legend=document.createElement('ul');legend.className='leve-chart-legend';
  for(const item of shown){
    const row=document.createElement('li'),dot=document.createElement('span'),name=document.createElement('span'),pct=document.createElement('strong');
    dot.className='leve-chart-dot';dot.style.background=item.color;name.textContent=item.label;
    pct.textContent=(item.cents*100/total).toFixed(1).replace('.',',')+'%';
    row.append(dot,name,pct);legend.append(row);
  }
  figure.prepend(svg);figure.insertBefore(legend,svg.nextSibling);
  return figure;
}
/* series: [{name, values:[cents|null], color, dashed}] alinhadas a labels. */
function leveLineChart(labels,series,{title}={}){
  const figure=document.createElement('figure');figure.className='leve-chart leve-line';
  const all=series.flatMap(s=>s.values.filter(v=>v!=null));
  if(!all.length)return null;
  const width=400,height=200,left=8,right=8,top=8,bottom=6;
  let low=Math.min(0,...all),high=Math.max(0,...all);if(high===low)high=low+1;
  high+=(high-low)*.08;
  const x=i=>left+i*(width-left-right)/Math.max(1,labels.length-1);
  const y=v=>top+(high-v)*(height-top-bottom)/(high-low);
  const svg=leveSvg('svg',{viewBox:`0 0 ${width} ${height}`,class:'leve-line-svg',role:'img'});
  svg.setAttribute('aria-label',(title||'Evolução')+'. Valores mensais disponíveis na lista abaixo.');
  for(const fraction of [0,.5,1]){
    const line=top+fraction*(height-top-bottom);
    svg.append(leveSvg('line',{x1:left,x2:width-right,y1:line,y2:line,class:'leve-chart-grid'}));
  }
  const compact=new Intl.NumberFormat('pt-BR',{notation:'compact',maximumFractionDigits:1});
  const plot=document.createElement('div');plot.className='leve-line-plot';
  for(const [value,place] of [[high,'top'],[low,'bottom']]){
    const mark=document.createElement('span');mark.className='leve-chart-scale leve-chart-scale-'+place+(value<0?' negative':'');
    mark.textContent='R$ '+compact.format(value/100);plot.append(mark);
  }
  if(low<0)svg.append(leveSvg('line',{x1:left,x2:width-right,y1:y(0),y2:y(0),class:'leve-chart-zero'}));
  const tip=leveChartTip(figure);
  series.forEach((serie,index)=>{
    const color=serie.color||LEVE_CHART_COLORS[index];
    let path='',open=false;
    serie.values.forEach((value,i)=>{
      if(value==null){open=false;return;}
      path+=(open?'L':'M')+x(i).toFixed(1)+','+y(value).toFixed(1);open=true;
    });
    svg.append(leveSvg('path',{d:path,fill:'none',stroke:color,'stroke-width':2,
      'stroke-linejoin':'round','stroke-linecap':'round','vector-effect':'non-scaling-stroke',...(serie.dashed?{'stroke-dasharray':'5 4'}:{})}));
    serie.values.forEach((value,i)=>{
      if(value==null)return;
      const dot=leveSvg('circle',{cx:x(i),cy:y(value),r:4,fill:value<0?'#c0392b':color,class:'leve-chart-point'});
      tip(dot,serie.name+' · '+labels[i]+' · '+leveChartMoney.format(value/100));svg.append(dot);
    });
  });
  const axis=document.createElement('div');axis.className='leve-chart-axis';
  for(const i of [...new Set([0,Math.floor((labels.length-1)/2),labels.length-1])]){
    const tick=document.createElement('span');tick.textContent=labels[i];axis.append(tick);
  }
  const legend=document.createElement('ul');legend.className='leve-chart-legend leve-chart-legend-inline';
  series.forEach((serie,index)=>{
    const row=document.createElement('li'),dot=document.createElement('span'),name=document.createElement('span');
    dot.className='leve-chart-dot'+(serie.dashed?' leve-chart-dashed':'');dot.style.background=serie.color||LEVE_CHART_COLORS[index];
    name.textContent=serie.name;row.append(dot,name);legend.append(row);
  });
  plot.prepend(svg);figure.prepend(legend,plot,axis);
  return figure;
}
/* rows: [{label, planned, actual}] em centavos positivos; excesso em vermelho. */
function leveBudgetBars(rows,{title}={}){
  const valid=rows.filter(row=>row.planned>0||row.actual>0);
  if(!valid.length)return null;
  const figure=document.createElement('figure');figure.className='leve-chart leve-budget-bars';
  figure.setAttribute('aria-label',title||'Previsto e realizado por categoria');figure.setAttribute('role','group');
  const max=Math.max(...valid.map(row=>Math.max(row.planned,row.actual)));
  const list=document.createElement('ul');
  for(const row of valid.sort((a,b)=>Math.max(b.planned,b.actual)-Math.max(a.planned,a.actual))){
    const item=document.createElement('li'),head=document.createElement('div'),name=document.createElement('span'),amount=document.createElement('strong');
    const over=row.planned>0&&row.actual>row.planned;
    name.textContent=row.label;
    amount.textContent=leveChartMoney.format(row.actual/100)+(row.planned?' de '+leveChartMoney.format(row.planned/100):' sem previsto');
    if(over)amount.className='negative';
    head.append(name,amount);
    const track=document.createElement('div');track.className='leve-budget-track';
    const planned=document.createElement('span');planned.className='leve-budget-planned';planned.style.width=(row.planned*100/max)+'%';
    const actual=document.createElement('span');actual.className='leve-budget-actual'+(over?' leve-budget-over':'');actual.style.width=(row.actual*100/max)+'%';
    track.append(planned,actual);
    item.setAttribute('aria-label',row.label+': realizado '+leveChartMoney.format(row.actual/100)+(row.planned?', previsto '+leveChartMoney.format(row.planned/100):'')+(over?', acima do previsto':''));
    item.append(head,track);list.append(item);
  }
  const legend=document.createElement('ul');legend.className='leve-chart-legend leve-chart-legend-inline';
  for(const [label,klass] of [['Realizado','leve-budget-actual'],['Previsto','leve-budget-planned'],['Acima do previsto','leve-budget-over']]){
    const li=document.createElement('li'),dot=document.createElement('span'),name=document.createElement('span');
    dot.className='leve-chart-dot '+klass;name.textContent=label;li.append(dot,name);legend.append(li);
  }
  figure.append(legend,list);
  return figure;
}
