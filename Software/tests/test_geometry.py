"""Distances <-> positions, as the web page calculates them (control/static/room.js), without a browser. Needs node."""
import json, re, shutil, subprocess
from pathlib import Path
import pytest
JS = (Path(__file__).resolve().parent.parent/"control/static/room.js").read_text()
CHECK = r"""
const assert=require("assert"),near=(a,b,e=.002)=>assert(Math.abs(a-b)<e,a+" is not "+b);
const R=()=>({width:4.5,depth:4,listener:[2.25,2.6],speakers:{FL:[1,.4],FR:[3.5,.4],FC:[2.25,.35],LFE:[.5,.4],RL:[.8,3.6],RR:[3.7,3.6]}}),put=(r,p)=>{Object.assign(r.speakers,p.to);return r};
near(toNum("2,5"),2.5);near(toNum(" 2.5 "),2.5);for(const x of["","abc","-1","1,2,3","1e3","NaN"])assert(isNaN(toNum(x)),x);
let r=R(),p=GEO.place(r,"RL","me",1.5,null);assert(p.fits&&Object.keys(p.to).join()==="RL");near(GEO.dist(put(r,p),"RL","me"),1.5);near(GEO.angle(r,"RL"),GEO.angle(R(),"RL"));
r=R();p=GEO.place(r,"FL","FR",3.1,"FL");near(p.to.FL[0],.7);near(p.to.FR[0],3.8);near(p.to.FL[1],.4);
assert.deepEqual(GEO.movers("FL","RL",null),["RL"]);assert.deepEqual(GEO.movers("FL","RL","FL"),["FL"]);assert.deepEqual(GEO.movers("me","RL","me"),["RL"]);
for(const[a,b,d]of[["RR","me",4],["FL","me",9],["FL","FR",6],["LFE","RR",12]]){r=R();p=GEO.place(r,a,b,d,a);assert(!p.fits&&p.max<d);const q=GEO.tidy(p.room);near(GEO.dist(q,a,b),d);assert(!GEO.outside(q).length&&q.width>=4.5&&q.depth>=4);near(GEO.dist(q,"FC","me"),GEO.dist(R(),"FC","me"));assert(GEO.place(R(),a,b,p.max,a).fits)}
r=R();r.speakers.FC=[...r.listener];p=GEO.place(r,"FC","me",1,null);near(GEO.dist(put(r,p),"FC","me"),1);
r=R();r.speakers.FL=[.6,.5];p=GEO.mirror(r);near(p.speakers.FR[0],3.9);near(p.speakers.FR[1],.5);assert.deepEqual(GEO.hints(R()),[]);r=R();r.speakers.RL=[.5,1];assert.equal(GEO.hints(r)[0][2],"front");
r=R();r.width=3;assert.deepEqual(GEO.outside(r).sort(),["FR","RR"]);
"""
@pytest.mark.skipif(not shutil.which("node"), reason="node is missing")
def test_distances_and_positions():
    head = JS[:JS.index("function roomEditor()")]; assert "const GEO=" in head
    r = subprocess.run(["node", "-e", 'const CH=["FL","FC","FR","RL","RR","LFE"];' + head.replace('"use strict";', "") + CHECK], capture_output=True, text=True); assert r.returncode == 0, r.stderr[-800:]
