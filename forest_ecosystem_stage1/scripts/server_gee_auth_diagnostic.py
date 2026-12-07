"""Credential validity diagnostic; prints only whitelisted OAuth error codes."""
import json
import ee.oauth
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

args=ee.oauth.get_credentials_arguments()
report={'has_refresh_token':bool(args.get('refresh_token')),'has_client_id':bool(args.get('client_id'))}
try:
    c=Credentials(None,**args);c.refresh(Request());report['refresh']='PASS'
except Exception as e:
    report['refresh']='FAIL';report['exception_type']=type(e).__name__
    for arg in e.args:
        if isinstance(arg,dict):
            for k in ['error','error_subtype']:
                if k in arg:report[k]=arg[k]
    report['recognized_reason']=[s for s in ['invalid_grant','invalid_client','unauthorized_client','expired','revoked','invalid_scope','invalid_rapt'] if s in str(e).lower()]
print(json.dumps(report))
if report.get('error')=='invalid_scope':
    # Omitting requested scopes reuses the scopes already granted to this token;
    # it does not request additional access or modify the credential file.
    args.pop('scopes',None)
    check={'mode':'reuse_existing_granted_scopes_without_requesting_extra_scopes'}
    try:
        c=Credentials(None,**args);c.refresh(Request());check['refresh']='PASS'
        import ee
        ee.Initialize(credentials=c,project='myproject-516718')
        check['era5_1981_january_count']=ee.ImageCollection('ECMWF/ERA5_LAND/DAILY_AGGR').filterDate('1981-01-01','1981-02-01').size().getInfo()
        check['initialize']='PASS'
    except Exception as e:
        check['status']='FAIL';check['exception_type']=type(e).__name__
        check['recognized_reason']=[s for s in ['invalid_grant','invalid_client','unauthorized_client','expired','revoked','invalid_scope','insufficient','permission'] if s in str(e).lower()]
    print(json.dumps(check))
