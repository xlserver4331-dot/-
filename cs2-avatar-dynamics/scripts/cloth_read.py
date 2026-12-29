"""Inspect scalar ClothChain records from a VRF PHYS text export.

A chain is a series of fixed-length rods, a translation lock per child,
optional goal radii and an optional bend record. Unsupported layouts fail
closed. Only simulation structure can be checked, not in-game collisions.
"""
from __future__ import annotations
import re
import math
import json
from pathlib import Path
from collections import Counter
import argparse
import sys

def require(ok,msg):
    if not ok:raise ValueError(msg)

def numeric_list(text):
    return json.loads(re.sub(r',\s*]',']',text))

def finite(x):
    return type(x) in (int,float) and math.isfinite(x)

def section(t,name):
    match=list(re.finditer(r'(?m)^\s*m_'+re.escape(name)+r'\s*=\s*',t))
    require(len(match)==1,'Expected one m_'+name)
    return re.split(r'(?m)^\s*m_\w+\s*=',t[match[0].end():],1)[0].strip()

def records(t,name):
    a=section(t,name)
    require(a.startswith('[') and a.endswith(']'),'Array expected at '+name)
    out=[]
    for body in re.findall(r'\{([^{}]*)\}',a):
        record={}
        for k,val in re.findall(r'(\w+)\s*=\s*(\[(?:[^\[\]]|\[[^\[\]]*\])*\]|[-+0-9.eE]+)',body):
            require(k not in record,'Duplicate key in '+name)
            record[k]=numeric_list(val)
        out.append(record)
    require(len(out)==a.count('{')==a.count('}'),'Unexpected nesting in '+name)
    require(not re.sub(r'\{[^{}]*\}|[,\s]','',a[1:-1]),'Unexpected elements in '+name)
    return out

def analyze(text,strict=False):
    """Read one simple, non-extruded cloth rig. Reject extra bend rods."""
    names=numeric_list(section(text,'CtrlName'))
    require(isinstance(names,list) and all(isinstance(x,str) and x.strip() for x in names),'Controller names')
    n=int(section(text,'nNodeCount'))
    static=int(section(text,'nStaticNodes'))
    locked=int(section(text,'nRotLockStaticNodes'))
    require(n==len(names)==len(set(names)) and 0<=locked<static<n,'Controller count/order')
    require(not records(text,'JiggleBones'),'Mixed jiggle and chain rigs require separate indexing')
    def name(i):
        require(type(i) is int and 0<=i<n,'Bad node index')
        return names[i]
    nodes=records(text,'NodeIntegrator')
    inv=numeric_list(section(text,'NodeInvMasses'))
    radii=numeric_list(section(text,'NodeCollisionRadii'))
    masks=numeric_list(section(text,'TreeCollisionMasks'))
    require(len(inv)==len(nodes)==n and len(radii)==n-static and len(masks)>=n-static,'Array length')
    require(all(finite(x) and x==0 for x in inv[:static]) and all(finite(x) and x>0 for x in inv[static:]),'Mass')
    locks={}
    for x in records(text,'LockToParent'):
        u,v=name(x['nCtrlParent']),name(x['nCtrlChild'])
        require(v not in locks and u!=v,'Repeated translation lock '+v)
        require(len(x['vOffset'])==3 and all(finite(j) for j in x['vOffset']),'Lock offset')
        locks[v]=dict(parent=u,offset=x['vOffset'])
    for child in locks:
        trail=set()
        while child in locks:
            require(child not in trail,'Cyclic lock hierarchy')
            trail.add(child)
            child=locks[child]['parent']
    rods={}
    for x in records(text,'Rods'):
        u,v=x['nNode']
        require(u<v and static<=v<n,'Expected topologically sorted rod')
        u,v=name(u),name(v)
        require(v not in rods and v in locks and locks[v]['parent']==u,'Duplicate, missing lock or auxiliary rod at '+v)
        length=x['flMinDist']
        require(length>0 and abs(x['flMaxDist']-length)<1e-4 and x['flRelaxationFactor']==1.,'Stretch permitted at '+v)
        require(abs(math.hypot(*locks[v]['offset'])-length)<1e-4,'Length/offset mismatch at '+v)
        rods[v]=dict(parent=u,length=length)
    require(set(rods)==set(names[static:]),'Incomplete rod coverage')
    parents=Counter(row['parent'] for row in rods.values())
    require(set(parents)-set(rods)==set(names[locked:static]),'Pinned root mismatch')
    require(all(v==1 for v in parents.values()),'Branching rig needs its own validator')
    limit={}
    for x in records(text,'AnimStrayRadii'):
        l,r=x['nNode']
        k=name(l)
        require(l==r and k in rods and k not in limit and finite(x['flMaxDist']) and x['flMaxDist']>0,'Stray radius mismatch')
        limit[k]=x['flMaxDist']
    bends={}
    for x in records(text,'KelagerBends'):
        middle,end,start=map(name,x['nNode'])
        require(end not in bends and rods[end]['parent']==middle and rods[middle]['parent']==start,'Bend topology')
        require(finite(x['flHeight0']),'Bend value')
        bends[end]=x['flHeight0']
    bad=[]
    for i in range(static,n):
        k=name(i);row=rods[k];info=nodes[i]
        va=info['flAnimationVertexAttraction'];fa=info['flAnimationForceAttraction']
        require(0<=va<=1 and 0<=fa<=1 and math.isfinite(info['flGravity']),'Integrator values at '+k)
        if not va or not fa:bad.append(k)
        j=i-static
        require(finite(radii[j]) and radii[j]>=0 and type(masks[j]) is int and masks[j]>=0,'Collision values at '+k)
        row.update(velocity=va,force=fa,gravity=info['flGravity'],inv_mass=inv[i],
                   radius=radii[j],mask=masks[j],limit=limit.get(k),bend=bends.get(k))
    if strict:require(not bad,'Required animated return missing at '+', '.join(bad))
    guards=[]
    for section_name,kind in [('TaperedCapsuleRigids','capsule'),('SphereRigids','sphere')]:
        for s in records(text,section_name):
            require(s['nNode']<locked,'Collider assigned to mobile or rotating bone')
            a=s['vSphere'] if kind=='capsule' else [s['vSphere']]
            require(type(s['nCollisionMask']) is int and s['nCollisionMask']>=0,'Guard mask')
            require(len(a)==(2 if kind=='capsule' else 1) and all(len(p)==4 and all(finite(y) for y in p) and p[-1]>0 for p in a),'Guard radius')
            guards.append(dict(kind=kind,parent=name(s['nNode']),mask=s['nCollisionMask'],points=a))
    return dict(roots=names[locked:static],static=static,locked=locked,
                rods=rods,locks=locks,guards=guards,limits=len(limit),bends=len(bends),
                missing_return=bad,scope='Structural readback only')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phys',type=Path)
    parser.add_argument('--require-return',action='store_true')
    args=parser.parse_args()
    try:
        print(json.dumps(analyze(args.phys.read_text(encoding='utf-8-sig'),args.require_return),indent=2,allow_nan=False))
    except (OSError, ValueError, KeyError, IndexError, TypeError, OverflowError) as exc:
        print('Invalid or unsupported PHYS:',exc,file=sys.stderr)
        sys.exit(1)
