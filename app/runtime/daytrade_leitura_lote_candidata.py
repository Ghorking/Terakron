"""Pré-conferência isolada de notas XP à vista entre PDFs; sem gravação."""
from dataclasses import asdict
from hashlib import sha256
import json
from investment_notes import extract_note_document
from sinacor_cash_trades import CashNote,group_xp_note_pages,parse_xp_note,financial_summary,reconcile_cash_note
import note_conference
from daytrade_lote_candidato import confer

def document_groups(pages,btg_adapter=None):
    is_btg=bool(btg_adapter and pages and btg_adapter.header(pages[0]))
    if not is_btg:return False,group_xp_note_pages(pages)
    groups=[];identities=set()
    for page in pages:
        header=btg_adapter.header(page)
        if not header:raise ValueError('Mistura de leiautes ou emissor não identificado.')
        key,sequence=header
        if not groups or groups[-1][0]!=key:
            if key in identities:raise ValueError('Folhas da nota não estão juntas.')
            groups.append((key,[]));identities.add(key)
        if sequence!=len(groups[-1][1])+1:raise ValueError('Sequência das folhas da nota incompleta.')
        groups[-1][1].append(page)
    return True,groups

def selected_groups(groups, selection):
    if selection is None:return groups
    keys={number+'@'+day for (number,day),_ in groups}
    if (not isinstance(selection,list) or not selection or
        any(not isinstance(key,str) for key in selection) or
        len(selection)!=len(set(selection)) or set(selection)-keys):
        raise ValueError('Confira as notas selecionadas no documento.')
    return [group for group in groups if group[0][0]+'@'+group[0][1] in selection]

def inspect_documents(documents,account_id,token,workspace,catalogue_snapshot,*,allow_unmatched=False,btg_adapter=None):
    if not isinstance(documents,list) or not 1<=len(documents)<=20 or type(account_id) is not int or account_id<1:
        raise ValueError('Confira os arquivos e a conta.')
    drafts=[];seen=set()
    for document_index,document in enumerate(documents):
        if not isinstance(document,dict) or set(document)-{'content','password','choices','note_choices','attach_notes','filename','selected_notes'} or 'content' not in document:
            raise ValueError('Documento inválido.')
        choices_by_note=document.get('note_choices',{});attached=document.get('attach_notes',[])
        if not isinstance(choices_by_note,dict) or not isinstance(attached,list) or any(not isinstance(k,str) for k in attached) or len(attached)!=len(set(attached)):
            raise ValueError('Confira as escolhas de cada nota.')
        digest,pages=extract_note_document(document['content'],password=document.get('password'))
        is_btg,groups=document_groups(pages,btg_adapter)
        chosen_groups=selected_groups(groups,document.get('selected_notes'))
        keys={number+'@'+day for (number,day),_ in groups}
        if set(choices_by_note)-keys or set(attached)-keys or any(not isinstance(v,dict) for v in choices_by_note.values()):
            raise ValueError('Escolha de nota não pertence ao documento.')
        filename=document.get('filename','nota-corretagem.pdf')
        if not isinstance(filename,str) or not 1<=len(filename)<=120 or any(ord(c)<32 for c in filename) or '/' in filename or '\\' in filename or not filename.lower().endswith('.pdf'):
            raise ValueError('Nome do PDF inválido.')
        for (number,day),selected in chosen_groups:
            fingerprint=digest if len(groups)==1 else sha256(json.dumps([digest,number,day],separators=(',',':')).encode()).hexdigest()
            identity=('BTG Pactual' if is_btg else 'XP',number,day)
            if identity in seen:raise ValueError('Nota repetida no lote.')
            seen.add(identity)
            if is_btg:
                data=btg_adapter.btg.parse(selected)
                parsed=CashNote('BTG Pactual',number,day,tuple(data['trades']))
                summary=dict(printed_fees=data['fees'],printed_subtotals=data['subtotals'],settlement_day=data['settlement_day'],
                             reported_net_cents=data['net'],fees_cents=sum(data['fees'].values()),withholding_cents=data['irrf'])
            else:parsed=parse_xp_note(selected);summary=financial_summary(selected)
            gross=sum(t.gross_cents*(-1 if t.side=='C' else 1) for t in parsed.trades)
            printed_gross=summary['printed_subtotals'].get('valor liquido das operacoes')
            if printed_gross is not None and printed_gross!=gross and (is_btg or abs(printed_gross-gross)>=100):
                raise ValueError('As operações divergem do subtotal impresso.')
            if summary['settlement_day']<day:raise ValueError('Liquidação anterior ao pregão.')
            settlement=reconcile_cash_note(parsed,fees_cents=summary['fees_cents'],withholding_cents=0,reported_net_cents=gross-summary['fees_cents'])
            trades=[dict(asdict(t),unit_price=str(t.unit_price),fee_cents=fee) for t,fee in zip(parsed.trades,settlement.fees_by_trade)]
            note=dict(id='arquivo-'+str(len(drafts)),account_id=account_id,broker=parsed.broker,number=number,trading_day=day,
                      trades=trades,gross_cents=gross,calculated_net_cents=gross-summary['fees_cents'],
                      difference_cents=summary['reported_net_cents']-(gross-summary['fees_cents']),document_sha256=fingerprint,**summary)
            note['_document_index']=document_index;note['_attach_note']=number+'@'+day in attached;note['_filename']=filename
            if parsed.rounded_average_lines:
                note['rounded_average_lines']=parsed.rounded_average_lines
            if is_btg:note['btg_sinacor']=True
            choices=choices_by_note.get(number+'@'+day,document.get('choices',{'deduct':False,'post_irrf':False}))
            note_conference.review(note,choices,token,workspace)
            if note['review']['pending'] or note['review']['deduct'] is None:
                raise ValueError('Nota exige conferência de ticker, IRRF ou valores.')
            drafts.append(note)
    result=confer(drafts,token,workspace,lambda day:catalogue_snapshot[day])
    for note in result['notes']:
        for trade in note['trades']:
            if not allow_unmatched and 'D' in trade.get('flags','') and not trade['day_trade_quantity']:
                raise ValueError('Operação marcada como day trade sem contraparte no mesmo pregão; confira as demais notas.')
    return dict(result,drafts=drafts)
