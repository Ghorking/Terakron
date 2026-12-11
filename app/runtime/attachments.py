"""Bounded PDF/JPEG receipts in SQLite: backups include bytes and reversible removal."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import BoundedSemaphore
import uuid
import warnings

sys.path.insert(0,str(Path(__file__).resolve().parent/'vendor'))
MAX_BYTES=2*1024*1024
VALIDATORS=BoundedSemaphore(2)


def validate_worker(raw,extension,*,pdf_password=None):
    if extension=='.pdf':
        sys.path.insert(0,str(Path(__file__).resolve().parent/'vendor'/'pypdf-caixa.zip'))
        from pypdf import PdfReader,filters
        from pypdf.generic import IndirectObject,DictionaryObject,ArrayObject
        filters.ZLIB_MAX_OUTPUT_LENGTH=8*1024*1024
        filters.LZW_MAX_OUTPUT_LENGTH=8*1024*1024
        filters.RUN_LENGTH_MAX_OUTPUT_LENGTH=8*1024*1024
        reader=PdfReader(io.BytesIO(raw),strict=True)
        try:
            if reader.is_encrypted:
                if pdf_password is None:
                    raise ValueError('PDF protegido por senha não é aceito.')
                if not reader.decrypt(pdf_password):
                    raise ValueError('A senha do PDF não confere.')
            if not 1<=len(reader.pages)<=200:raise ValueError('PDF deve ter de 1 a 200 páginas.')
            pending=[(reader.trailer,0)];seen=set();count=0
            forbidden={'/JS','/JavaScript','/Launch','/EmbeddedFiles','/RichMedia','/OpenAction','/AA','/XFA'}
            while pending:
                obj,depth=pending.pop();count+=1
                if count>20000 or depth>100:raise ValueError('PDF complexo demais para validar.')
                if isinstance(obj,IndirectObject):
                    key=(obj.idnum,obj.generation)
                    if key in seen:continue
                    seen.add(key);obj=obj.get_object()
                if isinstance(obj,DictionaryObject):
                    if forbidden.intersection(obj.keys()):raise ValueError('PDF com ações ou conteúdo incorporado não é aceito.')
                    pending.extend((v,depth+1) for v in obj.values())
                elif isinstance(obj,ArrayObject):pending.extend((v,depth+1) for v in obj)
            return 'application/pdf'
        finally:reader.close()
    from PIL import Image
    with warnings.catch_warnings():
        warnings.simplefilter('error',Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(raw),formats=['JPEG']) as image:
            if image.width*image.height>25000000:raise ValueError('JPEG deve ter até 25 megapixels.')
            image.verify()
        with Image.open(io.BytesIO(raw),formats=['JPEG']) as image:image.load()
    return 'image/jpeg'


class Attachments:
    def __init__(self,accounts):self.accounts=accounts

    @staticmethod
    def migrate(db):
        db.execute('CREATE TABLE IF NOT EXISTS attachments(id TEXT PRIMARY KEY,movement_id INTEGER REFERENCES movements(id),transfer_id INTEGER REFERENCES transfers(id),name TEXT NOT NULL,mime TEXT NOT NULL,sha256 TEXT NOT NULL,content BLOB NOT NULL,deleted INTEGER NOT NULL DEFAULT 0,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,CHECK((movement_id IS NULL)!=(transfer_id IS NULL)))')
        db.execute('CREATE INDEX IF NOT EXISTS attachments_parent ON attachments(movement_id,transfer_id)')

    @staticmethod
    def parent(db,data):
        movement,transfer=data.get('movement_id'),data.get('transfer_id')
        if (movement is None)==(transfer is None):raise ValueError('Informe um lançamento ou transferência.')
        value=transfer if transfer is not None else movement
        if type(value) is not int:raise ValueError('Registro inválido.')
        if transfer is not None:
            if not db.execute('SELECT 1 FROM transfers WHERE id=? AND deleted=0',(value,)).fetchone():raise ValueError('Transferência não encontrada ou excluída.')
        else:
            if not db.execute('SELECT 1 FROM movements WHERE id=? AND deleted=0 AND transfer_id IS NULL',(value,)).fetchone():raise ValueError('Lançamento não encontrado ou excluído. Anexe transferências pelo registro completo.')
        return 'transfer_id' if transfer is not None else 'movement_id',value

    @staticmethod
    def entry_parent(db, entry_id):
        if type(entry_id) is not int or not 1 <= entry_id <= 2**63-1:
            raise ValueError('Lançamento inválido.')
        row = db.execute('''SELECT movement_id,transfer_id FROM lifecycle_entries
            WHERE id=? AND deleted=0 AND realized_day IS NOT NULL''', (entry_id,)).fetchone()
        if not row:
            raise ValueError('Lançamento realizado indisponível.')
        return dict(movement_id=row[0],transfer_id=row[1])

    def remove_from_entry(self, entry_id, identity):
        with self.accounts.mutation() as db:
            from investment_purchase_receipts import remove
            if remove(db,entry_id,identity):
                return {'id':identity,'deleted':True}
            column, value = self.parent(db, self.entry_parent(db, entry_id))
            match = db.execute(f'SELECT deleted FROM attachments WHERE id=? AND {column}=?',
                               (identity, value)).fetchone()
            if not match:
                raise ValueError('Comprovante indisponível neste lançamento.')
            if not match[0]:
                db.execute('UPDATE attachments SET deleted=1 WHERE id=?', (identity,))
            return {'id':identity,'deleted':True}

    def list(self,data):
        with self.accounts.connect() as db:
            column,value=self.parent(db,data)
            return [dict(id=r[0],name=r[1],mime=r[2],size=r[3],deleted=bool(r[4]),created_at=r[5]) for r in db.execute(f'SELECT id,name,mime,length(content),deleted,created_at FROM attachments WHERE {column}=? ORDER BY created_at,id',(value,))]

    @staticmethod
    def prepare(data,*,pdf_password=None,pdf_pages=None):
        name=data.get('name');encoded=data.get('content')
        if not isinstance(name,str) or not 1<=len(name)<=120 or any(ord(c)<32 for c in name) or '/' in name or '\\' in name:raise ValueError('Nome do anexo inválido.')
        extension=Path(name).suffix.lower()
        if extension not in ('.pdf','.jpg','.jpeg'):raise ValueError('Anexe somente PDF ou JPEG.')
        if not isinstance(encoded,str) or len(encoded)>((MAX_BYTES+2)//3)*4:raise ValueError('Anexo deve ter até 2 MB.')
        try:raw=base64.b64decode(encoded,validate=True)
        except Exception:raise ValueError('Arquivo inválido.') from None
        if not raw or len(raw)>MAX_BYTES:raise ValueError('Anexo vazio ou maior que 2 MB.')
        if extension=='.pdf' and not raw.startswith(b'%PDF-') or extension!='.pdf' and not raw.startswith(b'\xff\xd8\xff'):raise ValueError('Conteúdo não corresponde ao formato do arquivo.')
        command=[sys.executable,str(Path(__file__).resolve()),'--validate',extension]
        worker_input=raw
        if pdf_password is not None and (extension!='.pdf' or not isinstance(pdf_password,str) or len(pdf_password)>256):
            raise ValueError('Confira a senha do PDF.')
        if pdf_pages is not None:
            if extension!='.pdf' or not isinstance(pdf_pages,(list,tuple)) or not 1<=len(pdf_pages)<=40:
                raise ValueError('Selecione as folhas da nota de corretagem.')
            command.append('--pdf-pages')
            worker_input=json.dumps(dict(password=pdf_password,pages=pdf_pages),ensure_ascii=True).encode('ascii')+b'\n'+raw
        elif pdf_password is not None:
            command.append('--pdf-password')
            worker_input=json.dumps(pdf_password,ensure_ascii=True).encode('ascii')+b'\n'+raw
        with VALIDATORS:
            try:
                result=subprocess.run(command,input=worker_input,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=8,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
                validation=json.loads(result.stdout)
                if result.returncode:raise ValueError(validation.get('error','Arquivo inválido.'))
                mime=validation['mime']
                if pdf_pages is not None:
                    raw=base64.b64decode(validation['content'],validate=True)
                    if len(raw)>MAX_BYTES or not raw.startswith(b'%PDF-'):
                        raise ValueError('A cópia da nota excedeu o limite de 2 MB ou não está legível.')
            except (subprocess.TimeoutExpired,json.JSONDecodeError,KeyError):raise ValueError('Arquivo inválido ou complexo demais para validar.') from None
        return name,mime,hashlib.sha256(raw).hexdigest(),raw

    @classmethod
    def insert(cls, db, parent, prepared):
        name,mime,digest,raw = prepared
        column,value = cls.parent(db,parent)
        total,active = db.execute(f'''SELECT count(*),coalesce(sum(deleted=0),0)
            FROM attachments WHERE {column}=?''', (value,)).fetchone()
        if total>=10 or active>=5:
            raise ValueError('Limite: 5 anexos ativos e 10 no histórico por lançamento.')
        if db.execute(f'SELECT 1 FROM attachments WHERE {column}=? AND sha256=?', (value,digest)).fetchone():
            raise ValueError('Este arquivo já está anexado. Se removido, restaure-o na lista.')
        identity = uuid.uuid4().hex
        db.execute(f'INSERT INTO attachments(id,{column},name,mime,sha256,content) VALUES (?,?,?,?,?,?)',
                   (identity,value,name,mime,digest,raw))
        return identity

    def upload(self,data):
        prepared = self.prepare(data)
        with self.accounts.write_lock:
            self.accounts.backups.create('antes-anexo')
            with self.accounts.mutation() as db:
                return self.insert(db,data,prepared)

    def fetch(self,identity):
        if not isinstance(identity,str):raise ValueError('Anexo inválido.')
        with self.accounts.connect() as db:
            row=db.execute('SELECT movement_id,transfer_id,name,mime,content,deleted FROM attachments WHERE id=?',(identity,)).fetchone()
            if not row or row[5]:raise ValueError('Anexo não encontrado.')
            self.parent(db,dict(movement_id=row[0],transfer_id=row[1]));return row[2:5]

    def change(self,data):
        identity,deleted=data.get('attachment_id'),data.get('deleted')
        if not isinstance(identity,str) or type(deleted) is not bool:raise ValueError('Anexo ou ação inválida.')
        with self.accounts.connect() as db:
            row=db.execute('SELECT movement_id,transfer_id FROM attachments WHERE id=?',(identity,)).fetchone()
            if not row:raise ValueError('Anexo não encontrado.')
            column,value=self.parent(db,dict(movement_id=row[0],transfer_id=row[1]))
            if not deleted and db.execute(f'SELECT count(*) FROM attachments WHERE {column}=? AND deleted=0 AND id!=?',(value,identity)).fetchone()[0]>=5:raise ValueError('Remova outro anexo antes de restaurar. Limite de 5 ativos.')
            db.execute('UPDATE attachments SET deleted=? WHERE id=?',(int(deleted),identity))


def copy_pdf_pages(raw, pages, password):
    """Build a new PDF from verified physical pages without the source catalog or annotations."""
    from pypdf import PdfReader, PdfWriter
    with PdfReader(io.BytesIO(raw),strict=True) as reader:
        protected=reader.is_encrypted
        if protected and not reader.decrypt(password):
            raise ValueError('A senha do PDF não confere.')
        if (not isinstance(pages,list) or not 1<=len(pages)<=40
                or any(type(index) is not int or not 0<=index<len(reader.pages) for index in pages)
                or sorted(set(pages))!=pages):
            raise ValueError('Confira a identificação das folhas da nota.')
        with PdfWriter() as writer:
            for index in pages:
                writer.add_page(reader.pages[index],excluded_keys=('/Annots','/B','/AF','/Metadata','/PieceInfo','/StructParents'))
            if protected:
                permissions=reader.user_access_permissions
                options={'permissions_flag':permissions} if permissions is not None else {}
                writer.encrypt(password,algorithm='AES-256',**options)
            output=io.BytesIO()
            writer.write(output)
    copied=output.getvalue()
    if len(copied)>MAX_BYTES:
        raise ValueError('A cópia da nota excede 2 MB.')
    return copied


if __name__=='__main__':
    try:
        pdf_pages = None
        if sys.argv[3:]==['--pdf-pages']:
            selection=json.loads(sys.stdin.buffer.readline(4096))
            password,pdf_pages=selection['password'],selection['pages']
        else:
            password=json.loads(sys.stdin.buffer.readline(4096)) if sys.argv[3:]==['--pdf-password'] else None
        raw=sys.stdin.buffer.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:raise ValueError('Arquivo maior que 2 MB.')
        mime=validate_worker(raw,sys.argv[2],pdf_password=password)
        result=dict(mime=mime)
        if pdf_pages is not None:
            if sys.argv[2]!='.pdf':raise ValueError('Selecione um PDF para separar as folhas.')
            copied=copy_pdf_pages(raw,pdf_pages,password)
            validate_worker(copied,'.pdf',pdf_password=password)
            result['content']=base64.b64encode(copied).decode('ascii')
        print(json.dumps(result))
    except Exception as error:
        print(json.dumps(dict(error=str(error) if isinstance(error,ValueError) else 'PDF/JPEG inválido ou danificado.')));sys.exit(1)
