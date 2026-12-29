"""Write small, non-proprietary input fixtures to a new directory."""
import argparse
import json
from pathlib import Path

from test_arm_modeldoc import fixture as sample_arm
from test_chain_modeldoc import fixture as sample_chain
from test_phase_audit import fixture as sample_phase


def samples():
    source = dict(vertices=[dict(piece="strip",source_id=4,position=[0.,1.,0.],
                               weights=dict(a=3,b=1),outline_offset=[0,0,.01])])
    decoded = dict(vertices=[dict(piece="strip",source_id=4,position=[0.,1.,z],
                                weights=dict(a=.75,b=.25),shell=(z>0)) for z in (0,.01)])
    axis = [[1,0,0],[0,1,0],[0,0,1]]
    frames=[]
    for i in range(8):
        frames.append(dict(t=i,holding=(i!=4),shoulder=[i,0,0],elbow=[i+1,0,0],
                           wrist=[i+1,1,0],goal=[i+1,1,0],
                           weapon=dict(origin=[i,0,0],basis=axis)))
    stream=dict(id="world/sample/walk/R",lengths=[1,1],frames=frames)
    grip=dict(units="Source",limits=dict(length_ratio=.0001,contact=.03,slip=.03),streams=[stream])
    return dict(source=source, decoded=decoded, grip=grip, arm=sample_arm(),
                chain=sample_chain(),phase=sample_phase())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    dest=p.parse_args().output
    if dest.exists():
        p.error("Choose a new directory")
    dest.mkdir(parents=True,exist_ok=False)
    for name, doc in samples().items():
        with (dest/(name+".json")).open("x",encoding="utf-8") as f:
            json.dump(doc,f,indent=2,allow_nan=False)
            f.write("\n")


if __name__=="__main__":
    main()
