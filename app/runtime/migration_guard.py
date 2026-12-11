"""Conferência transacional de todos os dados anteriores à migração."""
import hashlib


class MigrationGuard:
    APPEND_ONLY={'audit_log','card_members','card_purchase_members','card_fixed_rules'}

    @staticmethod
    def quote(name):return '"'+name.replace('"','""')+'"'

    @classmethod
    def columns(cls,db,name):
        # table_info omits generated columns, including stored values in extensions.
        return [column[1] for column in db.execute('PRAGMA table_xinfo('+cls.quote(name)+')') if column[6]!=1]

    @classmethod
    def digest(cls,db,name,columns,maximum=None):
        fields=','.join(cls.quote(c) for c in columns)
        query='SELECT '+fields+' FROM '+cls.quote(name)
        if maximum is not None:query+=' WHERE rowid<=?'
        query+=' ORDER BY '+','.join(cls.quote(c)+' COLLATE BINARY' for c in columns)
        cursor=db.execute(query,() if maximum is None else (maximum,));count=0;digest=hashlib.sha256()
        while True:
            rows=cursor.fetchmany(256)
            if not rows:break
            for row in rows:
                raw=repr(row).encode('utf-8');digest.update(len(raw).to_bytes(8,'big'));digest.update(raw);count+=1
        return count,digest.hexdigest()

    @classmethod
    def capture(cls,db,target_card_version=14):
        tables={}
        for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            columns=cls.columns(db,name)
            if name=='card_schema':columns=[c for c in columns if c!='version']
            maximum=db.execute('SELECT COALESCE(max(rowid),0) FROM '+cls.quote(name)).fetchone()[0] if name in cls.APPEND_ONLY else None
            tables[name]=(columns,maximum,cls.digest(db,name,columns,maximum))
        card=db.execute('SELECT id,version FROM card_schema ORDER BY id').fetchall()
        sequence=dict(db.execute('SELECT name,seq FROM sqlite_sequence')) if db.execute("SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'").fetchone() else {}
        return dict(tables=tables,card=card,target=target_card_version,sequence=sequence,
                    user_version=db.execute('PRAGMA user_version').fetchone()[0],application_id=db.execute('PRAGMA application_id').fetchone()[0])

    @classmethod
    def verify(cls,db,before):
        for name,(columns,maximum,digest) in before['tables'].items():
            current=set(cls.columns(db,name))
            if not set(columns)<=current or cls.digest(db,name,columns,maximum)!=digest:
                raise RuntimeError('Migração alterou dados anteriores: '+name)
        card=db.execute('SELECT id,version FROM card_schema ORDER BY id').fetchall()
        if [r[0] for r in card]!=[r[0] for r in before['card']] or any(not old<=new<=before['target'] for (_,old),(_,new) in zip(before['card'],card)):
            raise RuntimeError('Revisão do esquema do cartão inesperada.')
        if before['sequence']:
            after=dict(db.execute('SELECT name,seq FROM sqlite_sequence'))
            if any(after.get(name,-1)<seq for name,seq in before['sequence'].items()):raise RuntimeError('Sequência de identidade regrediu.')
        if db.execute('PRAGMA user_version').fetchone()[0]!=before['user_version'] or db.execute('PRAGMA application_id').fetchone()[0]!=before['application_id']:
            raise RuntimeError('Metadados do banco mudaram sem contrato.')
        if db.execute('PRAGMA foreign_key_check').fetchall() or db.execute('PRAGMA integrity_check').fetchone()!=('ok',):
            raise RuntimeError('Integridade da migração inválida.')
