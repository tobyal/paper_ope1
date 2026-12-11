"""Start an explicit Round 2 command only once the requested card is available."""
import argparse
import os
import subprocess
import sys
import time


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--gpu",type=int,required=True)
    p.add_argument("--free",type=int,default=16000)
    p.add_argument("--util",type=int,default=25)
    p.add_argument("command",nargs=argparse.REMAINDER)
    args=p.parse_args()
    stable=0
    while stable<2:
        data=subprocess.check_output(["nvidia-smi","--query-gpu=index,memory.free,utilization.gpu",
            "--format=csv,noheader,nounits"],text=True)
        rows=[tuple(map(int,line.split(","))) for line in data.splitlines()]
        gpu=next(x for x in rows if x[0]==args.gpu)
        stable=stable+1 if gpu[1]>=args.free and gpu[2]<=args.util else 0
        print("ROUND2_GPU_AVAILABILITY",gpu,stable,flush=True)
        if stable<2:
            time.sleep(30)
    command=args.command[1:] if args.command and args.command[0]=="--" else args.command
    if not command:
        raise ValueError("Missing module command")
    raise SystemExit(subprocess.run([sys.executable,"-u","-m",*command],
                     env=os.environ|{"CUDA_VISIBLE_DEVICES":str(args.gpu)}).returncode)


if __name__=="__main__":
    main()
