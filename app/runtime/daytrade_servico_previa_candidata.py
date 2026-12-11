"""Serviço experimental de prévia autenticada; não expõe rota nem grava dados."""
from investment_notes import extract_note_document,eligible_account,previous_note
from investment_records import current_cash_account
from daytrade_leitura_lote_candidata import inspect_documents,document_groups,selected_groups
from daytrade_importacao_lote_candidata import preview as batch_preview

def prepare(finance,token,workspace,account_id,documents,catalogue_loader,*,btg_adapter=None):
    if not isinstance(documents,list) or not 1<=len(documents)<=20 or type(account_id) is not int or account_id<1:
        raise ValueError('Confira os arquivos e a conta.')
    if any(not isinstance(d,dict) or not isinstance(d.get('content'),str)
           or len(d['content']) > 2*1024*1024*4//3+8
           or ('password' in d and (not isinstance(d['password'],str) or len(d['password'])>256))
           for d in documents):
        raise ValueError('Arquivo inválido.')
    if sum(len(d['content']) for d in documents)>12*1024*1024:
        raise ValueError('O lote é grande demais; selecione menos arquivos.')
    finance.require_write_access(token,workspace)
    days=set()
    for doc in documents:
        _,pages=extract_note_document(doc['content'],password=doc.get('password'))
        _,groups=document_groups(pages,btg_adapter)
        days.update(day for ((_,day),_) in selected_groups(groups,doc.get('selected_notes')))
    snapshots={day:catalogue_loader(day) for day in sorted(days)}
    read=inspect_documents(documents,account_id,token,workspace,snapshots,allow_unmatched=True,btg_adapter=btg_adapter)
    finance.require_write_access(token,workspace)
    return read['drafts'],snapshots

def preview(finance,token,workspace,account_id,documents,catalogue_loader,*,btg_adapter=None):
    drafts,snapshots=prepare(finance,token,workspace,account_id,documents,catalogue_loader,btg_adapter=btg_adapter)
    with finance.bound(token,workspace) as (db,context):
        eligible_account(db,account_id)
        cash=current_cash_account(db,account_id)
        cash_id=cash['bank_id'] or account_id
        for draft in drafts:
            # A confirmação de outra conta exige migração própria e permanece no fluxo anterior.
            unconfirmed=dict(draft);unconfirmed.pop('review',None)
            if previous_note(db,unconfirmed):raise ValueError('Há nota já cadastrada; confira a duplicidade antes de continuar.')
            draft['_cash_account_id']=cash_id
        result=batch_preview(db,drafts,token,workspace,snapshots)
        for group in result['groups']:
            for note in group['classification']['notes']:
                for trade in note['trades']:
                    if 'D' in trade.get('flags','') and not trade['day_trade_quantity']:
                        raise ValueError('Operação marcada como day trade sem contraparte no mesmo pregão.')
    return result
