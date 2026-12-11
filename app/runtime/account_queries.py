"""Candidate read adapter reusing the application's existing account listing.

The domain method is injected by trusted bootstrap, never by an HTTP caller.
No constructor/migration of Accounts is run against the request-selected path.
"""
from types import SimpleNamespace

class StatementFilterError(ValueError):
    pass


class AccountQueries:
    def __init__(self,authorized_finance,domain_list):
        self.finance=authorized_finance;self.domain_list=domain_list

    def list(self,session_token,workspace):
        view=SimpleNamespace(connect=lambda:self.finance.connection(session_token,workspace))
        return self.domain_list(view)
