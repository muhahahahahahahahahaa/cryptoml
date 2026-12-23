import argparse
from . import report
p=argparse.ArgumentParser()
p.add_argument("--pilot",action="store_true")
p.add_argument("--partial",action="store_true")
args=p.parse_args()
report(args.pilot,not args.partial)
