import fixed134 as f
from collections import Counter

def selected(record,n):
    chosen={}
    for kind in f.KINDS:
        row=f.read(f.ROOT/kind/'commits'/f'{n:06d}.json')
        assert row['valid'] and row['pool_id']==record['pool_id'] and row['snapshot']==record['snapshot']
        cid=row['decision']['sent']
        if cid:
            chosen[kind]=next(h['card'] for h in record['pools'][kind] if h['card']['id']==cid)
    return chosen

class Joint(f.Intervention):
    def apply(self,messages,fits):
        self.calls+=1
        wire,mode=self.base.apply(messages,fits)
        if self.calls>1:
            return wire,mode
        cards=selected(self.rec,self.rec['n'])
        idx=next(i for i,m in enumerate(wire) if m['role']=='user')
        alt=list(wire)
        ids={k:c['id'] for k,c in cards.items()}
        if ids:
            extra=''.join(f.render(c).removesuffix('Current request:\n') for c in cards.values())
            alt[idx]=dict(wire[idx],content=extra+wire[idx]['content'])
        ok=bool(ids) and fits(alt)
        reason=('sent' if len(ids)==3 else 'partial_cold_start') if ok else ('no_room' if ids else 'no_candidate')
        self.audit=dict(arm=self.arm,call=1,base_mode=mode,base_hash=f.key(wire),visible_hash=f.key(messages),
                        selected=ids,sent=list(ids.values()) if ok else [],reason=reason,
                        missing=[k for k in f.KINDS if k not in ids],script=f.sha(f.Path(__file__)))
        f.publish(self.out/'intervention.json',self.audit)
        return (alt,mode+'+'+'+'.join(cards)) if ok else (wire,mode)

if __name__=='__main__':
    lock=(f.ROOT/'lock').open('a')
    f.fcntl.flock(lock,f.fcntl.LOCK_EX|f.fcntl.LOCK_NB)
    counts=Counter(tuple(selected(f.read(f.FIX/f'{n:03d}.json'),n)) for n in range(1,135))
    print(counts,flush=True)
    if f.sys.argv[1]=='joint':
        f.Intervention=Joint
        f.run('joint')
