"""Valida regras de cadastros e histórico em uma base SQLCipher fictícia."""
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory

from sqlcipher3 import dbapi2

import database_backend
from app import Accounts
from card_editing import CardEditing
from card_members import CardMembers
from card_purchases import CardPurchases
from cards import Cards
from connection_registry import ConnectionRegistry
from encrypted_store import EncryptedStore
from movement_search import MovementSearch


def record(items, identity):
    return next(item for item in items if item['id'] == identity)


def print_pass(*codes):
    for code in codes:
        print(f'APROVADO {code}')


def check_catalog(accounts):
    accounts.create('Banco QA', '50', '2025-01-01')
    accounts.create('Reserva QA', '10', '2025-01-01')
    account = record(accounts.list(), 1)
    custom = accounts.account_types.save({'name': 'Tesouraria QA'})
    accounts.edit_account(dict(account_id=1, name=account['name'], amount='50',
                               initial_day='2025-01-01', account_type=custom))
    assert record(accounts.list(), 1)['account_type'] == custom
    print_pass('P58C-03')
    with accounts.connect() as db:
        plan = accounts.account_types.migration_plan(db, custom, 'checking')
    accounts.account_types.migrate_and_delete(dict(type_id=custom, target_type_id='checking',
                                                  expected_signature=plan['signature']))
    assert record(accounts.list(), 1)['account_type'] == 'checking'
    assert all(row['id'] != custom for row in accounts.account_types.list())
    print_pass('P58G-04')

    parent = accounts.create_category(dict(name='Grupo QA', kind='expense'))
    child = accounts.create_category(dict(name='Subgrupo QA', kind='expense', parent_id=parent))
    contact = accounts.contacts.create({'name': 'Pessoa QA'})
    method = accounts.payment_methods.create(dict(name='Meio QA', kinds=['expense']))
    movement = accounts.add_movement(dict(account_id=1, description='Café QA', day='2026-01-08',
                                          kind='expense', amount='15', category_id=child,
                                          payment_method_id=method, contact_id=contact))
    accounts.add_movement(dict(account_id=2, description='Café QA reserva', day='2026-02-10',
                               kind='expense', amount='1'))
    accounts.add_movement(dict(account_id=1, description='Outro QA', day='2026-01-08',
                               kind='expense', amount='1'))
    search = MovementSearch(accounts)
    def find(**filters):
        return [row['id'] for row in search.report({'q':['cafe'], **{k:[v] for k,v in filters.items()}})['rows']]
    assert len(find()) == 2 and movement in find()
    assert find(start='2026-01-01', end='2026-01-31') == [movement]
    assert find(account_id='1') == [movement]
    print_pass('P40-01','P40-02','P40-03')

    accounts.set_active(dict(account_id=1, active=False))
    assert not record(accounts.list(), 1)['active'] and movement in find()
    print_pass('P58C-06')
    accounts.set_active(dict(account_id=1, active=True))
    assert record(accounts.list(), 1)['active'] and movement in find()
    print_pass('P58C-07')

    accounts.archive_category(dict(category_id=parent, archived=True))
    assert record(accounts.categories(), child)['unavailable']
    accounts.archive_category(dict(category_id=parent, archived=False))
    assert not record(accounts.categories(), child)['unavailable'] and movement in find()
    print_pass('P58D-06')
    accounts.archive_category(dict(category_id=child, archived=True))
    assert record(accounts.categories(), child)['archived'] and movement in find()
    print_pass('P58D-07')
    accounts.archive_category(dict(category_id=child, archived=False))
    assert not record(accounts.categories(), child)['unavailable'] and movement in find()
    print_pass('P58D-08')

    accounts.payment_methods.save(dict(name='Meio QA', kinds=['expense','transfer']),method_id=method)
    assert set(record(accounts.payment_methods.list(),method)['kinds']) == {'expense','transfer'}
    print_pass('P58E-03')
    accounts.payment_methods.archive(dict(method_id=method,archived=True))
    assert record(accounts.payment_methods.list(),method)['archived'] and movement in find()
    print_pass('P58E-04')
    accounts.payment_methods.archive(dict(method_id=method,archived=False))
    assert not record(accounts.payment_methods.list(),method)['archived'] and movement in find()
    print_pass('P58E-05')
    accounts.contacts.archive(dict(contact_id=contact,archived=True))
    assert record(accounts.contacts.list(),contact)['archived'] and movement in find()
    print_pass('P58F-03')
    accounts.contacts.archive(dict(contact_id=contact,archived=False))
    assert not record(accounts.contacts.list(),contact)['archived'] and movement in find()
    print_pass('P58F-04')


def check_card(accounts):
    settings = dict(name='Cartão QA',payment_account_id=1,limit='1000',
                    closing_day=10,due_day=20,closing_policy='next')
    card = Cards(accounts).create(dict(settings,command_key='cadastro-qa',initial_balance='0',
                                      initial_day='2025-01-01'))['card_id']
    members=CardMembers(accounts)
    with accounts.connect() as db:
        main, = CardMembers.list(db,card)
    assert main['kind']=='main' and main['active']
    print_pass('P58I-01')
    members.save(dict(card_id=card,member_id=main['id'],expected_revision=main['revision'],
                      name='Titular QA',kind='main',holder_id=None,active=True))
    with accounts.connect() as db:
        assert record(CardMembers.list(db,card),main['id'])['name']=='Titular QA'
    print_pass('P58I-02')
    extra=members.save(dict(card_id=card,name='Adicional QA',expected_revision=0,kind='dependent',
                            holder_id=None,active=True))['member_id']
    purchase=CardPurchases(accounts)
    data=dict(card_id=card,description='Compra QA',purchased='2026-03-09',amount='120',installments=3,
              member_id=extra,realize=False,command_key='compra-qa')
    quote=purchase.preview(data)
    historic=purchase.create(dict(data,expected_signature=quote['signature'],confirm_plan=True))['purchase_id']
    assert purchase.get(historic)['member_id']==extra
    print_pass('P58I-07')
    baseline=purchase.get(historic)['allocations']
    editor=CardEditing(accounts)
    for key,value,day,expected,code in (
        ('closing_day',8,'2026-03-09','2026-04-20','P58A-04'),
        ('due_day',18,'2026-03-09','2026-04-18','P58A-05'),
        ('closing_policy','current','2026-03-08','2026-03-18','P58A-06'),
    ):
        settings[key]=value
        change=dict(settings,card_id=card)
        editor.save(dict(change,expected_signature=editor.preview(change)['signature']))
        forecast=purchase.preview(dict(data,purchased=day))
        assert forecast['allocations'][0]['due']==expected
        assert purchase.get(historic)['allocations']==baseline
        print_pass(code)


if __name__ == '__main__':
    with TemporaryDirectory() as folder:
        path=Path(folder).resolve() / 'cadastros-qa.sqlite3'
        database_backend.configure(ConnectionRegistry(EncryptedStore(dbapi2),{path:token_bytes(32)}))
        accounts=Accounts(path,enable_cards=True)
        check_catalog(accounts)
        check_card(accounts)
