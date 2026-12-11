"""Prévia isolada de perguntas para sugestões da IA; não autoriza importação."""
import hashlib,hmac,json
from ia_campos_candidata import candidates,verified_suggestions

LABELS={'nota':'número da nota','pregao':'data do pregão','liquidacao':'data de liquidação',
        'liquido':'líquido da nota','taxa':'taxa','irrf':'IRRF','ticker':'ticker'}

def _signature(token,workspace,document_hash,questions):
    if not isinstance(token,str) or not token or not isinstance(workspace,str) or not workspace:
        raise ValueError('Sessão indisponível.')
    if not isinstance(document_hash,str) or len(document_hash)!=64 or any(c not in '0123456789abcdef' for c in document_hash):
        raise ValueError('Documento não identificado.')
    content=json.dumps([workspace,document_hash,questions],ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    return hmac.new(token.encode(),content,hashlib.sha256).hexdigest()

def questions(pages,reply,token,workspace,document_hash):
    selections=verified_suggestions(candidates(pages),reply)
    return questions_from_selections(selections,token,workspace,document_hash)

def questions_from_selections(selections,token,workspace,document_hash):
    result=[dict(id=i+1,role=item['role'],value=item['value'],page=item['page'],line=item['line'],
                 question='O valor indicado corresponde a '+LABELS[item['role']]+'?')
            for i,item in enumerate(selections)]
    if not result:raise ValueError('Nenhuma sugestão para confirmar.')
    return dict(questions=result,signature=_signature(token,workspace,document_hash,result))

def confirm(preview,answers,token,workspace,document_hash):
    if not isinstance(preview,dict) or set(preview)!={'questions','signature'}:raise ValueError('Prévia inválida.')
    expected=_signature(token,workspace,document_hash,preview['questions'])
    if not isinstance(preview['signature'],str) or not hmac.compare_digest(preview['signature'],expected):raise ValueError('A prévia mudou; confira novamente.')
    entries=preview['questions']
    if not isinstance(answers,dict) or set(answers)!={str(q['id']) for q in entries} or any(type(x) is not bool for x in answers.values()):
        raise ValueError('Responda a todas as perguntas.')
    return dict(accepted=[q for q in entries if answers[str(q['id'])]],
                rejected=[q for q in entries if not answers[str(q['id'])]],
                requires_financial_reconciliation=True,requires_b3_verification=True)
