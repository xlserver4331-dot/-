"""Compare synchronized projected hands against predictions from the weapon.

Each series represents one view, movement and continuous two-handed hold.
A sample offset is not necessarily one render frame. Deliberate phase shifts
measure test sensitivity, not the exact millisecond latency of an engine.
"""
import argparse
import json
import math
from pathlib import Path
import sys

from grip_audit import number, require


def point(pair):
    require(isinstance(pair,list) and len(pair)==2, "Expected a pixel pair")
    return tuple(map(number,pair))


def positions(pair):
    require(isinstance(pair,list) and len(pair)==2, "Use right, left order")
    return tuple(point(p) for p in pair)


def rms(values):
    return math.sqrt(math.fsum(x*x for x in values)/len(values))


def compare(doc, min_motion, max_error, max_projection, min_separation):
    """All distances are pixels. Use identical inner samples for phase comparisons."""
    require(number(min_motion)>0 and number(max_error)>0 and number(max_projection)>0 and
            number(min_separation)>1, "Supply nontrivial limits")
    results=[]
    seen=set()
    for group in doc["series"]:
        frames=group["frames"]
        require(len(frames)>=4 and frames[0]["stage"]=="rest","Include a rest baseline and movement")
        obs,ref,fit=[],[],[]
        for f in frames:
            k=f["frame"]
            require(isinstance(k,str) and k.strip() and k not in seen,"Repeated or missing frame")
            seen.add(k)
            obs.append(positions(f["measured"]))
            ref.append(positions(f["expected"]))
            err=number(f["reprojection"])
            require(err>=0,"Negative reprojection error")
            fit.append(err)
        hands={}
        for h,side in enumerate(("R","L")):
            diff=[math.dist(a[h],b[h]) for a,b in zip(obs,ref)]
            excursion=max(math.dist(p[h],ref[0][h]) for p in ref)
            phase=[rms([math.dist(obs[i][h],ref[i+d][h]) for i in range(1,len(obs)-1)])
                   for d in (-1,0,1)]
            stable=(excursion>=min_motion and max(diff)<=max_error and max(fit)<=max_projection and
                    min(phase[0],phase[2])>0 and min(phase[0],phase[2])>=min_separation*phase[1])
            hands[side]=dict(peak_px=max(diff),peak_frame=frames[diff.index(max(diff))]["frame"],
                             excursion_px=excursion,rms_previous_px=phase[0],rms_same_px=phase[1],
                             rms_next_px=phase[2],passed=stable)
        results.append(dict(first=frames[0]["frame"],count=len(frames),matched_inner=len(frames)-2,
                            projection_max=max(fit),hands=hands,passed=all(h['passed']for h in hands.values())))
    require(results,"No series")
    return dict(series=results,frames=len(seen),passed=all(r["passed"] for r in results),
                scope="Supplied screen projections only", limits=dict(min_motion_px=min_motion,
                max_error_px=max_error,max_projection_px=max_projection,min_separation=min_separation))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('data',type=Path)
    for name in ('min-motion','max-error','max-projection','min-separation'):
        p.add_argument('--'+name,required=True,type=float)
    args=p.parse_args()
    try:
        data=json.loads(args.data.read_text(encoding='utf-8-sig'))
        result=compare(data,args.min_motion,args.max_error,args.max_projection,args.min_separation)
        print(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))
        return 0 if result['passed'] else 1
    except (ValueError, TypeError, KeyError, OSError, IndexError, OverflowError, AttributeError) as e:
        print('Invalid phase input:',e,file=sys.stderr)
        return 2


if __name__=='__main__':
    raise SystemExit(main())
