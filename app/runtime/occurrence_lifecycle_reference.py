"""Consulta de vínculo sem dependência circular dos serviços de estados."""
def occurrence_reference(db,entry_id):
    row=db.execute('SELECT recurrence_id,transfer_recurrence_id,number FROM lifecycle_occurrences WHERE entry_id=?',(entry_id,)).fetchone()
    if not row:return None
    parent='transfer_recurrences' if row[1] else 'recurrences';rid=row[1] or row[0]
    plan=db.execute('SELECT active,count FROM '+parent+' WHERE id=?',(rid,)).fetchone()
    return dict(recurrence_id=rid,number=row[2],kind='transfer' if row[1] else 'income',active=bool(plan[0]),count=plan[1])
