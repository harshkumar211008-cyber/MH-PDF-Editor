"""Run each Qt test group in a separate process and save a test report."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from pathlib import Path
import hashlib
import json
import os
import re
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent


def main():
    stamp=datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    folder=ROOT/"test_reports"/stamp
    folder.mkdir(parents=True)
    def run(script):
        started=time.monotonic()
        try:
            process=subprocess.run([sys.executable,"-X","utf8","-X","faulthandler",str(script)],
                cwd=ROOT,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=180)
            output=process.stdout+process.stderr
            code=process.returncode
        except subprocess.TimeoutExpired:
            output="Test group exceeded its 180-second timeout."
            code=-1
        log=folder/(script.stem+".log")
        count=re.search(r"Ran ([0-9]+) tests?",output)
        if code==0 and (count is None or int(count[1])==0):
            code=2
            output+="\nNo completed unittest results were reported."
        log.write_text(output,encoding="utf-8")
        result={"group":script.name,"exit_code":code,"tests":int(count[1]) if count else None,
                "seconds":round(time.monotonic()-started,2),"log":str(log.relative_to(ROOT))}
        print(f"{'PASS' if code==0 else 'FAIL'}  {script.name}  {result['seconds']}s"+("\n"+output[-3000:] if code else ""),flush=True)
        return result
    # Each group is its own process, so a few can run side by side.
    with ThreadPoolExecutor(min(4,os.cpu_count() or 1)) as pool:
        results=list(pool.map(run,sorted(ROOT.glob("test_*.py"))))
    passed=bool(results) and all(result["exit_code"]==0 for result in results)
    summary={
        "utc":datetime.now(timezone.utc).isoformat(),
        "python":sys.version,
        "passed":passed,
        "total_tests":sum(result["tests"] or 0 for result in results),
        "groups":results,
        "source_sha256":{path.name:hashlib.sha256(path.read_bytes()).hexdigest()
                         for path in sorted(ROOT.glob("*.py"))},
    }
    (folder/"summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    print(f"{summary['total_tests']} tests across {len(results)} groups. Report saved to {folder}")
    return 0 if passed else 1


if __name__=="__main__":
    raise SystemExit(main())

