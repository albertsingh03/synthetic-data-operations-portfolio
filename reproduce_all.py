"""Rebuild the five synthetic data demos locally. No external services are used."""
from pathlib import Path
import argparse
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
COMMANDS = [
 ('01_catalogue','generate_and_clean.py'),
 ('02_dashboard','reproduce.py'),
 ('03_forecast','reproduce.py'),
 ('04_extraction','generate_and_extract.py'),
 ('05_routing','build_demo.py'),
]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--python',default=sys.executable,help='Python executable with the recorded dependencies')
    args=parser.parse_args()
    results=[]
    for folder,script in COMMANDS:
        directory=ROOT/'projects'/folder
        process=subprocess.run([args.python,script],cwd=directory,capture_output=True,text=True)
        results.append({'project':folder,'exit_code':process.returncode,'stdout':process.stdout[-2000:],'stderr':process.stderr[-2000:]})
        print(folder, 'PASS' if process.returncode==0 else 'FAIL')
        if process.returncode:
            print(process.stderr[-2000:]);break
    (ROOT/'reproduction_run.json').write_text(json.dumps({'results':results},indent=2)+'\n')
    return 0 if len(results)==5 and all(x['exit_code']==0 for x in results) else 1

if __name__=='__main__': raise SystemExit(main())
