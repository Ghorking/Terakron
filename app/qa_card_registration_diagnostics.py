from io import BytesIO,StringIO
import json
import logging
import re
from types import SimpleNamespace
from beta_access_http import BetaAccessApp,logger
from beta_writes import BetaWrites
from finance_validation import FinanceValidationError

def execute(token, workspace, action, body):
    if body.get('name')=='validation':
        raise FinanceValidationError('Informe o limite do cartão.', field='limit')
    raise RuntimeError('DADO-PRIVADO-FICTICIO')

api=BetaAccessApp(SimpleNamespace(host='terakron.com.br',session_token=lambda env:'private-session'),None,None,None,
    writes=SimpleNamespace(FIELDS=BetaWrites.FIELDS,optional_ids=BetaWrites.optional_ids,
                          ATTACHMENT_UPLOAD_ACTIONS=BetaWrites.ATTACHMENT_UPLOAD_ACTIONS,
                          CONFIRMABLE_BALANCE=BetaWrites.CONFIRMABLE_BALANCE,execute=execute))
stream=StringIO()
handler=logging.StreamHandler(stream)
logger.addHandler(handler)
workspace='11111111-2222-3333-4444-555555555555'
base=dict(name='NOME-FICTICIO-PRIVADO',request_key='qa-register-card',limit='800',initial_balance='0',
          initial_day='2026-01-01',opening_due='',payment_account_id=1,closing_day=10,due_day=20,closing_policy='next')

def request(route,body):
    raw=json.dumps(body).encode()
    env={'PATH_INFO':f'/api/workspaces/{workspace}/{route}','HTTP_HOST':'terakron.com.br',
         'HTTP_ORIGIN':'https://terakron.com.br','REQUEST_METHOD':'POST','CONTENT_TYPE':'application/json',
         'CONTENT_LENGTH':str(len(raw)),'wsgi.url_scheme':'https','wsgi.input':BytesIO(raw)}
    status=[]
    result=json.loads(b''.join(api(env,lambda code,headers:status.append(code))))
    return status[0],result

for route,body in [('card-preview',base),('cards',dict(base,expected_signature='f'*64))]:
    status,result=request(route,body)
    assert status=='503 Service Unavailable' and re.fullmatch('[0-9a-f]{16}',result['reference']), (status,result)
    line=stream.getvalue().splitlines()[-1]
    assert f'reference={result["reference"]} action={route} exception=RuntimeError' in line
    for secret in (workspace,base['name'],base['request_key'],'DADO-PRIVADO-FICTICIO','private-session'):
        assert secret not in line and secret not in json.dumps(result)
assert request('card-preview',dict(base,name='validation'))==(
    '400 Bad Request',{'error':'Informe o limite do cartão.','field':'limit','code':'202'})
assert len(stream.getvalue().splitlines())==2
status,result=request('edit-entry',dict(request_key='qa-edit',entry_id=1,expected_revision=1,account_id=1,
    kind='expense',description='DADO-PRIVADO-FICTICIO',amount='100',day='2026-10-01'))
assert status=='503 Service Unavailable' and re.fullmatch('[0-9a-f]{16}',result['reference']), (status,result)
last=stream.getvalue().splitlines()[-1]
assert f'financial_operation_failed reference={result["reference"]} action=edit-entry' in last
assert 'DADO-PRIVADO-FICTICIO' not in last
print('APROVADO: referência correlaciona falhas na prévia e gravação, sem dados do usuário. Erro de validação permanece específico.')
