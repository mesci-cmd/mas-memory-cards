"""ALFWorld, one arm per invocation. See README for the upstream environment."""
import os, sys, fcntl, time, json, hashlib, tempfile
from collections import Counter
from pathlib import Path
from dataclasses import asdict
from openai import OpenAI
from bank import Bank, key, read, render, terms, dump
from team_memory.online import OnlineMemory, Plan, Episode
from team_memory.cards import task_folder
from team_memory.benchmark import load_host, report
from team_memory.traces import publish
from team_memory.native import _tokenizer
from team_memory.writer import MODEL

CODE=Path(__file__).resolve().parent
ROOT=Path(os.environ['CARD_RUN']).resolve()
ROOT.mkdir(parents=True,exist_ok=True)
FIX=ROOT/'fixed'
OLD=Path(os.environ['CURRENT_RUN']).resolve()
URL=os.getenv('TEAM_BASE_URL','http://127.0.0.1:8000/v1')
TOK=os.environ['TEAM_TOKENIZER']
KINDS=('flow','step','repair')
# Reviewed public triples in the existing ALFWorld current archive. Zero-based event index.
REVIEWED={3:5,44:13,45:5,86:24,128:6,132:5}

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def repair(ep,j):
    a,b,c=ep['decisions'][j:j+3]
    assert ep['valid'] and ep['success'] and a['rejected'] and not b['rejected'] and not c['rejected']
    assert a['subgoal']==b['subgoal']==c['subgoal'] and a['action']==c['action']
    assert a['receipt'].strip()=='Nothing happens.' and c['receipt'].startswith(('You move','You clean'))
    assert b['action'].startswith(('go to ','open ')) and b['receipt'].startswith(('You open','You arrive'))
    rec=dict(kind='repair',source=ep['id'],goal=ep['goal'],indices=[j,j+1,j+2],evidence=key([a,b,c]),
             body=dict(failed=a['action'],error=a['receipt'],intermediate=b['action'],observed=b['receipt'],
                       retry=c['action'],confirmed_by=c['receipt']))
    return dict(rec,id=key(['reviewed-triple-v1',rec]))

def freeze():
    if not __debug__ or os.getenv('REPAIR_MODE','auto') not in ('auto','reviewed'):
        raise ValueError('Use normal Python with REPAIR_MODE=auto or reviewed')
    FIX.mkdir()
    mem=OnlineMemory()
    history,repairs=[],[]
    coverage=Counter()
    for n in range(1,135):
        row=read(OLD/'commits'/f'{n:06d}.json')
        uid=row['id']
        folder=task_folder(OLD,uid)
        plan=mem.plan(uid,row['goal'])
        assert plan.audit()==read(folder/'plan.json')
        bank=Bank('alfworld',history)
        for c in repairs:
            bank.cards[c['id']]=c
            bank.docs[c['id']]=Counter(terms(c['goal']+' '+' '.join(c['body'].values())))
            bank.df.update(bank.docs[c['id']].keys())
        bank.avg=sum(map(Counter.total,bank.docs.values()))/max(1,len(bank.docs))
        snap=key([bank.snapshot,[c['id'] for c in repairs]])
        ranked=bank.recall(uid,plan.goal,len(bank.cards)+1)['hits']
        pools={k:[h for h in ranked if h['card']['kind']==k][:4] for k in KINDS}
        assert all(h['card']['source'] in mem.past for hits in pools.values() for h in hits)
        coverage.update(k for k in KINDS if pools[k])
        record=dict(n=n,plan=asdict(plan),snapshot=snap,pool_id=key([snap,uid,plan.goal,pools]),
                    query=plan.goal,pools=pools,counts=dict(Counter(c['kind'] for c in bank.cards.values())))
        publish(FIX/f'{n:03d}.json',record)
        mem.accept(plan,Episode(**read(folder/'public_episode.json')),valid=row['valid'],
                   passed=row['success'],notes=row['notes'])
        ep=read(folder/'episode.json')
        assert all(ep[k]==row[k] for k in ('id','goal','valid','success'))
        history.append(ep)
        if os.getenv('REPAIR_MODE','auto')=='reviewed':
            if n in REVIEWED:
                repairs.append(repair(ep,REVIEWED[n]))
        elif ep['valid'] and ep['success']:
            for j in range(len(ep['decisions'])-2):
                try:
                    card=repair(ep,j)
                except AssertionError:
                    continue
                repairs.append(card)
    all_cards=list(Bank('alfworld',history).cards.values())+repairs
    with (FIX/'catalog.jsonl').open('x') as fp:
        for card in all_cards:
            print(dump(card),file=fp)
    files=sorted(FIX.iterdir())
    meta=dict(repair_mode=os.getenv('REPAIR_MODE','auto'),source=str(OLD),code={p.name:sha(p) for p in CODE.glob('*.py')},coverage=coverage,first_call_only=True,seed=42,temperature=.2,top_p=1,
              model=MODEL,thinking=False,context=32768,calls=80,steps=30,generation=1024,
              tokenizer=TOK,counts=Counter(c['kind'] for c in all_cards),
              hashes={str(f.relative_to(ROOT)):sha(f) for f in files})
    publish(ROOT/'manifest.json',meta)
    print('Frozen',coverage,meta['counts'],flush=True)

class Intervention:
    def __init__(self,record,arm,out):
        data=dict(record['plan'])
        if data['view'] is not None:
            data['view']=Episode(**data['view'])
        self.base=Plan(**data)
        self.donor=self.base.donor
        self.rec,self.arm,self.out=record,arm,out
        self.calls=0
        self.audit=None

    def apply(self,messages,fits):
        self.calls+=1
        wire,mode=self.base.apply(messages,fits)
        if self.calls>1:
            return wire,mode
        i=next(i for i,m in enumerate(wire) if m['role']=='user')
        alternatives={}
        chosen=None
        for kind,hits in self.rec['pools'].items():
            alternatives[kind]=[]
            for h in hits:
                card=h['card']
                extra=render(card).removesuffix('Current request:\n')
                alt=list(wire)
                alt[i]=dict(wire[i],content=extra+wire[i]['content'])
                ok=fits(alt)
                alternatives[kind].append(dict(id=card['id'],fits=ok,score=h['score']))
                if kind==self.arm and ok and chosen is None:
                    chosen=(alt,card)
        reason='control' if self.arm=='none' else ('no_candidate' if not alternatives[self.arm] else 'no_room')
        self.audit=dict(arm=self.arm,call=1,base_mode=mode,base_hash=key(wire),visible_hash=key(messages),
                        alternatives=alternatives,sent=chosen[1]['id'] if chosen else None,
                        reason='sent' if chosen else reason)
        publish(self.out/'intervention.json',self.audit)
        if chosen:
            return chosen[0],mode+'+'+self.arm
        return wire,mode

def run(arm):
    manifest=read(ROOT/'manifest.json')
    assert all(sha(CODE/name)==digest for name,digest in manifest['code'].items())
    assert manifest['tokenizer']==TOK and manifest['model']==MODEL
    for path,digest in manifest['hashes'].items():
        assert sha(ROOT/path)==digest,path
    dst=ROOT/arm
    for name in ('actors','commits'):
        (dst/name).mkdir(exist_ok=True,parents=True)
    rows=[]
    with tempfile.TemporaryDirectory() as tmp, OpenAI(base_url=URL,api_key=os.getenv('TEAM_API_KEY','EMPTY'),timeout=300,max_retries=1) as client:
        ids,episode,_=load_host('alfworld',URL,TOK,Path(tmp),client)
        assert len(ids)==len(set(ids))==134
        assert ids==[read(FIX/f'{n:03d}.json')['plan']['task_id'] for n in range(1,135)]
        _tokenizer(TOK)
        assert MODEL in [x.id for x in client.models.list().data]
        for n,uid in enumerate(ids,1):
            record=read(FIX/f'{n:03d}.json')
            commit=dst/'commits'/f'{n:06d}.json'
            if commit.exists():
                r=read(commit)
                assert r['id']==uid and r['pool_id']==record['pool_id'] and r['arm']==arm
                rows.append(r)
                continue
            out=dst/'actors'/f'{n:04d}'
            out.mkdir()
            plan=Intervention(record,arm,out)
            print('BEGIN',arm,n,plan.base.goal,flush=True)
            start=time.time()
            with episode(n-1,out) as (goal,play):
                assert goal==plan.base.goal
                result,_,trace,valid,passed=play(plan,None)
                publish(out/'outcome.json',result)
            assert plan.audit is not None
            with Path(trace).open() as f:
                first=next(json.loads(line) for line in f if json.loads(line)['event']=='request')
            assert first['role']=='manager'
            if arm!='none':
                baseline=read(ROOT/'none'/'commits'/commit.name)
                assert baseline['pool_id']==record['pool_id']
                assert baseline['decision']['base_hash']==plan.audit['base_hash']
            tokens=result['usage']['total_tokens']
            r=dict(id=uid,n=n,goal=goal,arm=arm,valid=bool(valid),success=bool(passed),steps=result['environment_steps'],
                   actor_tokens=tokens,writer_tokens=0,tokens=tokens,usage=result['usage'],calls=plan.calls,
                   elapsed=time.time()-start,snapshot=record['snapshot'],pool_id=record['pool_id'],
                   donor=plan.donor,current_note=plan.base.card,decision=plan.audit,role=first['role'],
                   fixed_file=f'fixed/{n:03d}.json',manifest=sha(ROOT/'manifest.json'))
            publish(commit,r)
            rows.append(r)
            report(dst,rows)
    print('DONE',arm,len(rows),flush=True)

if __name__=='__main__':
    os.umask(0o077)
    lock=(ROOT/'lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    arm=sys.argv[1]
    if arm=='freeze':
        freeze()
    elif arm in ('none',*KINDS):
        run(arm)
    else:
        raise ValueError(arm)
