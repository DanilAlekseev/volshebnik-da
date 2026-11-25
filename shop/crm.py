"""RetailCRM API v5 pilot adapter. Disabled until account/roles are checked.
No supplier access or inbound writes are enabled by this outbound pilot.
"""
import json
from datetime import timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen, HTTPRedirectHandler, build_opener
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from .models import CRMJob


class CRMError(Exception): pass

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): raise CRMError('redirect_rejected')


class RetailCRM:
    def __init__(self):
        self.base=settings.RETAILCRM_URL.rstrip('/')
        url=urlsplit(self.base)
        if url.scheme!='https' or not url.hostname or not url.hostname.endswith(('.retailcrm.ru','.retailcrm.pro')) or url.username or url.password or url.port not in (None,443) or url.path or url.query or url.fragment:
            raise CRMError('invalid_endpoint')
        if not settings.RETAILCRM_API_KEY or not settings.RETAILCRM_SITE: raise CRMError('missing_config')
    def request(self,method,path,data=None,missing=False):
        params={'apiKey':settings.RETAILCRM_API_KEY,'site':settings.RETAILCRM_SITE,**(data or {})}
        encoded=urlencode(params).encode()
        url=self.base+'/api/v5/'+path
        req=Request(url+('?' + encoded.decode() if method=='GET' else ''),data=encoded if method=='POST' else None,method=method)
        try:
            with build_opener(NoRedirect).open(req,timeout=15) as response:
                payload=json.loads(response.read(2_000_000))
        except HTTPError as exc:
            if missing and exc.code==404: return None
            raise CRMError('http_'+str(exc.code)) from None
        except (URLError,TimeoutError,OSError): raise CRMError('connection') from None
        except (ValueError,TypeError): raise CRMError('invalid_response') from None
        if not isinstance(payload,dict) or not payload.get('success'): raise CRMError('api_rejected')
        return payload
    def upsert_inquiry(self,inquiry):
        # Central club-only store: never give production partners access to this shared record.
        external='volsh-inquiry-'+str(inquiry.pk)
        old=self.request('GET','orders/'+external,{'by':'externalId'},missing=True)
        if old: return old['order']['id']
        lines=[f'Сайт: {inquiry.pk}',f'Тип: {inquiry.request_type}',f'Источник: {inquiry.source_path}',inquiry.message]
        lines += [f'UID {item.product_uid} · {item.title}\nПожелания: {item.note}' for item in inquiry.items.all()]
        lines += [f'{key}: {value}' for key,value in inquiry.gift_context.items()]
        order={'externalId':external,'firstName':inquiry.full_name,'email':inquiry.email,
               'customerComment':'\n\n'.join(lines),'status':settings.RETAILCRM_INITIAL_STATUS}
        if settings.RETAILCRM_ORDER_METHOD: order['orderMethod']=settings.RETAILCRM_ORDER_METHOD
        result=self.request('POST','orders/create',{'order':json.dumps(order,ensure_ascii=False)})
        return result['id']


def deliver_job(pk,adapter=None):
    with transaction.atomic():
        job=CRMJob.objects.select_for_update(skip_locked=True).filter(pk=pk).select_related('inquiry').first()
        if not job or job.state=='sent': return False
        if not settings.RETAILCRM_ENABLED or not settings.RETAILCRM_ACCOUNT_VERIFIED:
            job.state='blocked';job.error_code='account_not_verified';job.save(update_fields=['state','error_code']);return False
        if job.inquiry.synthetic and not settings.RETAILCRM_ALLOW_SYNTHETIC:
            job.state='blocked';job.error_code='synthetic_disabled';job.save(update_fields=['state','error_code']);return False
        job.attempts+=1
        try:
            remote=(adapter or RetailCRM()).upsert_inquiry(job.inquiry)
            if not isinstance(remote,int) or remote<=0: raise CRMError('invalid_remote_id')
        except CRMError as exc:
            job.state='failed';job.error_code=str(exc)[:80];job.retry_at=timezone.now()+timedelta(minutes=min(60,2**min(job.attempts,6)))
        except (KeyError,TypeError,ValueError):
            job.state='failed';job.error_code='invalid_response';job.retry_at=timezone.now()+timedelta(minutes=15)
        else:
            job.state='sent';job.error_code='';job.remote_id=remote;job.last_success_at=timezone.now();job.retry_at=None
        job.save();return job.state=='sent'
