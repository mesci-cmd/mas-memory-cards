from unittest.mock import patch
import unittest
from pathlib import Path
from bank import Bank, deliver, dump, extract, committed


def example():
    d = dict(operation="open",action="open box",receipt="locked",rejected=True,subgoal="inspect")
    return dict(id="old",valid=True,success=True,goal="inspect box",decisions=[
        d,dict(d,rejected=False,receipt="opened"),dict(d,rejected=False,receipt="empty",action="check box",operation="check")])


class TestBank(unittest.TestCase):
    def test_gate(self):
        e = example()
        self.assertFalse(extract(dict(e,valid=False)))
        self.assertFalse(extract(dict(e,success=False)))
        e["decisions"][1]["valid"] = False
        self.assertEqual(len(extract(e)),1)

    def test_repair(self):
        e = example()
        self.assertEqual([x["kind"] for x in extract(e)],["step","step","flow"])
        e["decisions"][1].update(retry_of=0,confirmed=True)
        self.assertIn("repair",[x["kind"] for x in extract(e)])
        e["decisions"][1]["subgoal"]="other"
        self.assertNotIn("repair",[x["kind"] for x in extract(e)])

    def test_snapshot(self):
        b = Bank("test",[example()])
        self.assertFalse(b.recall("old","box")["hits"])
        self.assertEqual(b.recall("new","box"),Bank("test",[example()]).recall("new","box"))
        e = example()
        e["decisions"][1]["receipt"]="changed"
        self.assertNotEqual(b.snapshot,Bank("test",[e]).snapshot)
        self.assertFalse(Bank("test",[]).recall("new","box")["hits"])

    def test_budget(self):
        p = Bank("test",[example()]).recall("next","box")
        cid = p["hits"][0]["card"]["id"]
        m = [dict(role="user",content="box")]
        count = lambda x: len(dump(x))
        send = lambda id,b: deliver(m,p,id,count,lambda w: True,b,10)
        self.assertEqual(send(None,1000)[1],"hold")
        with self.assertRaises(ValueError):
            send("unknown",1000)
        with self.assertRaises(ValueError):
            send(None,0)
        wire,mode,delta = send(cid,10000)
        self.assertEqual(mode,"send")
        self.assertEqual(m[0]["content"],"box")
        self.assertEqual(send(cid,count(wire)+9)[1],"no_room")
        self.assertEqual(send(cid,count(wire)+10)[2],delta)

    def test_prefix(self):
        root = Path("run")
        def fake_read(p):
            if p.name == "000002.json":
                raise FileNotFoundError
            return example()
        with patch.object(Path,"glob",return_value=[root/"tasks/hash/episode.json"]), patch("bank.read",fake_read):
            self.assertEqual(list(committed(root,1)),[example()])
            with self.assertRaises(FileNotFoundError):
                list(committed(root,2))
