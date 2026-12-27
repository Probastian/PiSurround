import os, subprocess
def test_dsp(tmp_path):
    h = os.path.dirname(os.path.abspath(__file__)); b = tmp_path/"d"
    subprocess.run(["gcc","-O2",f"-I{h}/../engine",f"{h}/test_dsp.c",f"{h}/../engine/dsp.c","-lm","-o",b], check=True)
    r = subprocess.run([b], capture_output=True, text=True); assert r.returncode == 0, r.stdout
