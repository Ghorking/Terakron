"""Até quatro entregas em memória; a resposta pública não aguarda SMTP."""
from threading import BoundedSemaphore,Thread
import logging

class RecoveryDelivery:
    _slots=BoundedSemaphore(4)
    @classmethod
    def submit(cls,action):
        if not cls._slots.acquire(blocking=False):return False
        def deliver():
            try:action()
            except Exception:logging.getLogger(__name__).warning('recovery_delivery_job_failed')
            finally:cls._slots.release()
        try:Thread(target=deliver,name='terakron-recovery-mail',daemon=True).start()
        except RuntimeError:
            cls._slots.release();return False
        return True
