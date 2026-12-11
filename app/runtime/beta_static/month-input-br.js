'use strict';
/* Apresentação brasileira com contrato nativo de data preservado. */
(() => {
  const valueProperty=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value'),bound=new WeakSet();
  const months = ['Janeiro','Fevereiro','Março','Abril','Maio','Junho','Julho','Agosto','Setembro','Outubro','Novembro','Dezembro'];
  const measure = document.createElement('canvas').getContext('2d');
  const importDates = new Set(['correction-data','correction-data_prevista','correction-data_conferencia']);

  function formattedDate(value,monthOnly){
    const iso=(monthOnly?/^(\d{4})-(\d{2})$/:/^(\d{4})-(\d{2})-(\d{2})$/).exec(value);
    if(iso)return monthOnly?`${iso[2]}/${iso[1]}`:`${iso[3]}/${iso[2]}/${iso[1]}`;
    const br=(monthOnly?/^(\d{1,2})\/(\d{2}|\d{4})$/:/^(\d{1,2})\/(\d{1,2})\/(\d{2}|\d{4})$/).exec(value);
    if(!br)return '';
    const parts=br.slice(1),year=parts.pop();
    return [...parts.map(part=>part.padStart(2,'0')),year.length===2?'20'+year:year].join('/');
  }

  document.addEventListener('paste',event=>{
    const input=event.target;
    if(!(input instanceof HTMLInputElement)||input.disabled||input.readOnly)return;
    const native=input.classList.contains('month-br-text')?input.parentElement.querySelector('.month-br-native'):null;
    if(!native&&!importDates.has(input.id))return;
    const value=formattedDate(event.clipboardData?.getData('text').trim()??'',native?.type==='month');
    if(!value)return;
    event.preventDefault();
    input.value=value;
    input.setSelectionRange(value.length,value.length);
    input.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:'insertFromPaste',data:value}));
  });

  function monthLabel(year,month,text){
    const name=months[Number(month)-1];
    const full=name+' '+year;
    const compact=name.slice(0,3)+'/'+year.slice(-2);
    if(!measure||!text.clientWidth)return full;
    const style=getComputedStyle(text);
    measure.font=[style.fontStyle,style.fontWeight,style.fontSize,style.fontFamily].join(' ');
    const available=text.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight);
    return Math.ceil(measure.measureText(full).width)<=available?full:compact;
  }

  const dayName=new Intl.DateTimeFormat('pt-BR',{dateStyle:'full',timeZone:'UTC'});
  const dayMonth=new Intl.DateTimeFormat('pt-BR',{month:'long',year:'numeric',timeZone:'UTC'});
  let datePickerId=0;
  function parseDay(value){
    if(!/^\d{4}-\d{2}-\d{2}$/.test(value))return null;
    const date=new Date(value+'T12:00:00Z');
    return Number.isFinite(+date)&&dayValue(date)===value?date:null;
  }
  const calendarDay=(year,month,day)=>{
    const date=new Date(0);
    date.setUTCHours(12);
    date.setUTCFullYear(year,month,day);
    return date;
  };
  const addDays=(date,days)=>calendarDay(date.getUTCFullYear(),date.getUTCMonth(),date.getUTCDate()+days);
  const dayValue=date=>date.toISOString().slice(0,10);

  function placeCalendar(wrap,panel){
    const anchor=wrap.getBoundingClientRect(),size=panel.getBoundingClientRect(),margin=8;
    const viewport=window.visualViewport;
    const width=viewport?.width||innerWidth,height=viewport?.height||innerHeight;
    const offsetX=viewport?.offsetLeft||0,offsetY=viewport?.offsetTop||0;
    const below=anchor.bottom+5;
    const above=anchor.top-size.height-5;
    const top=below+size.height<=offsetY+height-margin?below:above;
    panel.style.left=Math.max(offsetX+margin,Math.min(anchor.left,offsetX+width-size.width-margin))+'px';
    panel.style.top=Math.max(offsetY+margin,top)+'px';
  }

  function bindDayPicker(input,wrap,picker,read=()=>input.value,write=value=>{input.value=value;}){
    const panel=document.createElement('span');
    panel.id=input.id?input.id+'-calendar':'date-calendar-'+(++datePickerId);
    panel.className='day-br-picker';
    panel.setAttribute('popover','auto');
    panel.setAttribute('role','dialog');
    panel.setAttribute('aria-label','Calendário');
    picker.setAttribute('aria-haspopup','dialog');
    picker.setAttribute('aria-controls',panel.id);
    picker.setAttribute('aria-expanded','false');
    panel.innerHTML='<span class="day-picker-bar"><button type="button" aria-label="Mês anterior">‹</button><strong aria-live="polite"></strong><button type="button" aria-label="Próximo mês">›</button></span>'
      +'<span class="day-picker-week" aria-hidden="true"><span>dom</span><span>seg</span><span>ter</span><span>qua</span><span>qui</span><span>sex</span><span>sáb</span></span>'
      +'<span class="day-picker-days"></span>';
    wrap.append(panel);
    const [previous,next]=panel.querySelectorAll('button');
    const heading=panel.querySelector('strong'),grid=panel.querySelector('.day-picker-days');
    let active,today,min,max,watch;

    const place=()=>placeCalendar(wrap,panel);

    function select(date){
      if(input.disabled||input.readOnly)return;
      write(dayValue(date));
      input.dispatchEvent(new Event('input',{bubbles:true}));
      input.dispatchEvent(new Event('change',{bubbles:true}));
      if(panel.matches(':popover-open'))panel.hidePopover();
      if(picker.isConnected&&!picker.disabled)picker.focus();
    }

    function render(focus=false){
      const year=active.getUTCFullYear(),month=active.getUTCMonth(),selected=read();
      heading.textContent=dayMonth.format(active);
      previous.disabled=calendarDay(year,month,0)<min;
      next.disabled=calendarDay(year,month+1,1)>max;
      const first=calendarDay(year,month,1);
      const start=addDays(first,-first.getUTCDay());
      const fragment=document.createDocumentFragment();
      let focused;
      for(let index=0;index<42;index++){
        const date=addDays(start,index),value=dayValue(date);
        const button=document.createElement('button');
        button.type='button';
        button.textContent=String(date.getUTCDate()).padStart(2,'0');
        button.setAttribute('aria-label',dayName.format(date));
        button.setAttribute('aria-pressed',String(value===selected));
        button.classList.toggle('outside',date.getUTCMonth()!==month);
        if(value===today)button.setAttribute('aria-current','date');
        button.disabled=date<min||date>max;
        button.tabIndex=+date===+active?0:-1;
        if(button.tabIndex===0)focused=button;
        button.addEventListener('click',()=>select(date));
        fragment.append(button);
      }
      grid.replaceChildren(fragment);
      place();
      if(focus)focused?.focus({preventScroll:true});
    }
    function moveMonth(offset){
      const year=active.getUTCFullYear(),month=active.getUTCMonth()+offset;
      const last=calendarDay(year,month+1,0).getUTCDate();
      const candidate=calendarDay(year,month,Math.min(active.getUTCDate(),last));
      const bounded=candidate<min?min:candidate>max?max:candidate;
      if(+active===+bounded)return;
      active=bounded;render(true);
    }
    previous.addEventListener('click',()=>moveMonth(-1));
    next.addEventListener('click',()=>moveMonth(1));
    panel.addEventListener('keydown',event=>{
      if(event.key==='Escape'){
        event.preventDefault();event.stopPropagation();panel.hidePopover();picker.focus();return;
      }
      if(!grid.contains(event.target))return;
      const offsets={ArrowLeft:-1,ArrowRight:1,ArrowUp:-7,ArrowDown:7,Home:-active.getUTCDay(),End:6-active.getUTCDay()};
      if(event.key in offsets){
        event.preventDefault();
        const candidate=addDays(active,offsets[event.key]);
        if(candidate>=min&&candidate<=max){active=candidate;render(true);}
      }
      if(event.key==='PageUp'||event.key==='PageDown'){
        event.preventDefault();moveMonth(event.key==='PageUp'?-1:1);
      }
    });
    for(const type of ['input','change'])panel.addEventListener(type,event=>event.stopPropagation());
    panel.addEventListener('toggle',event=>{
      const open=event.newState==='open';
      picker.setAttribute('aria-expanded',String(open));
      if(!open){watch?.abort();watch=null;}
    });
    picker.addEventListener('click',()=>{
      if(panel.matches(':popover-open')){panel.hidePopover();return;}
      today=currentFinanceDay();
      min=parseDay(input.min)??calendarDay(1,0,1);
      max=parseDay(input.max)??calendarDay(9999,11,31);
      if(min>max)return;
      const candidate=parseDay(read())??parseDay(today);
      active=candidate<min?min:candidate>max?max:candidate;
      panel.showPopover();
      watch?.abort();
      watch=new AbortController();
      const options={signal:watch.signal};
      window.addEventListener('resize',place,options);
      window.addEventListener('scroll',place,{...options,capture:true,passive:true});
      window.visualViewport?.addEventListener('resize',place,options);
      window.visualViewport?.addEventListener('scroll',place,options);
      render(true);
    });
  }

  function calendarTrigger(monthOnly){
    const picker=document.createElement('button');picker.type='button';picker.className='month-br-picker';picker.tabIndex=-1;/* r41: TAB vai ao próximo campo; Alt+↓ ou F4 abrem o calendário. */const graphic=document.createElementNS('http://www.w3.org/2000/svg','svg');
    graphic.setAttribute('viewBox','0 0 24 24');graphic.setAttribute('aria-hidden','true');
    const shape=document.createElementNS(graphic.namespaceURI,'path');
    shape.setAttribute('d','M7 3v4m10-4v4M4 10h16M5 5h14a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1Z');
    graphic.append(shape);picker.append(graphic);picker.title=monthOnly?'Escolher mês no calendário':'Escolher data no calendário';picker.setAttribute('aria-label',picker.title);
    return picker;
  }

  function bind(input){
    if(bound.has(input))return;
    const importText=input.type==='text'&&importDates.has(input.id);
    if(importText&&typeof HTMLElement.prototype.showPopover!=='function')return;
    bound.add(input);
    const monthOnly=input.getAttribute('type')==='month',pattern=monthOnly?'MM/AAAA':'DD/MM/AAAA';
    const acceptedFormat=monthOnly?'MM/AA ou MM/AAAA':pattern;
    const wrap=document.createElement('span');wrap.className='month-br-control';input.before(wrap);wrap.append(input);
    const picker=calendarTrigger(monthOnly);
    if(importText){
      input.classList.add('month-br-text');
      wrap.append(picker);
      const sync=()=>{picker.disabled=input.disabled||input.readOnly;};
      new MutationObserver(sync).observe(input,{attributes:true,attributeFilter:['disabled','readonly']});
      sync();
      bindDayPicker(input,wrap,picker,
        ()=>formattedDate(input.value,false).split('/').reverse().join('-'),
        value=>{input.value=formattedDate(value,false);});
      return;
    }
    const text=document.createElement('input');text.type='text';text.inputMode='numeric';text.maxLength=monthOnly?7:10;text.autocomplete='off';text.placeholder=pattern;text.className='month-br-text';if(input.id)text.id=input.id+'-br';
    const caption=input.getAttribute('aria-label')||input.labels?.[0]?.textContent.trim()||(monthOnly?'Mês':'Data');text.setAttribute('aria-label',caption+' no formato '+acceptedFormat);
    input.classList.add('month-br-native');input.tabIndex=-1;wrap.append(text,picker);let typing=false,picking=false;

    function sync(force=false){
      if(!typing&&(force||input.dataset.monthIncomplete!=='true')){const value=valueProperty.get.call(input),match=(monthOnly?/^(\d{4})-(\d{2})$/:/^(\d{4})-(\d{2})-(\d{2})$/).exec(value);text.value=match?(monthOnly?match[2]+'/'+match[1]:match[3]+'/'+match[2]+'/'+match[1]):'';delete input.dataset.monthIncomplete;text.setCustomValidity(value&&!input.validity.valid?'Confira a data informada.':'');}
      if(monthOnly&&!typing&&document.activeElement!==text&&input.value&&input.dataset.monthIncomplete!=='true'){
        const [year,month]=input.value.split('-');
        text.value=monthLabel(year,month,text);
      }
      text.disabled=input.disabled;text.required=input.required;text.readOnly=input.readOnly;text.setAttribute('aria-invalid',input.getAttribute('aria-invalid')||'false');if(input.getAttribute('aria-describedby'))text.setAttribute('aria-describedby',input.getAttribute('aria-describedby'));picker.disabled=input.disabled||input.readOnly;
    }
    Object.defineProperty(input,'value',{configurable:true,get(){return valueProperty.get.call(this);},set(value){valueProperty.set.call(this,value);sync(true);}});
    input.focus=options=>text.focus(options);input.addEventListener('focus',()=>{if(!picking)text.focus({preventScroll:true});});
    if(!monthOnly)text.addEventListener('blur',()=>sync());
    if(monthOnly){
      text.addEventListener('focus',()=>sync());
      text.addEventListener('blur',()=>sync());
      new ResizeObserver(()=>{if(document.activeElement!==text)sync();}).observe(wrap);
      document.fonts?.ready.then(()=>{if(document.activeElement!==text)sync();});
    }
    text.addEventListener('beforeinput',event=>{
      if(event.inputType!=='insertText'||!/^\d+$/.test(event.data||'')||text.readOnly||text.disabled)return;
      const limit=monthOnly?6:8,digits=text.value.replace(/\D/g,''),start=text.selectionStart,end=text.selectionEnd;
      if(monthOnly&&start!==end)return;
      if(digits.length!==limit||(start===0&&end===text.value.length))return;
      const offset=text.value.slice(0,start).replace(/\D/g,'').length;
      if(offset>=limit)return;
      event.preventDefault();const incoming=event.data.slice(0,limit-offset);
      text.value=digits.slice(0,offset)+incoming+digits.slice(offset+incoming.length);
      text.setSelectionRange(offset+incoming.length,offset+incoming.length);
      text.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:'insertReplacementText',data:incoming}));
    });
    text.addEventListener('input',event=>{
      event.stopPropagation();const before=text.value.slice(0,text.selectionStart??text.value.length).replace(/\D/g,'').length,digits=text.value.replace(/\D/g,'').slice(0,monthOnly?6:8);
      text.value=digits.slice(0,2)+(digits.length>2?'/'+digits.slice(2,monthOnly?6:4):'')+(!monthOnly&&digits.length>4?'/'+digits.slice(4):'');const caret=Math.min(text.value.length,before+(before>2?1:0)+(!monthOnly&&before>4?1:0));text.setSelectionRange(caret,caret);
      const match=(monthOnly?/^(0[1-9]|1[0-2])\/(\d{2}|\d{4})$/:/^(\d{2})\/(\d{2})\/(\d{2}|\d{4})$/).exec(text.value);
      const enteredYear=match?.[monthOnly?2:3]??'';
      const year=enteredYear.length===2?'20'+enteredYear:enteredYear;
      typing=true;
      input.value=match&&Number(year)>0?(monthOnly?year+'-'+match[1]:year+'-'+match[2]+'-'+match[1]):'';
      const incomplete=Boolean(text.value&&!valueProperty.get.call(input));
      input.dataset.monthIncomplete=String(incomplete);
      text.setCustomValidity(incomplete?'Informe uma data válida como '+acceptedFormat+'.':input.validity.valid?'':'Confira a data informada.');
      input.dispatchEvent(new Event('input',{bubbles:true}));
      typing=false;
    });
    text.addEventListener('change',event=>{event.stopPropagation();if(input.dataset.monthIncomplete!=='true')input.dispatchEvent(new Event('change',{bubbles:true}));});
    input.addEventListener('input',()=>{if(!typing)sync(true);});input.addEventListener('change',()=>sync(true));
    input.addEventListener('invalid',event=>{event.preventDefault();text.setCustomValidity('Confira a data informada.');text.reportValidity();});
    const importInvoice=['import-invoice-month','correction-mes_fatura'].includes(input.id);
    if(monthOnly&&typeof wrap.showPopover==='function'){
      const panel=document.createElement('span');
      panel.id=input.id?input.id+'-picker':'month-calendar-'+(++datePickerId);
      panel.className='invoice-month-picker';
      panel.setAttribute('popover','auto');
      const pickerLabel=importInvoice||['card-edit-invoice-month','purchase-invoice-month'].includes(input.id)?'Escolher mês e ano da fatura':'Escolher mês e ano';
      panel.setAttribute('role','dialog');
      panel.setAttribute('aria-label',pickerLabel);
      panel.innerHTML='<span class="month-year-bar"><button type="button" aria-label="Ano anterior">‹</button><strong class="picker-year" aria-live="polite"></strong><button type="button" aria-label="Próximo ano">›</button></span><span class="picker-months" role="group" aria-label="Meses"></span>';
      const [previous,next]=panel.querySelectorAll('button');
      const yearLabel=panel.querySelector('.picker-year'),grid=panel.querySelector('.picker-months');
      let year,watch;
      const place=()=>placeCalendar(wrap,panel);
      const minimum=()=>input.min?Number(input.min.slice(0,4)):1900;
      const maximum=()=>input.max?Number(input.max.slice(0,4)):9998;
      const monthValue=index=>String(year).padStart(4,'0')+'-'+String(index+1).padStart(2,'0');
      const allowed=value=>value===''||(!input.min||value>=input.min)&&(!input.max||value<=input.max);
      function choose(value){
        if(input.disabled||input.readOnly||!allowed(value))return;
        input.value=value;
        input.dispatchEvent(new Event('input',{bubbles:true}));
        input.dispatchEvent(new Event('change',{bubbles:true}));
        if(panel.matches(':popover-open'))panel.hidePopover();
        picker.focus({preventScroll:true});
      }
      for(const [index,name] of months.entries()){
        const button=document.createElement('button');
        button.type='button';button.textContent=name.slice(0,3).toLowerCase();
        button.setAttribute('aria-label',name);
        button.onclick=()=>choose(monthValue(index));
        grid.append(button);
      }
      if(importInvoice){
        const actions=document.createElement('span');actions.className='invoice-month-picker-actions';
        for(const [label,action] of [['Limpar',()=>choose('')],['Este mês',()=>choose(currentFinanceDay().slice(0,7))]]){
          const button=document.createElement('button');button.type='button';button.textContent=label;button.onclick=action;
          if(label!=='Limpar')button.dataset.currentMonth='';
          actions.append(button);
        }
        panel.append(actions);
      }
      function render(){
        yearLabel.textContent=year;previous.disabled=year<=minimum();next.disabled=year>=maximum();
        const today=panel.querySelector('[data-current-month]');
        if(today)today.disabled=!allowed(currentFinanceDay().slice(0,7));
        for(const [i,button] of [...grid.children].entries()){
          const value=monthValue(i);
          button.disabled=!allowed(value);
          button.setAttribute('aria-pressed',String(value===input.value));
        }
      }
      previous.onclick=()=>{if(year>minimum()){year--;render();}};
      next.onclick=()=>{if(year<maximum()){year++;render();}};
      grid.addEventListener('keydown',event=>{
        const offset={ArrowLeft:-1,ArrowRight:1,ArrowUp:-4,ArrowDown:4}[event.key];
        const buttons=[...grid.children],i=buttons.indexOf(event.target);
        if(offset===undefined||i<0)return;
        event.preventDefault();
        const target=buttons[i+offset];if(target&&!target.disabled)target.focus();
      });
      picker.title=pickerLabel;picker.setAttribute('aria-label',pickerLabel);
      picker.setAttribute('aria-haspopup','dialog');picker.setAttribute('aria-controls',panel.id);
      picker.setAttribute('aria-expanded','false');
      panel.addEventListener('toggle',event=>{
        const open=event.newState==='open';picker.setAttribute('aria-expanded',String(open));watch?.abort();
        if(!open)return;
        watch=new AbortController();const signal=watch.signal;
        window.addEventListener('resize',place,{signal});
        window.addEventListener('scroll',place,{capture:true,passive:true,signal});
        window.visualViewport?.addEventListener('resize',place,{signal});
        window.visualViewport?.addEventListener('scroll',place,{signal});
      });
      wrap.append(panel);
      picker.onclick=()=>{
        if(panel.matches(':popover-open')){panel.hidePopover();return;}
        year=Math.min(maximum(),Math.max(minimum(),Number((input.value||currentFinanceDay()).slice(0,4))));
        render();panel.showPopover();place();
        (grid.querySelector('[aria-pressed=true]:not(:disabled)')||grid.querySelector('button:not(:disabled)'))?.focus({preventScroll:true});
      };
    }else if(!monthOnly&&typeof wrap.showPopover==='function'){
      bindDayPicker(input,wrap,picker);
    }else{
      text.addEventListener('keydown',event=>{if((event.altKey&&event.key==='ArrowDown')||event.key==='F4'){event.preventDefault();picker.click();}});picker.addEventListener('click',()=>{picking=true;try{if(typeof input.showPicker==='function')input.showPicker();else text.focus();}catch{ text.focus(); }finally{setTimeout(()=>{picking=false;},0);}});
    }
    input.form?.addEventListener('reset',()=>setTimeout(()=>sync(true),0));sync();new MutationObserver(()=>sync()).observe(input,{attributes:true,attributeFilter:['disabled','required','readonly','min','max','value','aria-invalid','aria-describedby']});
  }
  const selector=['input[type=month]','input[type=date]',...[...importDates].map(id=>'input#'+id)].join(',');
  function scan(node){if(node.nodeType!==1)return;if(node.matches(selector))bind(node);for(const input of node.querySelectorAll(selector))bind(input);}
  scan(document.body);new MutationObserver(changes=>{for(const change of changes)for(const node of change.addedNodes)scan(node);}).observe(document.body,{childList:true,subtree:true});
})();
