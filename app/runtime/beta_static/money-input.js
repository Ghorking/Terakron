/* Integer cents throughout: display is Brazilian, API amounts stay ungrouped. */
const MoneyInput={
 format(cents){if(!Number.isSafeInteger(cents))throw Error('Valor inválido.');const sign=cents<0?'-':'',digits=String(Math.abs(cents)).padStart(3,'0');return sign+digits.slice(0,-2).replace(/\B(?=(\d{3})+(?!\d))/g,'.')+','+digits.slice(-2)},
 cents(value){
  const text=String(value).trim();if(!text)return null;
  const br=/^-?(?:\d+|\d{1,3}(?:\.\d{3})+),\d{1,2}$/;
  const plain=/^-?\d+(?:\.\d{1,2})?$/;
  if(!br.test(text)&&!plain.test(text))throw Error('Informe um valor válido com até duas casas decimais.');
  const normalized=text.includes(',')?text.replaceAll('.','').replace(',','.'):text;
  const negative=normalized.startsWith('-'),[whole,fraction='']=normalized.replace('-','').split('.');
  const amount=Number(whole)*100+Number(fraction.padEnd(2,'0'));
  if(!Number.isSafeInteger(amount)||amount>99999999999)throw Error('Valor máximo: R$ 999.999.999,99.');
  return negative?-amount:amount;
 },
 canonical(value){const cents=this.cents(value);if(cents===null)return '';return (cents<0?'-':'')+Math.floor(Math.abs(cents)/100)+'.'+String(Math.abs(cents)%100).padStart(2,'0')},
 digits(value,negative=false){const text=value.replace(/\D/g,'');if(!text)return negative?'-':'';const cents=Number(text);if(!Number.isSafeInteger(cents)||cents>99999999999)throw Error('Valor máximo: R$ 999.999.999,99.');return this.format(negative?-cents:cents)},
 attach(input,allowNegative=false){
  let previous=input.value;
  const paint=()=>input.classList.toggle('negative',input.value.startsWith('-'));
  const update=(text,caret)=>{input.value=text;previous=text;input.setCustomValidity('');paint();if(caret!==undefined)input.setSelectionRange(caret,caret)};
  const normalize=()=>{if(!input.value){update('');return}try{update(this.format(this.cents(input.value)))}catch(error){input.setCustomValidity(error.message)}};
  input.addEventListener('input',()=>{
   const raw=input.value,position=input.selectionStart??raw.length,after=raw.slice(position).replace(/\D/g,'').length;
   if(/[^\d.,\s-]/.test(raw)||(!allowNegative&&raw.includes('-'))){input.value=previous;input.setCustomValidity('Use somente números'+(allowNegative?' e sinal negativo.':'.'));paint();return}
   try{const formatted=this.digits(raw,allowNegative&&raw.includes('-'));let cursor=formatted.length,left=after;while(cursor>0&&left){cursor--;if(/\d/.test(formatted[cursor]))left--}update(formatted,cursor)}catch(error){input.value=previous;input.setCustomValidity(error.message);paint()}
  });
  input.addEventListener('beforeinput',event=>{
   if(!['deleteContentBackward','deleteContentForward'].includes(event.inputType)||input.selectionStart!==input.selectionEnd)return;
   const at=input.selectionStart;let target=event.inputType==='deleteContentBackward'?at-1:at,step=event.inputType==='deleteContentBackward'?-1:1;
   while(target>=0&&target<input.value.length&&!/\d/.test(input.value[target]))target+=step;
   if(target<0||target>=input.value.length)return;
   event.preventDefault();const value=input.value.slice(0,target)+input.value.slice(target+1),after=value.slice(target).replace(/\D/g,'').length;
   try{const formatted=this.digits(value,allowNegative&&value.includes('-'));let cursor=formatted.length,left=after;while(cursor>0&&left){cursor--;if(/\d/.test(formatted[cursor]))left--}update(formatted,cursor);input.dispatchEvent(new Event('change',{bubbles:true}))}catch(error){input.setCustomValidity(error.message)}
  });
  input.addEventListener('paste',event=>{
   const text=event.clipboardData?.getData('text').trim().replace(/^−/,'-');if(!text)return;
   if(!/^-?(?:R\$\s*)?[\d.,]+$/.test(text)||(!allowNegative&&text.includes('-'))){event.preventDefault();input.setCustomValidity('Cole um valor numérico válido.');return}
   event.preventDefault();try{
    const clean=text.replace(/^(-?)R\$\s*/,'$1');let formatted;
    const integer=/^-?\d+$/.test(clean);
    if(integer&&!text.includes('R$'))formatted=this.digits(clean,allowNegative&&clean.startsWith('-'));
    else if(/^-?\d{1,3}(?:\.\d{3})+$/.test(clean))formatted=this.format(this.cents(clean.replaceAll('.','')));
    else formatted=this.format(this.cents(clean));
    const start=input.selectionStart,end=input.selectionEnd;
    if(start===0&&end===input.value.length||input.value==='')update(formatted);
    else update(this.digits(input.value.slice(0,start)+clean.replace(/\D/g,'')+input.value.slice(end),allowNegative&&(input.value.startsWith('-')||formatted.startsWith('-'))));
    input.dispatchEvent(new Event('change',{bubbles:true}));
   }catch(error){input.setCustomValidity(error.message)}
  });
  input.addEventListener('blur',normalize);input.addEventListener('focus',()=>{previous=input.value;input.setCustomValidity('')});
  input.closest('form')?.addEventListener('reset',()=>queueMicrotask(()=>{previous=input.value;input.setCustomValidity('');paint()}));
  new MutationObserver(()=>{if(input.closest('dialog')?.open)normalize()}).observe(input.closest('dialog')||input,{attributes:true,attributeFilter:['open']});
  normalize();return normalize;
 }
};
if(typeof module!=='undefined')module.exports=MoneyInput;
