from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).parent/'runtime'))
from daytrade_leitura_lote_candidata import selected_groups
groups=[(('01','2026-11-30'),['primeira']),(('02','2026-11-30'),['segunda'])]
assert selected_groups(groups,None)==groups
assert selected_groups(groups,['02@2026-11-30'])==groups[1:]
assert selected_groups(groups,['02@2026-11-30','01@2026-11-30'])==groups
for invalid in ([],{},'02@2026-11-30',[1],['99@2026-11-30'],['02@2026-11-30','02@2026-11-30']):
    try:selected_groups(groups,invalid)
    except ValueError:pass
    else:raise AssertionError(invalid)
print('APROVADO: seleção estrita, ordem do PDF, compatibilidade anterior e rejeição de seleção inválida.')
