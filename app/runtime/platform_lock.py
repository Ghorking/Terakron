"""Candidato de bloqueio por banco; Windows ensaiado, Linux ainda requer CI real."""
from pathlib import Path
import os

class DatabaseLock:
    def __init__(self,database):self.path=Path(database).with_suffix('.lock');self.file=None
    def __enter__(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.file=self.path.open('a+b')
        try:
            if os.name=='nt':
                import msvcrt
                if os.fstat(self.file.fileno()).st_size==0:self.file.write(b'0');self.file.flush()
                self.file.seek(0);msvcrt.locking(self.file.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            self.file.close();self.file=None
            raise RuntimeError('O banco já está aberto por outro processo.') from None
        return self
    def __exit__(self,*args):
        if self.file is None:return
        try:
            if os.name=='nt':
                import msvcrt
                self.file.seek(0);msvcrt.locking(self.file.fileno(),msvcrt.LK_UNLCK,1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(),fcntl.LOCK_UN)
        finally:self.file.close();self.file=None
