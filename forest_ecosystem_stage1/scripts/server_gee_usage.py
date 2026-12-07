"""Read-only project compute monitoring; never persists tokens or authorization headers."""
import datetime as dt,json,sys
from pathlib import Path
from zoneinfo import ZoneInfo
sys.path.insert(0,str(Path(__file__).resolve().parent/'data_acquisition'))
import ee
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import AuthorizedSession,Request
from common import META,save_json,safe_error

def main():
    args=ee.oauth.get_credentials_arguments();args.pop('scopes',None)
    credentials=Credentials(None,**args);credentials.refresh(Request());session=AuthorizedSession(credentials)
    project='myproject-516718';now=dt.datetime.now(dt.timezone.utc);pacific=now.astimezone(ZoneInfo('America/Los_Angeles'))
    start=pacific.replace(day=1,hour=0,minute=0,second=0,microsecond=0).astimezone(dt.timezone.utc)
    result={'project':project,'checked_utc':now.isoformat(),'month_start_utc':start.isoformat(),'community_monthly_eecu_hours_published':150,
      'official_tier_source':'https://developers.google.com/earth-engine/guides/noncommercial_tiers','mutations_performed':False}
    try:
        url=f'https://monitoring.googleapis.com/v3/projects/{project}/metricDescriptors'
        r=session.get(url,params={'filter':'metric.type = starts_with("earthengine.googleapis.com/project/cpu/")'},timeout=(15,45))
        if r.status_code!=200:
            result.update(status='MONITORING_ACCESS_BLOCKED',http_status=r.status_code,error=safe_error(r.json().get('error',{}).get('message','Unknown response')))
        else:
            descriptors=r.json().get('metricDescriptors',[]);result['metric_descriptors']=descriptors;series=[]
            for metric in descriptors:
                kind=metric['type'];params={'filter':f'metric.type = "{kind}"','interval.startTime':start.isoformat(),'interval.endTime':now.isoformat(),
                    'aggregation.alignmentPeriod':'86400s','aggregation.perSeriesAligner':'ALIGN_SUM','aggregation.crossSeriesReducer':'REDUCE_SUM',
                    'aggregation.groupByFields':'metric.labels.workload_tag','pageSize':100000}
                while True:
                    response=session.get(f'https://monitoring.googleapis.com/v3/projects/{project}/timeSeries',params=params,timeout=(15,45));response.raise_for_status();obj=response.json()
                    for s in obj.get('timeSeries',[]):
                        total=sum(float(p['value'].get('doubleValue',p['value'].get('int64Value',0))) for p in s.get('points',[]))
                        series.append({'metric_type':kind,'metric_labels':s['metric'].get('labels',{}),'eecu_seconds':total,'eecu_hours':total/3600,'points':s.get('points',[])})
                    if not obj.get('nextPageToken'):break
                    params['pageToken']=obj['nextPageToken']
            result.update(status='READ_VERIFIED' if series else 'NO_METRICS_RETURNED_NOT_ZERO_USAGE',series=series,
                caution='Completed and in-progress metrics overlap; do not add metric types together. Monitoring may lag and failed computations are omitted from completed usage.')
    except Exception as exc:result.update(status='MONITORING_CHECK_FAILED',error=safe_error(exc))
    finally:session.close()
    save_json(META/'server_migration/gee_compute_usage.json',result)
    print(json.dumps({k:v for k,v in result.items() if k not in ['metric_descriptors','series']},indent=2))
    for row in result.get('series',[]):print(row['metric_type'],row['metric_labels'],row['eecu_hours'])

if __name__=='__main__':main()
