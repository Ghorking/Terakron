"""Protótipo P32 de autorização revalidada; não autentica sessões HTTP."""
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

@dataclass(frozen=True)
class Context:
    user_id:int
    workspace_id:str

class TenantPolicy:
    PERMISSIONS={'owner':frozenset(('read','write','manage')),'editor':frozenset(('read','write')),'reader':frozenset(('read',))}
    def __init__(self,root,memberships):
        self.root=Path(root).resolve(strict=True)
        if not self.root.is_dir():raise ValueError('Raiz de ambientes inválida.')
        self.memberships=memberships
    @staticmethod
    def workspace(value):
        if not isinstance(value,str):raise PermissionError('Ambiente indisponível.')
        try:parsed=UUID(value)
        except ValueError:raise PermissionError('Ambiente indisponível.') from None
        if parsed.version!=4 or str(parsed)!=value:raise PermissionError('Ambiente indisponível.')
        return value
    def resolve(self,authenticated_user_id,workspace_id,action):
        if type(authenticated_user_id) is not int or authenticated_user_id<1:raise PermissionError('Sessão inválida.')
        workspace_id=self.workspace(workspace_id)
        role=self.memberships.get((authenticated_user_id,workspace_id))
        if action not in self.PERMISSIONS.get(role,()):raise PermissionError('Acesso negado.')
        return Context(authenticated_user_id,workspace_id)
    def path(self,context,action):
        # Revalidar inclusive após revogação; um contexto antigo não preserva o acesso.
        self.resolve(context.user_id,context.workspace_id,action)
        folder=self.root/context.workspace_id
        if folder.is_symlink() or folder.resolve().parent!=self.root:raise PermissionError('Ambiente indisponível.')
        target=folder/'financeiro.sqlite3'
        if target.is_symlink() or target.resolve().parent!=folder.resolve():raise PermissionError('Banco indisponível.')
        return target
