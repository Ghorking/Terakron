"""Fila limitada de sugestões locais, sem gravar PDFs ou respostas."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import Lock
import hmac,json,time
import investment_notes
import note_ai_repair
from ia_servico_candidata import preview

_queue=ThreadPoolExecutor(max_workers=1,thread_name_prefix='nota-perguntas')
_lock=Lock()
_jobs={}

def request(content,password,account,note_index,token,workspace):
    if not note_ai_repair.enabled():raise ValueError('A IA local não está disponível neste ambiente.')
    if type(account) is not int or account<1 or type(note_index) is not int or not 1<=note_index<=100:
        raise ValueError('Confira a conta e a nota selecionadas.')
    if not isinstance(content,str) or len(content)>2*1024*1024*4//3+8 or (password is not None and (not isinstance(password,str) or len(password)>256)):
        raise ValueError('Confira o arquivo selecionado.')
    identity=json.dumps([workspace,account,note_index,sha256(content.encode()).hexdigest()],separators=(',',':')).encode()
    key=hmac.new(token.encode(),identity,sha256).hexdigest()
    def run():
        selection={}
        def select(pages):
            groups=investment_notes.group_xp_note_pages(pages)
            if note_index>len(groups):raise ValueError('Nota não encontrada no PDF.')
            (number,day),selected=groups[note_index-1]
            selection.update(pages=selected,number=number,day=day,total=len(groups))
            return groups[note_index-1][1]
        def read(pages):
            import note_conference
            note=investment_notes.prepare_note_pages(pages,'0'*64,account,token,workspace,review_day_trades=True)
            note_conference.review(note,{},token,workspace)
            if note.get('review',{}).get('pending'):
                raise ValueError('Há ticker pendente de conferência.')
            return note
        context=workspace+':'+str(account)+':'+str(note_index)
        # 07/12/2026: a seleção de campos manda linhas e referências; 4096 de contexto e 150 de saída cortavam a resposta.
        model=lambda prompt,schema:note_ai_repair.model_reply(prompt,schema,num_ctx=16384,num_predict=600,timeout=300)
        proposal=preview(content,password,token,context,read,model,select_pages=select)
        from ia_leitura_editavel import draft
        import base64
        digest=sha256(base64.b64decode(content,validate=True)).hexdigest()
        editable=draft(**selection,questions=proposal['questions'],digest=digest,token=token,
                       workspace=workspace,account=account,index=note_index)
        return dict(proposal=proposal,editable=editable)
    with _lock:
        now=time.monotonic()
        for expired,(started,future) in list(_jobs.items()):
            if future.done() and now-started>600:del _jobs[expired]
        entry=_jobs.get(key)
        if not entry:
            if any(not future.done() for _,future in _jobs.values()):raise ValueError('A IA está conferindo outra nota. Tente novamente em instantes.')
            if len(_jobs)>=8:del _jobs[next(iter(_jobs))]
            _jobs[key]=(now,_queue.submit(run))
            return {'waiting':True}
        future=entry[1]
        if not future.done():return {'waiting':True}
        del _jobs[key]
    return dict(waiting=False,**future.result())
