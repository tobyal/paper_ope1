"""Initialize GEE with the user's existing granted scopes; never logs credentials."""
import ee
import time,os
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
_CREDENTIALS=None

def install_gee_http_transport():
    """Cover legacy D6 native GETs with the same limiter and finite telemetry."""
    import common,requests
    from urllib.parse import urlsplit
    from stage1c_throttle import slot,rate,event,status_of,reduce_limit,backoff
    if getattr(common.request,'_forest_gee_http_limited',False):return
    original=common.request
    def measured(method,url,**kwargs):
        if method.upper()!='GET' or urlsplit(url).hostname not in ['earthengine.googleapis.com','earthengine-highvolume.googleapis.com']:
            return original(method,url,**kwargs)
        endpoint='https://'+urlsplit(url).hostname
        proxy=common.CFG.get('http_proxy')
        # The proxy is already verified; avoid an extra empty TCP probe on
        # every real request, which defeats connection reuse.
        kwargs.setdefault('timeout',(20,120));kwargs.setdefault('proxies',{'http':proxy,'https':proxy} if proxy else None)
        with slot('gee'):
            for attempt in range(3):
                rate('gee');started=time.monotonic();response=None
                try:
                    response=common.HTTP_SESSION.request(method,url,**kwargs);response.raise_for_status()
                    event('gee','legacy_native_download',endpoint,time.monotonic()-started,True,response.status_code,attempt,len(response.content))
                    return response
                except requests.RequestException as exc:
                    status=status_of(exc);event('gee','legacy_native_download',endpoint,time.monotonic()-started,False,status,attempt)
                    retry=response.headers.get('Retry-After') if response is not None else None
                    if response is not None:response.close()
                    if status==429:reduce_limit('gee','HTTP 429 native GET')
                    if attempt==2 or status not in [0,408,429,500,502,503,504]:raise
                    backoff(attempt+2,retry)
    measured._forest_gee_http_limited=True;common.request=measured

def initialize(project='myproject-516718'):
    global _CREDENTIALS
    install_gee_http_transport()
    from stage1c_throttle import slot,rate,event,status_of,reduce_limit,backoff
    endpoint=os.environ.get('FOREST_GEE_ENDPOINT','https://earthengine.googleapis.com')
    if not getattr(ee.data,'_forest_measured_calls',False):
        original=ee.data._execute_cloud_call
        def measured(call,num_retries=None):
            endpoint=os.environ.get('FOREST_GEE_ENDPOINT','https://earthengine.googleapis.com')
            with slot('gee'):
                for attempt in range(3):
                    rate('gee');started=time.monotonic()
                    try:
                        result=original(call,num_retries=0)
                        event('gee','api',endpoint,time.monotonic()-started,True,200,attempt);return result
                    except Exception as exc:
                        status=status_of(exc);event('gee','api',endpoint,time.monotonic()-started,False,status,attempt)
                        if status==429:reduce_limit('gee','HTTP 429')
                        if attempt==2 or status not in [0,408,429,500,502,503,504]:raise
                        backoff(attempt)
        ee.data._execute_cloud_call=measured;ee.data._forest_measured_calls=True
    arguments=ee.oauth.get_credentials_arguments()
    # The remote notebook credentials contain a scope list that the token
    # endpoint rejects as invalid_scope. An unscoped refresh retains the scopes
    # the user actually granted, requesting no new permissions.
    arguments.pop('scopes',None)
    credentials=_CREDENTIALS or Credentials(None,**arguments)
    with slot('gee'):
        if not credentials.valid:
            for attempt in range(3):
                rate('gee');started=time.monotonic()
                try:
                    credentials.refresh(Request())
                    event('gee','credential_refresh',endpoint,time.monotonic()-started,True,200,attempt);break
                except Exception as exc:
                    status=status_of(exc);event('gee','credential_refresh',endpoint,time.monotonic()-started,False,status,attempt)
                    if attempt==2 or status not in [0,408,429,500,502,503,504] or any(s in str(exc).lower() for s in ['invalid_grant','invalid_scope']):raise
                    backoff(attempt)
        _CREDENTIALS=credentials
        # SDK discovery construction performs network I/O outside its measured
        # execute hook. Bound and measure these failures separately as well.
        for attempt in range(3):
            rate('gee');started=time.monotonic()
            try:
                ee.Initialize(credentials=credentials,project=project,opt_url=endpoint)
                event('gee','discovery_initialize',endpoint,time.monotonic()-started,True,200,attempt);break
            except Exception as exc:
                status=status_of(exc);event('gee','discovery_initialize',endpoint,time.monotonic()-started,False,status,attempt)
                if attempt==2 or status not in [0,408,429,500,502,503,504] or any(s in str(exc).lower() for s in ['invalid_grant','invalid_scope','permission','unauthenticated']):raise
                backoff(attempt+2)
    ee.data.setDeadline(120000)

def download_native(image,parameters,wait_for_pause=False):
    """All native exports share one project-wide adaptive interactive limiter."""
    from common import ROOT,HTTP_SESSION,proxies
    from stage1c_throttle import slot,rate,event,status_of,reduce_limit,backoff
    state=ROOT/'data/processed/final_research_dataset_v1/quality_control'
    while wait_for_pause and (state/'pause_climate_for_source_validation.request').exists():time.sleep(2)
    endpoint=os.environ.get('FOREST_GEE_ENDPOINT','https://earthengine.googleapis.com')
    with slot('gee'):
        url=image.getDownloadURL(parameters)
        for attempt in range(3):
            rate('gee');started=time.monotonic()
            try:
                with HTTP_SESSION.get(url,proxies=proxies(url),timeout=(20,120)) as response:
                    response.raise_for_status();payload=response.content
                event('gee','native_download',endpoint,time.monotonic()-started,True,200,attempt,len(payload));return payload
            except Exception as exc:
                status=status_of(exc);event('gee','native_download',endpoint,time.monotonic()-started,False,status,attempt)
                if status==429:reduce_limit('gee','HTTP 429')
                if attempt==2 or status not in [0,408,429,500,502,503,504]:raise
                retry=getattr(getattr(exc,'response',None),'headers',{}).get('Retry-After');backoff(attempt,retry)
