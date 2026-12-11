 // 08/12/2026: Editar nota em pop-up, no mesmo formato da conferência da importação.
 // Abre sobre o Extrato (Abrir no investimento) ou no detalhe da nota; ao salvar, atualiza nota, carteira e Extrato.
 // r22: todos os valores editáveis (operações, pregão, liquidação, conta, IRRF, líquido e opções), com recálculo e diferença.
 async function openNoteEdit(noteId,after){
   const scope=workspace, base='/api/workspaces/'+scope+'/';
   const node=(tag,text,cls)=>{const item=document.createElement(tag);if(text!==undefined&&text!==null)item.textContent=text;if(cls)item.className=cls;return item;};
   const cash=(cents,target)=>{const item=target||node('dd');signed(cents,item);return item;};
   const centsText=cents=>(cents<0?'-':'')+(Math.abs(cents)/100).toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2});
   const toCents=text=>{const clean=String(text||'').replace(/R\$|\s/g,'').replace(/\./g,'').replace(',','.');if(!/^-?\d+(\.\d{0,2})?$/.test(clean))return null;return Math.round(Number(clean)*100);};
   const priceText=value=>value==null?'':String(value).replace('.',',');
   const toPrice=text=>{const clean=String(text||'').replace(/\s/g,'').replace(/\./g,'').replace(',','.');return /^\d{1,12}(\.\d{1,8})?$/.test(clean)?clean:null;};
   const modal=node('dialog',null,'note-edit-dialog');modal.setAttribute('aria-labelledby','note-edit-title');
   const head=node('div',null,'note-edit-head'),title=node('h2','Editar nota');title.id='note-edit-title';
   const close=node('button','×','icon');close.type='button';close.setAttribute('aria-label','Fechar edição da nota');close.onclick=()=>modal.close();
   head.append(title,close);
   const form=node('form'),body=node('div',null,'note-edit-layout'),message=node('p',null,'note-edit-message');
   form.noValidate=true;message.setAttribute('role','status');
   const buttons=node('div',null,'note-edit-actions'),cancel=node('button','Cancelar'),submit=node('button','Salvar alterações','primary');
   cancel.type='button';submit.type='submit';submit.disabled=true;cancel.onclick=()=>modal.close();
   buttons.append(cancel,submit);form.append(body,message,buttons);modal.append(head,form);
   document.body.append(modal);modal.addEventListener('close',()=>modal.remove(),{once:true});modal.showModal();
   const active=()=>modal.open&&scope===workspace;
   let note;
   message.textContent='Carregando a nota…';
   try{note=await api(base+'investment-note-edit-preview',{note:String(noteId)});if(!active())return;}
   catch(error){if(active())message.textContent=error.message;return;}
   message.textContent='';
   title.textContent='Editar nota · '+note.broker+' '+note.number;
   const summary=node('aside',null,'note-edit-summary'),cards=node('div',null,'note-edit-trades');
   summary.append(node('h3',note.broker+' · Nota '+note.number));
   const facts=node('dl',null,'note-edit-facts');
   const fact=(label,value,list=facts)=>{const box=node('div');box.append(node('dt',label),value instanceof Node?value:node('dd',value));list.append(box);return box;};
   const field=(input,label,list)=>{const box=node('dd');box.append(input);input.setAttribute('aria-label',label);fact(label,box,list);return input;};
   const textInput=(name,value,mode='decimal')=>{const input=node('input');input.type='text';input.name=name;input.value=value;input.inputMode=mode;input.autocomplete='off';return input;};
   const priceInput=(name,value)=>{const input=textInput(name,value);input.setAttribute('data-investment-decimal','');return input;};
   const dateInput=(name,value)=>{const input=node('input');input.type='date';input.name=name;input.value=value;input.required=true;return input;};
   const tradeDay=field(dateInput('trading_day',note.trading_day),'Pregão');
   const settle=field(dateInput('settlement_day',note.settlement_day),'Liquidação');
   const account=node('select');account.name='account_id';
   for(const item of note.accounts||[])account.add(new Option(item.name,item.id));
   if(![...account.options].some(option=>Number(option.value)===note.account_id))account.add(new Option(note.account,note.account_id));
   account.value=String(note.account_id);field(account,'Conta da nota');
   const grossOut=fact('Compras e vendas',node('dd')).lastChild,feesOut=fact('Custos da nota',node('dd')).lastChild;
   const irrfInput=field(textInput('withholding',centsText(note.withholding_cents)),'IRRF da nota');
   const netInput=textInput('net',centsText(note.net_cents));
   // O líquido pode ser negativo (débito): máscara de valor com sinal, como na nota manual.
   if(typeof MoneyInput!=='undefined'&&typeof moneyInputs!=='undefined'){moneyInputs.add(netInput);netInput.placeholder='0,00';MoneyInput.attach(netInput,true);}
   field(netInput,'Líquido da nota');
   const calcOut=fact('Líquido calculado',node('dd')).lastChild,diffOut=fact('Diferença',node('dd')).lastChild;
   summary.append(facts);
   const fees=Object.entries(note.fees||{});
   if(fees.length){
     const details=node('details'),list=node('dl',null,'note-edit-facts');details.append(node('summary','Taxas e despesas (lidas na importação)'),list);
     for(const [name,cents] of fees){const box=node('div');box.append(node('dt',name),cash(-cents));list.append(box);}
     summary.append(details);
   }
   const rate=node('select');rate.name='method';
   rate.add(new Option('Por ordem de compra ou venda','orders'));rate.add(new Option('Proporcional ao valor bruto','value'));
   rate.value=note.method;rate.disabled=!note.can_rate;
   const rateLabel=node('label','Distribuir outros custos');rateLabel.append(rate);summary.append(rateLabel);
   if(!note.can_rate)summary.append(node('small','A distribuição automática só vale para notas com outros custos e mais de um ativo, fora de day trade e BM&F. Os custos de cada operação podem ser editados ao lado.','note-edit-hint'));
   const choice=(legend,name,value)=>{
     const set=node('fieldset',null,'note-binary');set.append(node('legend',legend));
     for(const [label,option] of [['Sim','yes'],['Não','no']]){
       const item=node('label'),radio=node('input');radio.type='radio';radio.name=name;radio.value=option;
       radio.checked=value===(option==='yes');item.append(radio,document.createTextNode(' '+label));set.append(item);
     }
     summary.append(set);return set;
   };
   const deductSet=choice('Descontar IRRF do líquido?','note-edit-deduct',note.can_deduct?note.deduct:false);
   if(!note.can_deduct){for(const input of deductSet.querySelectorAll('input'))input.disabled=true;summary.append(node('small','Nota sem leitura de importação: o IRRF não é descontado do líquido.','note-edit-hint'));}
   const postSet=choice('Criar lançamento do IRRF na conta?','note-edit-post',note.post_irrf);
   const postHint=node('small','','note-edit-hint');summary.append(postHint);
   if(note.irrf_external)summary.append(node('small','O IRRF está vinculado a um débito já existente no Extrato. Escolher Não desfaz o vínculo e exclui esse débito.','note-edit-hint'));
   const rows=note.trades.map((t,index)=>{
     const card=node('article',null,'note-edit-trade');
     const top=node('div',null,'note-edit-trade-head');
     const symbol=(t.instrument&&t.instrument.ticker)||'';
     top.append(node('strong',symbol||t.security),node('span',t.side==='V'?'Venda':'Compra','note-edit-side'));
     card.append(top);
     if(symbol&&t.security)card.append(node('small',t.security));
     const list=node('dl',null,'note-edit-facts');
     const row={t,index};
     if(symbol)row.ticker=field(textInput('ticker-'+index,symbol,'text'),'Ticker',list);
     row.quantity=field(textInput('quantity-'+index,t.quantity==null?'':String(t.quantity),'numeric'),'Quantidade',list);
     if(t.day_trade_quantity){row.quantity.readOnly=true;row.quantity.title='Quantidade de day trade: exclua e importe a nota de novo para mudar.';}
     row.price=field(priceInput('price-'+index,priceText(t.unit_price??(t.quantity?(t.gross_cents/100/Number(t.quantity)).toFixed(2):''))),'Preço',list);
     row.gross=field(textInput('gross-'+index,centsText(t.gross_cents)),'Valor bruto',list);
     const split=t.b3_cents!=null||t.other_cents!=null;
     if(split){row.b3=field(textInput('b3-'+index,centsText(t.b3_cents||0)),'Taxas B3',list);row.other=field(textInput('other-'+index,centsText(t.other_cents||0)),'Outros custos',list);}
     else row.fee=field(textInput('fee-'+index,centsText(t.fee_cents||0)),'Custos',list);
     const recalc=()=>{const quantity=Number(row.quantity.value),price=toPrice(row.price.value);if(Number.isInteger(quantity)&&quantity>0&&price!==null)row.gross.value=centsText(Math.round(quantity*Number(price)*100));};
     row.quantity.addEventListener('input',recalc);row.price.addEventListener('input',recalc);
     card.append(list);cards.append(card);return row;
   });
   body.append(summary,cards);
   let requestKey='',commandText='',balanceToken='',saving=false;
   const radio=name=>({yes:true,no:false})[form.elements[name]?.value];
   function read(){
     const problems=[];
     const money=(input,label)=>{const cents=toCents(input.value);if(cents===null){problems.push(label);return 0;}return cents;};
     const items=rows.map(row=>{
       const quantity=Number(row.quantity.value),price=toPrice(row.price.value);
       if(!Number.isInteger(quantity)||quantity<=0)problems.push('quantidade');
       if(price===null)problems.push('preço');
       const item={quantity,unit_price:price??'',gross_cents:Math.abs(money(row.gross,'valor bruto'))};
       if(row.ticker)item.ticker=row.ticker.value.trim().toUpperCase();
       if(row.b3){item.b3_cents=Math.abs(money(row.b3,'taxas B3'));item.other_cents=Math.abs(money(row.other,'outros custos'));}
       else item.fee_cents=Math.abs(money(row.fee,'custos'));
       return item;
     });
     const values={trading_day:tradeDay.value,net_cents:money(netInput,'líquido'),withholding_cents:Math.abs(money(irrfInput,'IRRF')),account_id:Number(account.value)};
     const deduct=radio('note-edit-deduct');if(deduct!==undefined&&note.can_deduct)values.deduct=deduct;
     return {problems,items,values};
   }
   const command=({items,values})=>({note:note.note,revision:note.revision,settlement_day:settle.value,
     post_irrf:radio('note-edit-post')??note.post_irrf,method:rate.value,values:JSON.stringify(values),items});
   const original=JSON.stringify(command(read()));
   function totals({items,values}){
     const gross=items.reduce((sum,item,i)=>sum+(rows[i].t.side==='V'?1:-1)*item.gross_cents,0);
     const costs=items.reduce((sum,item)=>sum+(item.fee_cents??(item.b3_cents+item.other_cents)),0);
     const calculated=gross-costs-(values.deduct?values.withholding_cents:0);
     return {gross,costs,calculated,difference:values.net_cents-calculated};
   }
   function sync(){
     balanceToken='';
     const state=read(),sum=totals(state);
     cash(sum.gross,grossOut);cash(-sum.costs,feesOut);cash(sum.calculated,calcOut);cash(sum.difference,diffOut);
     const canPost=state.values.withholding_cents>0&&state.values.deduct!==true;
     for(const input of postSet.querySelectorAll('input'))input.disabled=!canPost&&!note.post_irrf;
     postHint.textContent=canPost?'':'Para lançar o IRRF na conta, informe o IRRF e marque Não em Descontar IRRF do líquido?.';
     settle.min=tradeDay.value;
     const changed=JSON.stringify(command(state))!==original;
     const invalid=state.problems.length||!settle.value||!tradeDay.value||settle.value<tradeDay.value;
     submit.disabled=saving||!changed||invalid;
     message.textContent=state.problems.length?'Confira: '+[...new Set(state.problems)].join(', ')+'.':
       settle.value&&tradeDay.value&&settle.value<tradeDay.value?'A liquidação precisa ser a partir do pregão.':
       changed?'Ao salvar, a nota, a carteira e os lançamentos da nota no Extrato são atualizados juntos.'+(sum.difference?' A diferença para o líquido informado fica registrada na nota.':''):
       'Altere os valores que precisar; o líquido calculado e a diferença se atualizam enquanto você digita.';
   }
   form.addEventListener('input',sync);form.addEventListener('change',sync);sync();
   form.onsubmit=async event=>{
     event.preventDefault();
     if(saving||!active()||submit.disabled)return;
     const payload=command(read());
     const serialized=JSON.stringify(payload);
     if(serialized!==commandText){commandText=serialized;requestKey=crypto.randomUUID();}
     saving=true;submit.disabled=cancel.disabled=true;
     try{
       await api(base+'investment-note-edit',{...payload,request_key:requestKey,...(balanceToken?{balance_confirmation:balanceToken}:{})});
       if(!active())return;
       modal.close();
       if(after)await after();
     }catch(error){if(active()){
       message.textContent=error.message;
       if(error.balanceConfirmation){balanceToken=error.balanceConfirmation;message.textContent+=' Clique em Salvar alterações novamente para confirmar.';}
     }}
     finally{if(active()){saving=false;cancel.disabled=false;submit.disabled=false;}}
   };
   (rows[0]?.quantity||netInput).focus();
 }
 window.terakronOpenNoteEdit=openNoteEdit;
