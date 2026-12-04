import argparse
from .config import load
from .pipeline import Pipeline,STAGES

def main():
    parser=argparse.ArgumentParser(description='EcoFM-RAG-CF: real and synthetic strictly isolated')
    parser.add_argument('stage',choices=STAGES+['run'])
    parser.add_argument('--config',required=True)
    parser.add_argument('--resume',action='store_true')
    args=parser.parse_args(); runner=Pipeline(load(args.config),resume=True)
    end=STAGES.index(args.stage) if args.stage!='run' else len(STAGES)-1
    blocked=False
    for stage in STAGES[:end+1]:
        if blocked and stage!='report':
            runner.manifest['stages'].setdefault(stage,{'status':'BLOCKED','reason':'Prerequisite stage failed/blocked'})
            runner.save_manifest(); continue
        if not runner.stage(stage): blocked=True
    if blocked and args.stage!='report':
        # Partial-run status report remains mandatory, even after missing real inputs.
        if hasattr(runner,'do_report'): runner.stage('report')
        raise SystemExit(2)

if __name__=='__main__': main()
