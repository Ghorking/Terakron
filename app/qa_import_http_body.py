import io,json
from beta_access_http import BetaAccessApp
body=json.dumps(dict(filename='qa.csv',content='YQ==',source='qa')).encode()
class Bounded(io.BytesIO):
 def read(self,size=-1):
  assert size==len(body),'Leitura ultrapassa o limite e pode bloquear HTTP'
  return super().read(size)
assert BetaAccessApp._import_body({'CONTENT_LENGTH':str(len(body)),'wsgi.input':Bounded(body)},'preview')['source']=='qa'
class Fragmented(io.BytesIO):
 def read(self,size=-1):
  assert 0<size<=len(body)-self.tell(),'Leitura fora de Content-Length'
  return super().read(min(size,5))

stream=Fragmented(body+b'corpo seguinte')
env={'CONTENT_LENGTH':str(len(body)),'wsgi.input':stream}
assert BetaAccessApp._import_body(env,'preview')['source']=='qa'
assert stream.tell()==len(body)
stream.seek(0)
assert BetaAccessApp._body(env,{'filename','content','source'})['source']=='qa'
assert stream.tell()==len(body)
print('APROVADO: corpos fragmentados são recompostos até Content-Length, com o corpo seguinte preservado.')
for env in [{'CONTENT_LENGTH':str(len(body)),'wsgi.input':io.BytesIO(body[:-1])},{'CONTENT_LENGTH':'9999999','wsgi.input':io.BytesIO()},{'CONTENT_LENGTH':str(len(body)),'HTTP_TRANSFER_ENCODING':'chunked','wsgi.input':io.BytesIO(body)}]:
 try:BetaAccessApp._import_body(env,'preview')
 except ValueError:pass
 else:raise AssertionError('Corpo inválido aceito')
print('APROVADO: leitura WSGI exata, corpo truncado/excessivo e transferência ambígua recusados.')
