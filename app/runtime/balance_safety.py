"""Confirmação vinculada à operação e ao saldo, sem salvar a prévia."""
import hashlib
import hmac
import json
import secrets
import time


class BalanceSafety:
    def __init__(self,accounts):
        self.accounts=accounts
        self.secret=secrets.token_bytes(32)

    def snapshot(self):
        accounts=self.accounts.list()
        movements=self.accounts.movements()
        result={}
        for a in accounts:
            days={}
            if a['initial_day']:
                days[a['initial_day']]=a['initial_cents']
                for m in movements:
                    if m['account_id']==a['id']:
                        days[m['day']]=days.get(m['day'],0)+m['cents']
            total=0;daily={}
            for day,value in sorted(days.items()):
                total+=value;daily[day]=total
            result[a['id']]=dict(name=a['name'],current=a['cents'],daily=daily)
        return result

    @staticmethod
    def warnings(before,after):
        warnings=[]
        for aid,a in after.items():
            old=before.get(aid,dict(current=0,daily={}))
            bad=None
            old_value=0
            new_value=0
            for day in sorted(set(old['daily'])|set(a['daily'])):
                new_value=a['daily'].get(day,new_value)
                old_value=old['daily'].get(day,old_value)
                if new_value<0 and new_value<old_value:
                    bad=dict(account=a['name'],day=day,cents=new_value)
                    break
            if bad is None and a['current']<0 and a['current']<old['current']:
                bad=dict(account=a['name'],day=None,cents=a['current'])
            if bad:
                warnings.append(bad)
        return warnings

    def signature(self,path,data,session,before,stamp):
        clean={k:v for k,v in data.items() if k!='_negative_confirmation'}
        body=json.dumps([path,clean,session,before,stamp],ensure_ascii=True,sort_keys=True,separators=(',',':')).encode()
        return hmac.new(self.secret,body,hashlib.sha256).hexdigest()

    def confirmation(self,path,data,session,before):
        stamp=str(int(time.time()))
        return stamp+'.'+self.signature(path,data,session,before,stamp)

    def valid(self,value,path,data,session,before):
        if not isinstance(value,str):
            return False
        try:
            stamp,digest=value.split('.',1)
            if not 0<=time.time()-int(stamp)<=300:
                return False
        except (ValueError,TypeError):
            return False
        return hmac.compare_digest(digest,self.signature(path,data,session,before,stamp))
