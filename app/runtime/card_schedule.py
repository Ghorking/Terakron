"""Calendário efetivo único: revisões não apagam os cronogramas anteriores."""


class CardSchedule:
    @staticmethod
    def revised(db):
        return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='card_edit_commands'").fetchone())

    @staticmethod
    def sql(db):
        original = 'card_installments'
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='card_realizations'").fetchone():
            original = '''(SELECT o.* FROM card_installments o WHERE NOT EXISTS
                (SELECT 1 FROM card_realizations r WHERE r.purchase_id=o.purchase_id)
                UNION ALL SELECT * FROM card_realized_installments)'''
        if not CardSchedule.revised(db):
            return original
        return '''(SELECT o.* FROM ''' + original + ''' o WHERE NOT EXISTS(
            SELECT 1 FROM card_edit_versions v JOIN card_edit_commands c ON c.edit_id=v.id
            WHERE v.purchase_id=o.purchase_id)
            UNION ALL SELECT i.purchase_id,i.number,i.cents,i.closing,i.due
            FROM card_edit_installments i JOIN card_edit_versions v ON v.id=i.edit_id
            JOIN card_edit_commands c ON c.edit_id=v.id
            WHERE v.id=(SELECT max(v2.id) FROM card_edit_versions v2 JOIN card_edit_commands c2
                ON c2.edit_id=v2.id WHERE v2.purchase_id=v.purchase_id))'''

    @staticmethod
    def count_sql(db, alias='p'):
        if not CardSchedule.revised(db):
            return alias + '.installments'
        return '''COALESCE((SELECT v.installments FROM card_edit_versions v
            JOIN card_edit_commands c ON c.edit_id=v.id WHERE v.purchase_id=''' + alias + '''.id
            ORDER BY v.id DESC LIMIT 1),''' + alias + '.installments)'
