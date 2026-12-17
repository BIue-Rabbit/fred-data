"""Inspect exact archive metadata, not assumptions about data redistribution.
Read-only, no historical dataset files downloaded from Dataverse.
"""
import json
from urllib.request import Request,urlopen
from urllib.parse import urlencode

DOI='10.7910/DVN/RSAYV5'

def get(url):
    with urlopen(Request(url,headers={'Accept':'application/json','User-Agent':'FredResearch/1.0'}),timeout=45) as r:
        return json.load(r)

def main():
    try:
        j=get('https://dataverse.harvard.edu/api/datasets/:persistentId/?'+urlencode({'persistentId':'doi:'+DOI}))
        v=j['data']['latestVersion']; citation=v.get('metadataBlocks',{}).get('citation',{}).get('fields',[])
        title=next((x.get('value') for x in citation if x.get('typeName')=='title'),None)
        print('Dataverse DOI',DOI,'title:',title)
        print('Version:',v.get('versionNumber'),v.get('versionMinorNumber'),'state:',v.get('versionState'))
        print('Licence:',json.dumps(v.get('license'),ensure_ascii=False))
        print('Terms of use:',str(v.get('termsOfUse',''))[:1500])
        for f in v.get('files',[]):
            d=f.get('dataFile',{})
            print(json.dumps({'id':d.get('id'),'name':d.get('filename'),'type':d.get('contentType'),
                 'bytes':d.get('filesize'),'restricted':f.get('restricted'),'description':str(d.get('description',''))[:300]}))
    except Exception as e: print('Dataverse metadata unavailable:',type(e).__name__,str(e)[:150])
    for repo in ('SahilMotyar/bwf-match-data','wywyWang/CoachAI-Projects'):
        try:
            j=get('https://api.github.com/repos/'+repo)
            print(repo,'repository licence:',json.dumps(j.get('license')))
            print('README/data-specific terms still require review; repo label alone is insufficient.')
        except Exception as e: print(repo,'metadata unavailable:',type(e).__name__)

if __name__=='__main__': main()
