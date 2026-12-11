"""Confirmação experimental de lote; não expõe rota de produto."""
from investment_notes import eligible_account,previous_note,confirm_note
from investment_records import current_cash_account
from investment_settlement import settlement_plan,settle,queue_note_pdf
from note_pdf_attachment import prepare_note_attachment
from beta_writes import BetaWrites,BoundAccounts
from daytrade_servico_previa_candidata import prepare
from daytrade_importacao_lote_candidata import confirm as confirm_batch

def commit(finance,token,workspace,account_id,documents,catalogue_loader,signature,confirmed,*,
           confirmed_ambiguity=False,balance_confirmations=None,btg_adapter=None):
    if confirmed is not True or type(confirmed_ambiguity) is not bool:raise ValueError('Confirme a importação do lote.')
    if balance_confirmations is None:balance_confirmations={}
    if not isinstance(balance_confirmations,dict) or any(not isinstance(k,str) or not isinstance(v,str) for k,v in balance_confirmations.items()):
        raise ValueError('Confira as confirmações de saldo.')
    drafts,snapshots=prepare(finance,token,workspace,account_id,documents,catalogue_loader,btg_adapter=btg_adapter)
    prepared={}
    for draft in drafts:
        if not draft['_attach_note']:continue
        if not draft['reported_net_cents']:raise ValueError('O anexo exige um lançamento de liquidação com valor.')
        index=draft['_document_index'];doc=documents[index]
        prepared[draft['document_sha256']]=prepare_note_attachment(
            draft, doc['content'], draft['_filename'], password=doc.get('password'))
    with finance.bound(token,workspace,write=True) as (db,context):
        eligible_account(db,account_id)
        cash=current_cash_account(db,account_id);cash_id=cash['bank_id'] or account_id
        BoundAccounts(db,context.user_id,'investment-note-confirm',writable=True)
        for draft in drafts:
            unconfirmed=dict(draft);unconfirmed.pop('review',None)
            if previous_note(db,unconfirmed):raise ValueError('Há nota já cadastrada; confira a duplicidade antes de continuar.')
            draft['_cash_account_id']=cash_id
            if draft.get('review',{}).get('post_irrf') is None:raise ValueError('Escolha se o IRRF deve ser lançado na conta.')
        states=[]
        def insert_note(db,note):
            saved=confirm_note(db,note,context.user_id)
            if saved['already_saved']:return saved
            plan=settlement_plan(db,saved['id'],None)
            if plan['account_id']!=cash_id:raise ValueError('A conta de liquidação mudou; confira novamente.')
            if note['_attach_note'] and not plan['existing']:
                queue_note_pdf(db,saved['id'],prepared[note['document_sha256']])
            if plan['existing'] or plan['matches']:
                states.append(dict(note_id=saved['id'],settlement_state='review',pdf_status='pending' if note['_attach_note'] and not plan['existing'] else None))
                return saved
            intent=dict(note_id=saved['id'],account_id=cash_id,choice='create',revision=plan['revision'])
            def check_balance(before,after):
                BetaWrites(finance)._confirm_balance(token,workspace,'note-import-liquid',
                    {'document':note['document_sha256'],'account':cash_id},before,after,
                    balance_confirmations.get(note['document_sha256'],''))
            settled=settle(db,context,intent,check_balance)
            state='zero' if not plan['net_cents'] else 'planned' if plan['future'] else 'realized'
            states.append(dict(note_id=saved['id'],settlement_state=state,pdf_status=settled.get('pdf_status')))
            return saved
        ids=confirm_batch(db,drafts,token,workspace,snapshots,signature,True,insert_note,context.user_id,confirmed_ambiguity)
        return dict(ids=ids,settlements=states)
