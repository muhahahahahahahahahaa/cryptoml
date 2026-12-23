from . import verify
import argparse
p=argparse.ArgumentParser()
p.add_argument("--pilot",action="store_true")
verify(p.parse_args().pilot)
