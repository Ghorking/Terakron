"""Dispatcher real, entrega bloqueada apenas por eventos locais fictícios."""
from threading import BoundedSemaphore,Event
from unittest.mock import patch
from recovery_delivery import RecoveryDelivery

class Isolated(RecoveryDelivery):_slots=BoundedSemaphore(4)
release=Event();started=[Event() for _ in range(4)]
def job(index):
    started[index].set();assert release.wait(5)
try:
    for i in range(4):assert Isolated.submit(lambda i=i:job(i))
    assert all(event.wait(2) for event in started)
    # Mesmo com entregas aguardando, a chamada pública já retornou; sem fila
    # ilimitada nem uma thread por solicitação sob abuso.
    assert not Isolated.submit(lambda:None)
finally:release.set()
class Fresh(RecoveryDelivery):_slots=BoundedSemaphore(1)
with patch('recovery_delivery.Thread.start',side_effect=RuntimeError('falha fictícia')):assert not Fresh.submit(lambda:None)
done=Event();assert Fresh.submit(done.set);assert done.wait(2)
print('APROVADO: resposta não espera entrega,limite4tarefas,sem fila ilimitada e slot recuperado após falha de partida. NenhumSMTP real utilizado.')
