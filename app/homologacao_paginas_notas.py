"""Adapta somente as páginas de notas do candidato em comparação na 50941."""
from pathlib import Path
import json
import re

PARTS = Path(__file__).resolve().parent / 'outputs' / 'layouts-notas'
LOCAL_REVISION = json.loads(Path(__file__).with_name('manifesto.json').read_text(encoding='utf-8-sig'))['revision']

def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError('O candidato mudou no ponto de integração das notas: ' + old[:60])
    return text.replace(old, new)

def apply_pages(home, assets):
    html = home.decode('utf8')
    for field, title, accessible in (
        ('month', 'Mês', 'Mês do extrato'),
        ('budget-month', 'Mês', 'Mês do orçamento'),
        ('card-invoice-month', 'Mês da fatura', 'Mês da fatura'),
    ):
        html = html.replace(f'<label for="{field}">{title}</label>', '')
        html = re.sub(
            rf'<input\b(?=[^>]*\bid="{field}")',
            f'<input aria-label="{accessible}"',
            html,
        )
    html = html.replace(
        '<label>Mês <input type="month" id="portfolio-balance-month" required></label>',
        '<input type="month" id="portfolio-balance-month" aria-label="Mês do balanço" required>',
    )
    pages = []
    for identifier, title in [('portfolio-note','← Investimentos'), ('note-history','← Investimentos'), ('note-detail','← Histórico'), ('portfolio-balance','← Investimentos'), ('portfolio-valuation','← Investimentos'), ('invest-dialog','← Investimentos')]:
        match = re.search(r'<dialog id="' + identifier + r'"[^>]*>.*?</dialog>', html, re.S)
        if not match:
            raise ValueError('Página de notas ausente: ' + identifier)
        old = match.group()
        html = replace_once(html, old, '')
        part = old.replace('<dialog ', '<section hidden ').replace('</dialog>', '</section>').replace('class="portfolio-report"', 'class="note-site-page"')
        part = re.sub(r'<button[^>]*data-close="[^"]+"[^>]*>×</button>', '<button type="button" data-note-back>'+title+'</button>', part)
        if identifier == 'invest-dialog':
            part = part.replace('id="invest-close">×</button>', 'id="invest-close">← Investimentos</button>')
        part = part.replace('<form method="dialog" class="actions">','<div class="actions">').replace('<button class="primary">Fechar</button></form>', '<button type="button" data-note-back>'+title+'</button></div>')
        part = part.replace('<h2 ', '<h2 tabindex="-1" ',1)
        pages.append(part)
    anchor = '<div class="row statement-header"><h2 id="portfolio-title"'
    html = replace_once(html, anchor, '<div id="investment-note-home">'+anchor)
    marker = '</section>\n      <section id="budget-view"'
    html = replace_once(html,marker,'</div>'+''.join(pages)+marker)
    html = re.sub(r'<label id="note-ir-label">.*?</select></label>', '''<fieldset id="note-ir-label" class="note-binary"><legend>Descontar IRRF do líquido?</legend><label><input type="radio" name="note-ir" value="yes"> Sim</label><label><input type="radio" name="note-ir" value="no"> Não</label></fieldset>''', html)
    html = replace_once(html,'<div class="portfolio-note-layout">','<nav id="note-live-batch" aria-label="Notas do PDF"></nav><div class="note-live-values" id="note-live-values"></div><div class="portfolio-note-layout">')
    html = replace_once(html, '<div id="note-difference" role="status" tabindex="-1"></div>', '''<div id="note-difference" role="status" tabindex="-1"></div>
        <div id="note-adjustment" hidden><label>Despesa para ajustar a diferença <select id="note-adjust-fee"></select></label>
        <label class="note-check"><input type="checkbox" id="note-remember-fee"> Lembrar esta escolha</label><p id="note-adjust-effect"></p></div>
        <fieldset class="note-binary" id="note-post-irrf" hidden><legend>Criar lançamento do IRRF na conta?</legend><label><input type="radio" name="note-post" value="yes"> Sim</label><label><input type="radio" name="note-post" value="no"> Não</label></fieldset>''')
    post, = re.findall(r'<fieldset[^>]+id="note-post-irrf"[^>]*>.*?</fieldset>',html,re.S)
    deduct, = re.findall(r'<fieldset[^>]+id="note-ir-label"[^>]*>.*?</fieldset>',html,re.S)
    html = replace_once(html,post,'')
    html = replace_once(html,deduct,'<div class="note-tax-control">'+deduct+post+'</div>')
    html = replace_once(html, '<section id="note-receipt" aria-live="polite" hidden></section>', '')
    html = replace_once(html, '<button class="primary" id="portfolio-note-confirm"', '<button id="note-other-account-open" type="button" hidden>Importar em outra conta</button><button class="primary" id="portfolio-note-confirm"')
    html = replace_once(html, '<dialog id="note-password-dialog"', '''<dialog id="note-result-dialog" aria-labelledby="note-result-title">
      <div class="note-result-heading"><h2 id="note-result-title">Resultado do lote</h2><button type="button" aria-label="Fechar resumo" autofocus>×</button></div>
      <div id="note-result-body"></div><footer><button type="button">Fechar</button></footer></dialog>
      <dialog id="note-other-account-dialog" aria-labelledby="note-other-account-title"><h2 id="note-other-account-title">Importar também em outra conta?</h2><p id="note-other-account-message"></p><p>Essa confirmação criará uma nota e um lançamento separados na conta escolhida.</p><div class="actions"><button type="button" id="note-other-account-cancel">Cancelar</button><button type="button" id="note-other-account-yes" class="primary">Sim, continuar</button></div></dialog>
      <dialog id="note-password-dialog"''')
    html = replace_once(html, '<label class="check"><input type="checkbox" id="note-remember">', '<label class="note-check"><input type="checkbox" id="note-remember">')
    html = replace_once(html, '<p id="portfolio-note-status" role="status"></p>', '')
    html = replace_once(html, '<label id="portfolio-note-select-label" hidden>', '<div id="note-selection-fields"><label id="portfolio-note-select-label" hidden>')
    html = replace_once(html, '<select id="portfolio-note-select"></select></label>', '<select id="portfolio-note-select"></select></label><div id="bmf-settlement-container"></div></div>')
    html = replace_once(html, '<div class="note-actions-block">', '<div id="bmf-irrf-warning" hidden></div><div class="note-actions-block">')
    notices = '<p id="note-registered" role="status"></p><p id="note-action-status" role="status"></p>'
    html = replace_once(html, '<dl id="portfolio-note-facts">', '<div class="note-summary-values"><dl id="portfolio-note-facts">')
    html = replace_once(html, '<dl id="portfolio-note-totals"></dl>', '<dl id="portfolio-note-totals"></dl></div>')
    html = replace_once(html, notices + '</div>', '</div><div class="note-action-notices">' + notices + '</div><div class="note-secondary-actions"></div>')
    html = replace_once(html, '<section id="portfolio-note-preview"', '<p id="portfolio-note-status" role="status"></p><section id="portfolio-note-preview"')
    mime, raw = assets['/beta.js']
    js = raw.decode('utf8').replace('\r\n', '\n')
    js = replace_once(js, ' function resetNoteDetails(){\n   noteDraft=null;', " function resetNoteDetails(){\n   noteDraft=null;\n   byId('note-other-account-open').hidden=true;")
    js = replace_once(js, '   if(result.savedMessage||previous){', "   if(result.savedMessage||previous){\n     if(previous==='other_account')byId('note-other-account-open').hidden=false;")
    js = replace_once(js, 'if(!n||n.duplicateOf||n.previous_note||n.savedMessage)return;', "if(!n||n.duplicateOf||(n.previous_note&&!(n.previous_note.match==='other_account'&&change.confirm_other_account===true))||n.savedMessage)return;")
    js = replace_once(js, ' noteAiConfirm.onchange=()=>updateConference({confirm_ai_reading:noteAiConfirm.checked});', ''' const otherDialog=byId('note-other-account-dialog');
 byId('note-other-account-open').onclick=()=>{
   const n=noteBatch?.notes[noteSelector.selectedIndex];if(n?.previous_note?.match!=='other_account')return;
   const origin=n.previous_note.account_name||'outra conta';const destination=noteAccount.selectedOptions[0]?.textContent||'a conta selecionada';
   byId('note-other-account-message').textContent='A nota '+n.number+' já está em '+origin+'. Deseja importá-la também em '+destination+'?';otherDialog.showModal();
 };
 byId('note-other-account-cancel').onclick=()=>otherDialog.close();
 byId('note-other-account-yes').onclick=()=>{otherDialog.close();updateConference({confirm_other_account:true})};
 noteAiConfirm.onchange=()=>updateConference({confirm_ai_reading:noteAiConfirm.checked});''')
    js = replace_once(js, '       noteStatus.textContent=error.message;noteConfirm.disabled=false;', '''       if(error.message.includes('Esta nota já foi confirmada em outra conta de investimento.')){
         selected.previous_note={match:'other_account'};noteDraft=null;noteConfirm.disabled=true;
         noteConfirm.textContent='Nota já importada';
         noteStatus.textContent='Esta nota já foi importada em outra conta de investimento. Confira a conta selecionada ou clique em Pular nota para continuar o lote.';
       }else{noteStatus.textContent=error.message;noteConfirm.disabled=false;}''')
    js = (PARTS/'graficos.js').read_text('utf8') + '\n' + js
    js = replace_once(js, ' async function portfolioHome(records,base,latest){', (PARTS/'investimentos.js').read_text('utf8')+'\n'+(PARTS/'ativo.js').read_text('utf8')+'\n async function portfolioHome(records,base,latest){')
    js = replace_once(js, '   workspaceLayout.append(side,content);content.append(filters,body);hub.append(workspaceLayout);', '   workspaceLayout.append(content);content.append(filters,body);setupInvestmentMenu(side,workspaceLayout,hub,content,manage);')
    js = replace_once(js, 'balanceDialog.showModal();showBalance();', "openNotePage('portfolio-balance');showBalance();")
    js = js.replace('balanceDialog.open', "!balanceDialog.hidden")
    js = replace_once(js, "     message.textContent=issues.join(' · ');", """     message.replaceChildren();
     if(issues.length){
       const detail=document.createElement('details');detail.className='investment-balance-missing';
       const summary=document.createElement('summary');summary.textContent=issues.length+' informação(ões) pendente(s) para o patrimônio líquido';detail.append(summary);
       const list=document.createElement('ul');for(const issue of issues){const item=document.createElement('li');item.textContent=issue;list.append(item)}detail.append(list);message.append(detail);
     }""")
    js = replace_once(js, 'valuationStart.replaceChildren();valuationEnd.replaceChildren();valuation.showModal();loadValuation();', "valuationStart.replaceChildren();valuationEnd.replaceChildren();openNotePage('portfolio-valuation');loadValuation();")
    js = js.replace('!valuation.open', 'valuation.hidden').replace('&&valuation.open', '&&!valuation.hidden')
    js = replace_once(js, '[detailDialog,historyDialog,valuation,noteDialog,settleDialog,balanceDialog,dialog,wizard].forEach(panel=>panel.close());', "[detailDialog,historyDialog,valuation,noteDialog,settleDialog,balanceDialog,dialog,wizard].forEach(panel=>{if(typeof panel.close==='function')panel.close();else panel.hidden=true});")
    js = replace_once(js, "   let activeTab='Visão geral';", "   let activeTab='Visão geral';let positionView='list';")
    js = replace_once(js, "     const showMarket=activeTab==='Carteira'||activeTab==='Visão geral';", "     const showMarket=['Carteira','Visão geral','Histórico de operações'].includes(activeTab);")
    js = replace_once(js, "A XP marcou mais contratos ou unidades de um lado. Confira a divisão sugerida pela ordem das execuções.", "Há mais unidades de um lado e preços diferentes. A divisão usa a ordem impressa; confira se corresponde à ordem real das execuções.")
    js = replace_once(js, "['IRRF projetado no PDF',-n.bmf_projected_irrf_cents]", "[n.bmf_irrf_inferred?'IRRF sugerido pela diferença':'IRRF projetado no PDF',-n.bmf_projected_irrf_cents]")
    js = replace_once(js, "   noteConfirm.disabled=!n.settlement_day;\n   noteStatus.textContent=n.settlement_day?'Líquido conferido. Nota pronta para importar.':'Informe a data de liquidação que consta no Extrato da corretora.';", """   if(n.bmf_irrf_inferred){
     const warning=byId('bmf-irrf-warning');
     const printed=money.format(n.bmf_printed_irrf_cents/100),difference=money.format(n.bmf_projected_irrf_cents/100);
     const summary=elNote('p');summary.id='bmf-irrf-explanation';
     summary.append(elNote('strong','Diferença de '+difference+'.'),document.createTextNode(
       ' Depois das taxas, o líquido impresso ficou '+difference+' abaixo do calculado. A leitura do PDF mostra '+printed+
       ' no campo de IRRF day trade. Confira no original da corretora se os '+difference+' aparecem como IRRF.'));
     const question=elNote('label');question.className='bmf-inference-check';
     const check=elNote('input');check.type='checkbox';check.checked=!!n.review.choices.confirm_bmf_irrf;check.disabled=!!(n.previous_note||n.savedMessage);
     check.setAttribute('aria-describedby',summary.id);
     check.onchange=()=>updateConference({confirm_bmf_irrf:check.checked});
     question.append(check,elNote('span','Conferi no PDF original que os '+difference+' são de IRRF day trade.'));
     warning.replaceChildren(summary,question);warning.hidden=false;
   }
   noteConfirm.disabled=!n.settlement_day||Boolean(n.bmf_irrf_inferred&&!n.review.choices.confirm_bmf_irrf);
   noteStatus.textContent=n.bmf_irrf_inferred&&!n.review.choices.confirm_bmf_irrf?'Confira a diferença antes de importar.':n.settlement_day?'Líquido conferido. Nota pronta para importar.':'Informe a data de liquidação que consta no Extrato da corretora.';""")
    js = replace_once(js, "       const sections={'Índices':'indices','Proventos':'proventos','Imposto de renda':'ir','Automações':'automacoes'};", """       const countLoaded=r.portfolios.length;
       const loadedSummary=byId('portfolio-summary');
       loadedSummary.textContent=countLoaded===0?'Nenhuma conta com posições ou carteira cadastrada.':countLoaded===1?'1 conta de investimento':countLoaded+' contas de investimento';
       if(countLoaded)loadedSummary.textContent+=' · '+records.active_asset_count+' ativos cadastrados';
       const sections={'Índices':'indices','Proventos':'proventos','Imposto de renda':'ir','Automações':'automacoes'};""")
    js = replace_once(js, """       function metric(label,value,negative=false){
         const card=element('section');card.className='panel';const amount=element('strong',value);
         if(negative)amount.className='negative';card.append(element('small',label),amount);metrics.append(card);
       }""", """       function metric(label,value,negative=false,hint=''){
         const card=element('section');card.className='panel';const amount=element('strong',value);
         if(negative)amount.className='negative';
         if(hint && value===money.format(0))amount.classList.add('investment-result-unknown');
         if(hint){const mark=element('span',' *');mark.className='investment-result-hint';mark.tabIndex=0;mark.dataset.tooltip=hint;mark.setAttribute('aria-label',hint);amount.append(mark)}
         card.append(element('small',label),amount);metrics.append(card);
       }""")
    js = replace_once(js, """       const gain=amount!=null&&cost!=null?amount-cost:null;
       metric('Resultado da posição',gain==null?'—':money.format(gain/100),gain<0);
       metric('Variação sobre o custo',gain!=null&&cost>0?(gain/cost).toLocaleString('pt-BR',{style:'percent',maximumFractionDigits:2}):'—',gain<0);""", """       const calculable=showMarket?lots.filter(h=>h.cost_cents!=null&&h.cents!=null):[];
       const partialCost=calculable.reduce((sum,h)=>sum+h.cost_cents,0);
       const gain=showMarket?calculable.reduce((sum,h)=>sum+h.cents-h.cost_cents,0):null;
       const incomplete=showMarket&&calculable.length<lots.length;
       const hint=incomplete?'Resultado parcial: faltam custos ou cotações para '+(lots.length-calculable.length)+' posição(ões).':showMarket&&!lots.length?'Nenhuma posição no período.':'';
       metric(incomplete?'Resultado parcial ('+calculable.length+'/'+lots.length+')':point?.estimated_positions?'Resultado com estimativas':'Resultado da posição',gain==null?'—':money.format(gain/100),gain<0,hint);
       metric('Variação sobre o custo',gain!=null&&partialCost>0?(gain/partialCost).toLocaleString('pt-BR',{style:'percent',maximumFractionDigits:2}):'—',gain<0,hint);""")
    js = replace_once(js, """         function grid(headers,rows,target=body){
           const table=element('table'),head=table.createTHead().insertRow();
           for(const title of headers){const th=element('th',title);th.scope='col';head.append(th)}
           const tbody=table.createTBody();
           for(const values of rows){const row=tbody.insertRow();for(const value of values)row.insertCell().append(value)}
           target.append(table);
         }""", """         function grid(headers,rows,target=body){
           const group=element('div');group.className='investment-review-cards';
           for(const values of rows){
             const card=element('section');card.className='investment-review-card';
             values.forEach((value,index)=>{
               const field=element('div');field.className='investment-review-field';
               const label=element('small',headers[index]);
               const data=element('div');data.className='investment-review-value';
               data.append(value);field.append(label,data);card.append(field);
             });
             group.append(card);
           }
           target.append(group);
         }""")
    js = replace_once(js, '     side.append(action(text,async()=>{', """     side.append(action(text,async()=>{
       for(const button of side.querySelectorAll('button')){
         if(button.textContent===text)button.setAttribute('aria-current','page');
         else button.removeAttribute('aria-current');
       }
""")
    js = replace_once(js, "       activeTab=text;await refresh();", "       activeTab=text;byId('portfolio-title').textContent='Investimentos · '+text;await refresh();")
    js = replace_once(js, "       const positions=point?.holdings||[];", """       const positions=point?.holdings||[];
       if(activeTab==='Visão geral'){
         const overview=element('div');
         overview.className='investment-overview-panels';
         const distribution=investmentDistribution(positions,records,signed);
         distribution.prepend(action('Abrir Carteira',()=>investmentNavigation.get(side).navigate('Carteira','Carteira')));
         // 08/12/2026: evolução geral da carteira na coluna principal, logo abaixo do Caixa disponível.
         const main=element('div');main.className='investment-overview-main';
         overview.append(main,distribution);
         const cash=element('article');cash.className='investment-cash-summary';
         const heading=element('h3','Caixa disponível'), status=element('p','Consultando saldo…');
         cash.append(heading,status);main.append(cash,investmentEvolution(base,end,account.value,()=>latest()&&generation===homeGeneration,money,noteDay));
         api(base+'investment-review/caixa/'+end).then(data=>{
           if(!latest()||generation!==homeGeneration||!cash.isConnected)return;
           for(const row of data.accounts){
             if(!Array.from(account.options).some(o=>o.value===String(row.id)))account.add(new Option(row.name,row.id));
           }
           const rows=data.accounts.filter(row=>!account.value||String(row.id)===account.value);
           const total=account.value?(rows.length?rows[0].cents:0):data.total;
           function value(cents){
             const node=element('span');
             if(cents==null)node.textContent='Saldo inicial pendente';else signed(cents,node);
             return node;
           }
           const details=element('details'),list=element('dl');
           details.append(element('summary','Conferir por conta'),list);
           for(const row of rows){
             const balance=element('dd');balance.append(value(row.cents));list.append(element('dt',row.name),balance);
           }
           if(!rows.length)details.append(element('p','Nenhuma conta de investimento neste período.'));
           status.replaceWith(element('small',account.selectedOptions[0]?.textContent||'Todas as contas'),
                              value(total),element('small','Saldo realizado até '+noteDay(data.day)),details);
         }).catch(()=>{if(cash.isConnected)status.textContent='Consulta de caixa indisponível.'});
         body.append(overview);
       }
""")
    js = replace_once(js, "       const summary=byId('portfolio-summary');", "       byId('portfolio-title').textContent='Investimentos · '+activeTab;\n       const summary=byId('portfolio-summary');")
    js = replace_once(js, """         for(const row of detail.operations){
           const line=element('p',noteDay(row.day)+' · '+row.label+' · '+row.name+' · '),v=element('span');
           signed(row.cents,v);line.append(v);
           if(row.note)line.append(' · ',action('Nota '+row.number,()=>{byId('note-history-open').click();showNoteDetail(row.note)}));
           body.append(line);
         }""", """         const operationList=element('div');operationList.className='investment-operation-list';
         for(const row of detail.operations){
           const card=element('article');card.className='investment-operation-card';
           for(const [label,value] of [['Data',noteDay(row.day)],['Operação',row.label],['Ativo',row.name]]){
             const field=element('div');field.append(element('small',label),element('strong',value));card.append(field);
           }
           if(row.settlement){
             const date=element('div');date.append(element('small','Liquidação'),element('strong',noteDay(row.settlement)));card.append(date);
           }
           if(row.quantity){
             const size=element('div');
             size.append(element('small',row.principal?'Principal retirado':'Quantidade'),
               element('strong',row.principal?money.format(Number(row.quantity)):String(row.quantity).replace('.',',')));
             card.append(size);
           }
           const amount=element('div'),value=element('strong');signed(row.cents,value);amount.append(element('small','Valor'),value);card.append(amount);
           if(row.note){
             const note=element('div'),link=action(row.number,()=>{byId('note-history-open').click();showNoteDetail(row.note)});
             link.className='investment-review-link';link.title='Abrir a nota '+row.number;
             note.append(element('small','Nota'),link);card.append(note);
           }
           if(row.entry_id&&!row.reversed){
             const controls=element('div');controls.className='investment-position-actions';
             controls.append(action('Editar',()=>openInvestmentCorrection(row,'edit',base,refresh)),
               action('Estornar',()=>openInvestmentCorrection(row,'reverse',base,refresh)));
             card.append(controls);
           }
           operationList.append(card);
         }
         body.append(operationList);""")
    js = replace_once(js, "       if(r.notes?.length){\n         const notes=element('section');", "       let noteSection=null;\n       if(r.notes?.length){\n         const notes=element('section');noteSection=notes;notes.className='investment-period-notes';")
    js = replace_once(js, "         body.append(notes);\n       }\n       if(!positions.length){", """         if(activeTab==='Visão geral'){
           const popup=element('dialog');popup.className='investment-notes-popup';popup.setAttribute('aria-label','Notas e liquidações do período');
           const close=action('Fechar',()=>popup.close());close.setAttribute('aria-label','Fechar notas e liquidações');
           notes.addEventListener('click',event=>{if(event.target.closest('button'))popup.close()},true);
           popup.append(notes,close);const open=action('Ver notas e liquidações do período',()=>popup.showModal());
           open.className='investment-notes-link';body.append(open,popup);
         }else body.append(notes);
       }
       if(!positions.length){""")
    js = replace_once(js, "       for(const [kind,list] of groups){\n         const group=element('details'),summary=element('summary',kind+' · '+list.length);\n         group.open=true;group.append(summary);", """       if(showMarket && groups.size){
         const controls=element('div');controls.className='investment-position-controls';controls.setAttribute('role','group');controls.setAttribute('aria-label','Visualização dos ativos');
         for(const [mode,icon,label] of [['list','Tabela','Ver ativos em lista'],['cards','Cartões','Ver ativos em cartões']]){
           const button=element('button',icon);button.type='button';button.setAttribute('aria-label',label);button.title=label;
           button.setAttribute('aria-pressed',String(positionView===mode));
           button.onclick=()=>{positionView=mode;for(const b of controls.querySelectorAll('button'))b.setAttribute('aria-pressed',String(b===button));for(const container of body.querySelectorAll('.investment-position-items'))container.classList.toggle('is-list',mode==='list')};
           controls.append(button);
         }
         if(activeTab==='Carteira')investmentNavigation.get(side).tabs.append(controls);else body.append(controls);
       }
       for(const [kind,list] of groups){
         const group=element('details'),summary=element('summary',kind+' · '+list.length);
         group.open=activeTab!=='Carteira'||classGroups.length===0;group.append(summary);
         const positionItems=element('div');positionItems.className='investment-position-items';positionItems.classList.toggle('is-list',positionView==='list');
         if(showMarket)group.append(positionItems);
         const positionTable=showMarket?investmentPositionTable(kind,element):null;
         if(positionTable)group.append(positionTable.wrap);
         if(activeTab==='Carteira'){
           const apurado=list.filter(position=>position.cents!=null);
           const total=element('strong');
           if(apurado.length)signed(apurado.reduce((sum,position)=>sum+position.cents,0),total);
           else total.textContent='Sem cobertura';
           const absent=list.length-apurado.length;
           const status=element('small',absent?absent+' sem cobertura':list.some(position=>position.estimated_value)?'Inclui estimativa':'Com cotação');
           summary.append(total,status);
           classGroups.push({group,get cards(){return group.querySelectorAll('[data-missing]');}});
         }""")
    js = replace_once(js, '         body.append(group);\n       }\n     }catch(error)', "         if(activeTab==='Carteira' && noteSection)body.insertBefore(group,noteSection);else body.append(group);\n       }\n     }catch(error)")
    js = replace_once(js, "   async function refresh(){\n     const generation=++homeGeneration;", """   async function refresh(assetDetail=null, assetTab='summary'){
     const generation=++homeGeneration;
     if((assetDetail===null||assetDetail instanceof Event)&&typeof pendingInvestmentAsset!=='undefined'&&pendingInvestmentAsset){
       ({id:assetDetail,tab:assetTab}=pendingInvestmentAsset);pendingInvestmentAsset=null;
     }
     filters.hidden=false;
     byId('investment-note-home').classList.toggle('investment-income-page',activeTab==='Proventos');
     filters.querySelector('.investment-income-title')?.remove();
     filters.classList.remove('investment-asset-toolbar');
     filters.querySelector('.investment-asset-search')?.remove();
     filters.querySelector('.investment-context-actions')?.remove();
     investmentNavigation.get(side).tabs.querySelector('.investment-position-controls')?.remove();""")
    js = replace_once(js, "       for(const [kind,list] of groups){\n         const group", """       const accountAssets=new Map(records.assets.map(asset=>[asset.id,asset]));
       const catalogue=new Map();
       for(const [kind,items] of groups)for(const pos of items){
         const asset=accountAssets.get(pos.asset)||{};
         const terms=asset.fixed_terms||{};
         if(!catalogue.has(pos.asset))catalogue.set(pos.asset,{id:pos.asset,kind:asset.kind||kind,terms,fixed:!!asset.fixed_terms,termsHistory:asset.terms_history||[],
           name:names.get(pos.asset)||asset.name||String(pos.asset),fullName:asset.name||'',nickname:asset.nickname||(names.get(pos.asset)&&names.get(pos.asset)!==asset.name?names.get(pos.asset):''),
           codes:[...new Set([asset.ticker,terms.code,asset.isin,asset.cnpj].filter(Boolean))],positions:[]});
         catalogue.get(pos.asset).positions.push({...pos,accountName:accountNames.get(pos.account),quote:point?.quotes?.[pos.asset]||null});
       }
       function openAsset(id,tab){
         filters.classList.add('investment-asset-toolbar');
         filters.querySelector('.investment-context-actions')?.remove();
         investmentNavigation.get(side).tabs.querySelector('.investment-position-controls')?.remove();
         investmentAssetPage({body,toolbar:filters,catalogue:[...catalogue.values()],initial:id,tab,cutoff:end,
           account:account.value,base,element,action,money,noteDay,back:()=>refresh(),
           initialPositions:records.positions,assetRecord:id=>records.assets.find(a=>a.id===id),
           allAccounts:portfolioAccounts,
           accounts:portfolioAccounts.filter(a=>a.active&&['checking','investment','brokerage'].includes(a.account_type||a.type)),
           async reloadPosition(asset, section){
             const updated=await api(base+'investments');
             if(!latest())return;
             records=updated;
             return refresh(asset,section);
           },
           refresh:(asset,section)=>refresh(asset,section),
           updateAsset:(id,changes)=>{const found=records.assets.find(x=>x.id===id);if(found)Object.assign(found,changes);},
           active:()=>latest()&&generation===homeGeneration,
           openCorrection:(row,mode,callback)=>openInvestmentCorrection(row,mode,base,callback),
           register:(mode,item)=>{
             const accountId=account.value||(item.positions.length===1?String(item.positions[0].account):'');
             const custody=mode==='custody';
             return manage(custody||mode==='event'?'event-add':mode,{
               asset:String(item.id),
               ...(accountId?{account:accountId}:{}),
               ...(custody?{event_type:'transfer'}:{}),
               instrument:item.fixed?{...item.terms,product:item.kind}:null,
               ...(mode==='payout-new'&&item.fixed?{payoutType:'coupon'}:{}),
               ...(mode==='investment-exit'&&item.fixed?{operation:'redeem'}:{})
             });
           },
           openNote:note=>{byId('note-history-open').click();showNoteDetail(note)}});
       }
       if(assetDetail&&catalogue.has(assetDetail)){openAsset(assetDetail,assetTab);return;}
       if(mobileList)mobilePortfolioTools(body,account,mobilePortfolio,refresh,element,action);
       for(const [kind,list] of groups){
         const group""")
    js = replace_once(js, "         for(const pos of list){\n           const row=element('details'),name=names.get(pos.asset)||String(pos.asset);", """         for(const pos of list){
           const name=names.get(pos.asset)||String(pos.asset);
           if(showMarket){
             const makeCard=()=>investmentPositionCard(pos,name,accountNames.get(pos.account),point.quotes[pos.asset],point.missing[pos.asset],()=>{
               byId('note-history-open').click();historySearch.value=records.assets.find(a=>a.id===pos.asset)?.ticker||name;queueNoteHistory();
             },signed,money,noteDay,kind,()=>openAsset(pos.asset));
             const card=makeCard();
             group.classList.add('investment-position-group');
             card.dataset.missing=String(pos.cents==null);
             positionItems.append(card);
             if(positionTable)positionTable.append(pos,makeCard(),signed);
             continue;
           }
           const row=element('details');""")
    js = replace_once(js, 'element.textContent = money.format(cents / 100);', 'element.textContent = money.format((cents === 0 ? 0 : cents) / 100);')
    marker = " const historyDialog=byId('note-history')"
    js = replace_once(js,marker,(PARTS/'paginas.js').read_text('utf8')+'\n'+(PARTS/'decisoes.js').read_text('utf8')+'\n'+(PARTS/'editar-nota.js').read_text('utf8')+'\n'+marker)
    for var, identifier in [('noteDialog','portfolio-note'),('historyDialog','note-history'),('detailDialog','note-detail')]:
        js = replace_once(js,var+'.showModal()',f"openNotePage('{identifier}')")
        js = js.replace('!'+var+'.open',var+'.hidden').replace(var+'.open','!'+var+'.hidden')
    js = replace_once(js,"[detailDialog,historyDialog,valuation,noteDialog,settleDialog,balanceDialog,dialog,wizard]", "leaveNotePage();\n   [valuation,settleDialog,balanceDialog,dialog,wizard]")
    js = replace_once(js,"function showFinanceView(view) {","function showFinanceView(view) {\n  if(view!=='investments')window.dispatchEvent(new Event('terakron:leave-note-page'));")
    js = replace_once(js,"byId('note-ir').value=v.deduct===null?'':v.deduct?'yes':'no';","for(const radio of document.querySelectorAll('[name=note-ir]')) radio.checked=v.deduct!==null && v.deduct===(radio.value==='yes');")
    js = replace_once(js,"byId('note-ir-label').hidden=!n.withholding_cents;", "byId('note-ir-label').hidden=false;")
    js = replace_once(js,"['note-ir','note-remember'", "['note-ir-label','note-remember'")
    js = replace_once(js,"byId('note-ir').onchange=e=>updateConference({deduct:e.target.value===''?null:e.target.value==='yes'});","byId('note-ir-label').onchange=e=>updateConference({deduct:e.target.value==='yes'});")
    js = replace_once(js, "   notePreview.hidden=true;", "   notePreview.hidden=true;byId('note-live-values').replaceChildren();")
    js = replace_once(js, '   const result=noteBatch?.notes[Number(noteSelector.value)];', '''   const result=noteBatch?.notes[Number(noteSelector.value)];
   const list=byId('note-live-batch');
   list.replaceChildren();
   noteBatch?.notes.forEach((note,index)=>{
     const status=note.savedMessage?'Importada':note.previous_note?'Já cadastrada':note.error?'Com erro':'A conferir';
     const button=document.createElement('button');
     button.type='button';
     button.textContent='Nota '+(index+1)+' · '+note.number+' · '+status;
     button.setAttribute('aria-current',String(noteSelector.selectedIndex===index));
     button.onclick=()=>{
       if(noteSelector.disabled || noteSelector.selectedIndex===index)return;
       noteSelector.selectedIndex=index;
       showSelectedNote();
       list.children[index]?.focus();
     };
     list.append(button);
   });''')
    js = replace_once(js, '     showRegisteredNotice(selected);', '''     showRegisteredNotice(selected);
     const index=noteSelector.selectedIndex;
     const button=byId('note-live-batch').children[index];
     if(button)button.textContent='Nota '+(index+1)+' · '+selected.number+' · Importada';''')
    js = replace_once(js,'const diff=n.difference_cents;', '''const diff=n.difference_cents;
   const ribbon=byId('note-live-values');ribbon.replaceChildren();
   for(const [label,value] of [['Líquido impresso',n.reported_net_cents],['Líquido calculado',n.reported_net_cents-diff],['Diferença',diff]]){
     const field=elNote('div'), val=elNote('strong',v.deduct===null && label!=='Líquido impresso'?'A decidir':fmt(value));
     if(value<0)val.className='negative';
     field.append(elNote('span',label),val);ribbon.append(field);
   }''')
    js = replace_once(js, "   noteConfirm.disabled=Boolean(diff||v.pending.length||v.deduct===null);", "   renderNoteChoices(n,feeNames,fmt);\n   noteConfirm.disabled=Boolean(v.pending.length||v.deduct===null||v.post_irrf===null);")
    js = replace_once(js, ":'Pronta para importar.';",":v.post_irrf===null?'Escolha se o IRRF será lançado na conta.':'Pronta para importar.';")
    js = replace_once(js, "   for(const id of ['note-ir-label','note-remember','note-rate','note-extra','note-finish'])", "   for(const control of byId('portfolio-note-groups').querySelectorAll('input,select,button'))control.disabled=lock;\n   for(const id of ['note-ir-label','note-post-irrf','note-adjust-fee','note-remember-fee','note-remember','note-rate','note-extra','note-finish'])")
    js = replace_once(js, "updateConference({deduct:e.target.value==='yes'})", "updateConference({deduct:e.target.value==='yes',adjust_fee:''})")
    js = replace_once(js, "       card.append(label);", "       addManualTicker(label,t,n);card.append(label);")
    js = replace_once(js, "   advanceBatch();\n });", "   const note=noteBatch?.notes[noteSelector.selectedIndex];\n   if(note&&!note.savedMessage&&!note.previous_note)note.skipped=true;\n   advanceBatch();\n });")
    js = replace_once(js, "byId('note-receipt').hidden=true;", "if(byId('note-result-dialog').open)byId('note-result-dialog').close();")
    start = js.index(' function batchReceipt(){')
    end = js.index(' function advanceBatch(){', start)
    js = js[:start] + (PARTS/'resultado-lote.js').read_text('utf8') + '\n' + js[end:]
    js = replace_once(js, "   batchReceipt();\n }\n byId('note-finish').onclick=batchReceipt;",
                      "   finishNoteBatch();\n }\n byId('note-finish').onclick=finishNoteBatch;")
    js = replace_once(js, "diff?'Confira a diferença no fechamento.'", "diff?'Diferença de '+fmt(diff)+' entre o calculado e o impresso. Vale o que está escrito na nota: ao importar, o líquido impresso será lançado e a diferença ficará registrada para você ajustar depois.'+(v.auto_emoluments?' Ela não pôde ser conciliada nos emolumentos.':'')")
    start = js.index("     const card=elNote('article');", js.index(' function renderReviewedAssets(n)'))
    end = js.index("     const detail=elNote('details');", start)
    js = js[:start] + """     const kind=n.trade_groups?.day_trade.includes(t)?' · Day trade':'';
     const card=assetCard(ref?.ticker||t.security,ref?.issuer,(side<0?'Compra':'Venda')+kind,[
       ['Valor bruto',side*sum('gross_cents')],['Quantidade',String(sum('quantity'))],
       ['Preço médio',noteUnitPrice.format(sum('gross_cents')/100/sum('quantity'))],
       ['Taxas B3',-sum('b3_cents')],['Outros custos',-sum('other_cents')]]);
""" + js[end:]
    js = replace_once(js, "detail.append(reviewTable(['Descrição no PDF','Quantidade','Preço','Bruto','Taxas'],fills.map(f=>[f.security,String(f.quantity),noteUnitPrice.format(Number(f.unit_price)),side*f.gross_cents,-f.fee_cents])))", "detail.append(executionList(fills,side))")
    start = js.index("     const article=elNote('article');", js.index(' function showFuturesTrades('))
    end = js.index('     container.append(article);', start)
    js = js[:start] + """     const article=assetCard(t.security,'Day trade',t.side==='C'?'Compra':'Venda',[
       ['Ajuste (R$)',t.futures_adjustment_cents],['Vencimento',noteDay(t.futures_expiry)],
       ['Contratos',String(t.quantity)],['Preço em pontos',noteUnitPrice.format(Number(t.unit_price))],
       ['Taxa operacional',-t.fee_cents]]);
""" + js[end:]
    start = js.index("     const card=document.createElement('article')", js.index(' function renderNoteAssets(result)'))
    end = js.index('     container.append(card);', start) + len('     container.append(card);')
    js = js[:start] + """     for(const [kind,operations] of Object.entries(trades)){
       for(const t of operations){
         container.append(assetCard(name,kind==='day_trade'?'Day trade':'Operações normais',t.side==='C'?'Compra':'Venda',[
           ['Valor bruto',(t.side==='C'?-1:1)*t.gross_cents],['Quantidade',t.quantity.toLocaleString('pt-BR')],
           ['Preço unitário',noteUnitPrice.format(Number(t.unit_price))],['Taxas rateadas',-t.fee_cents]]));
       }
     }""" + js[end:]
    js = replace_once(js, ' function renderNoteAssets(result){', (PARTS/'cartoes.js').read_text('utf8')+'\n function renderNoteAssets(result){')
    js = replace_once(js, """       for(const value of [note.number,note.broker,noteDay(note.trading_day)])row.insertCell().textContent=value;
       row.insertCell().textContent=note.settlement_day?noteDay(note.settlement_day):'—';
       signed(note.net_cents,row.insertCell());""", """       for(const [label,value] of [['Nota',note.number],['Corretora',note.broker],['Pregão',noteDay(note.trading_day)],['Liquidação',note.settlement_day?noteDay(note.settlement_day):'—']]){
         const cell=row.insertCell();cell.dataset.label=label;cell.textContent=value;
         if(label==='Nota' && note.pdf_status){
           const clip=document.createElement('span');clip.className='note-history-pdf';
           const text=note.pdf_status==='pending'?'PDF da nota aguardando liquidação':'PDF anexado ao lançamento da liquidação';
           clip.textContent='📎';clip.setAttribute('role','img');clip.setAttribute('aria-label',text);clip.title=text;
           cell.append(' ',clip);
         }
         if(label==='Nota' && note.divergence_cents){
           const gap=document.createElement('small');gap.className='note-history-divergence';
           gap.textContent='Importada com divergência';
           gap.title='Diferença de '+money.format(note.divergence_cents/100)+' entre o impresso e o calculado. Abra a nota para ajustar.';
           cell.append(' ',gap);
         }
       }
       const net=row.insertCell();net.dataset.label='Líquido';signed(note.net_cents,net);""")
    js = replace_once(js, '...source,list_notes:true,note_index:selected.note_index,conference:{},ai_assist:true', '...source,list_notes:true,note_index:selected.note_index,conference:{deduct:false,post_irrf:true},ai_assist:true')
    js = replace_once(js, "...source,list_notes:true,conference:{}", "...source,list_notes:true,conference:{deduct:false,post_irrf:true}")
    js = replace_once(js, 'label.append(input,help);groups.prepend(label);', "label.append(input,help);byId('bmf-settlement-container').replaceChildren(label);")
    js = replace_once(js, ' function renderNote(result){', " function renderNote(result){\n   byId('bmf-settlement-container').replaceChildren();\n   byId('bmf-irrf-warning').replaceChildren();byId('bmf-irrf-warning').hidden=true;")
    js = replace_once(js, "   noteStatus.textContent=result.difference_cents\n", """   if(result.review){
     const value=elNote('dd');
     if(result.review.deduct===null)value.textContent='A decidir';
     else signed(result.difference_cents,value);
     totals.append(elNote('dt','Diferença'),value);
   }
   noteStatus.textContent=result.difference_cents
""")
    # 07/12/2026: a divergência não bloqueia; vale o líquido impresso na nota.
    js = replace_once(js, "Confira o PDF antes de confirmar.'\n     : 'O líquido calculado confere com a nota.';\n   noteConfirm.disabled=Boolean(result.difference_cents);",
                      "Vale o que está escrito na nota: ao importar, o líquido impresso será lançado e a diferença ficará registrada para você ajustar depois.'\n     : 'O líquido calculado confere com a nota.';\n   noteConfirm.disabled=false;")
    js = replace_once(js, ' function clearNote(){', " function clearNote(){\n   byId('bmf-settlement-container').replaceChildren();\n   byId('bmf-irrf-warning').replaceChildren();byId('bmf-irrf-warning').hidden=true;")
    for action in ('noteDaytradeButton','noteQuestionsButton'):
        js = replace_once(js, f"notePreview.querySelector('.portfolio-note-navigation').append({action});",
                          f"notePreview.querySelector('.note-secondary-actions').append({action});")
    html=replace_once(html,'</body>', '<dialog id="note-batch-settings" aria-labelledby="batch-title">'+(PARTS/'lote-assistido.html').read_text('utf-8-sig')+'</dialog></body>')
    js=replace_once(js," const noteQuestionsButton=document.createElement('button');",(PARTS/'lote-assistido.js').read_text('utf-8-sig')+"\n const noteQuestionsButton=document.createElement('button');")
    js=replace_once(js,'   noteBatch=null;', '   noteBatch=null;lotAction.hidden=true;if(lotDialog.open)lotDialog.close();')
    js=replace_once(js,'     noteSkip.hidden=notes.length<2;', '     noteSkip.hidden=notes.length<2;queueMicrotask(()=>offerLot(noteBatch));')
    assets['/beta.js'] = mime, js.encode('utf8')
    mime, css = assets['/beta.css']
    assets['/beta.css'] = mime, css + b'\n' + (PARTS/'paginas.css').read_bytes() + b'\n' + (PARTS/'resultado-lote.css').read_bytes() + b'\n' + (PARTS/'editar-nota.css').read_bytes()
    for name in ('beta.js','beta.css'):
        html = replace_once(html, '/'+name+'"', '/'+name+'?notas=159"')
    if '/tutorial' in assets:
        tutorial_mime, tutorial = assets['/tutorial']
        opening = b'<article id="entrada-carteira">'
        if opening in tutorial:
            addition = ('<p>Em Investimentos, use o menu lateral para acessar as consultas. '
                        'Ao importar quatro ou mais notas, configure o lote uma vez. Confira exceções individualmente, pule cópias idênticas e retome com os mesmos PDFs na mesma aba. ' 
                        'Use as abas de cada área para abrir as consultas e ações. Na Carteira, escolha conta e período e confira quantidade, cotação, '
                        'custo, valor atual e resultado em cada cartão. '
                        'Na Visão geral, o gráfico mostra a evolução do valor de mercado e indica períodos sem cobertura completa. '
                        'No histórico de notas, o clipe identifica PDF anexado ou aguardando liquidação. '
                        'Quando faltar informação de custo ou cotação, a tela informa a limitação.</p>').encode('utf8')
            assets['/tutorial'] = tutorial_mime, tutorial.replace(opening, opening + addition, 1)
    guide = PARTS / 'tutorial-importacao-1.0089.pdf'
    if '/tutorial-importacao-1.0089.pdf' in assets and guide.exists():
        assets['/tutorial-importacao-1.0089.pdf'] = 'application/pdf', guide.read_bytes()
    return html.encode('utf8')





