import os, json, ssl, threading, tempfile, subprocess, unittest
from pathlib import Path
from unittest.mock import patch,Mock
import requests
import bridge as b
import panel, catalog, webconfig

ROOT=Path(__file__).resolve().parent

class Web(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir,os.getcwd())
        os.chdir(tmp.name)
        cfg=json.loads((ROOT/"example.json").read_text())
        cfg.update(objects=[101,202],saures=dict(email="test",password="SECRET"))
        cfg["routes"][2].update(backend="utility",flat="11",payer_code="hidden",heat_verified=True)
        self.cfg=cfg
        b.save("config.json",cfg)
        self.snap=dict(revision="a",stamp=b.now().isoformat(),config=panel.revision(),objects=[],targets=[])
        self.body=dict(revision="a",config=panel.revision(),links=[],heat=True,objects=cfg["objects"],confirmed=True)
        for obj in [101,202,303,404]:
            self.snap["objects"].append(dict(id=obj,meters=[dict(id=r["meter"],type=r["type"],sn=r["sn"],unit=r["unit"],
                vals=[1]*r["count"]) for r in cfg["routes"] if r["object"]==obj]))
        for i,r in enumerate(cfg["routes"]):
            t=dict(r,key=str(i),vals=[1]*len(r["indices"]),inspection="OK")
            self.snap["targets"].append(t)
            self.body["links"].append(dict(object=r["object"],meter=r["meter"],indices=r["indices"],target=str(i)))
        panel.snapshot.clear()
        panel.snapshot.update(self.snap)
        self.addCleanup(panel.snapshot.clear)

    def test_roundtrip(self):
        self.assertEqual(self.cfg,catalog.propose(self.cfg,self.snap,self.body))
        self.assertNotIn("hidden",json.dumps(catalog.public_snapshot(self.snap)))
        self.assertNotIn("hidden",json.dumps(catalog.public_routes(self.cfg)))
        before=Path("config.json").read_bytes()
        panel.dispatch("preview",self.body,"demo")
        self.assertEqual(before,Path("config.json").read_bytes())
        self.body["links"][3]["indices"]=[1,0,2]
        with patch.object(panel,"state",side_effect=lambda x:x):
            saved=panel.dispatch("save",self.body,"demo")
        self.assertFalse(saved["enabled"])
        self.assertEqual(saved["routes"][3]["indices"],[1,0,2])
        self.assertEqual(before,Path("config.previous.json").read_bytes())
        self.assertRaises(b.Stop,panel.dispatch,"save",self.body,"demo")

    def test_duplicate_account(self):
        self.body["links"][4].update(target="3",indices=[0,1,2])
        self.assertRaises(b.Stop,catalog.propose,self.cfg,self.snap,self.body)

    def test_missing_target(self):
        self.snap["targets"].pop(0)
        self.body["links"].pop(0)
        self.assertRaises(b.Stop,catalog.propose,self.cfg,self.snap,self.body)

    def test_wrong_kind(self):
        self.body["links"][0]["target"]="1"
        self.assertRaises(b.Stop,catalog.propose,self.cfg,self.snap,self.body)

    def test_unknown_object(self):
        self.body["links"][3]["object"]=303
        self.assertRaises(b.Stop,catalog.propose,self.cfg,self.snap,self.body)

    def test_heat_consent(self):
        self.body["heat"]=False
        self.assertRaises(b.Stop,catalog.propose,self.cfg,self.snap,self.body)

    def test_failures_independent(self):
        with patch.object(catalog,"source_data",return_value=[dict(id=101)]),patch.object(catalog,"mes_data",return_value=[]),patch.object(catalog,"mos_data",side_effect=b.Stop("QR")):
            snap=catalog.load(self.cfg)
            self.assertEqual(snap["objects"],[dict(id=101)])
            self.assertEqual(snap["errors"]["mos"],["QR"])

    def test_tls(self):
        import warnings
        from urllib3.exceptions import InsecureRequestWarning
        secret="short7"
        with patch("webconfig.socket.socket"),patch("builtins.input",side_effect=["127.0.0.1",""],),patch("getpass.getpass",side_effect=["","   ",secret,"typo",secret,secret]),patch.object(webconfig,"info"),patch("builtins.print"):
            webconfig.configure()
        self.assertNotIn(secret,Path("web.json").read_text())
        with panel.Server(("127.0.0.1",0),panel.Handler) as s,warnings.catch_warnings():
            warnings.simplefilter("ignore",InsecureRequestWarning)
            s.context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            s.context.load_cert_chain("web.crt","web.key")
            threading.Thread(target=s.serve_forever,daemon=True).start()
            try:
                base="https://127.0.0.1:"+str(s.server_port)
                http=requests.Session()
                http.trust_env=False
                http.verify=False
                def call(cmd,**params):
                    return http.post(base+"/api",json=dict(cmd=cmd,**params),timeout=4)
                self.assertEqual(call("state").status_code,403)
                http.headers.update({"Origin":base,"X-Bridge":"1"})
                self.assertEqual(call("state").status_code,401)
                self.assertEqual(call("login",user="admin",password="bad").status_code,401)
                login=call("login",user="admin",password=secret)
                self.assertEqual(login.status_code,200)
                self.assertIn("HttpOnly",login.headers["Set-Cookie"])
                with patch.object(panel,"timer",return_value=False):
                    res=call("state")
                self.assertEqual(res.status_code,200)
                self.assertNotIn("SECRET",res.text)
                self.assertNotIn("hidden",res.text)
                self.assertEqual(call("logout").status_code,200)
                self.assertEqual(call("state").status_code,401)
            finally:
                s.shutdown()

class FlexibleRoutes(unittest.TestCase):
    def setUp(self):
        Web.setUp(self)

    def test_water_only_without_mes(self):
        self.body.update(objects=[101],links=self.body["links"][:2])
        cfg=catalog.propose(self.cfg,self.snap,self.body)
        self.assertEqual(len(cfg["routes"]),2)
        cfg.pop("mes")
        with patch.object(b,"Mes",side_effect=AssertionError),patch.object(b,"Saures") as src,patch.object(b,"mos"),patch.object(b,"run_route",return_value="ok"):
            src.return_value.meters.return_value=[]
            self.assertTrue(all(x["ok"] for x in b.evaluate(cfg,"check")))

    def test_three_objects_multiple_flats(self):
        import copy
        # The same meter ID can occur on different SAURES objects.
        self.snap["objects"][2]["meters"]=copy.deepcopy(self.snap["objects"][0]["meters"])
        self.snap["objects"][2]["meters"][0]["sn"]="THIRD"
        self.snap["targets"].append(dict(self.snap["targets"][0],account="FLAT3",sn="THIRD",key="new"))
        self.body["objects"]=[202,303,101,404]
        self.body["links"].append(dict(object=303,meter=11,target="new",indices=[0]))
        cfg=catalog.propose(self.cfg,self.snap,self.body)
        self.assertEqual(len(cfg["objects"]),4)
        self.assertEqual(cfg["routes"][-1]["account"],"FLAT3")
        self.assertEqual(cfg["routes"][-1]["object"],303)

    def test_two_accounts_one_object(self):
        self.snap["objects"][0]["meters"]+=self.snap["objects"][1]["meters"]
        self.body["links"][-1]["object"]=101
        self.body["objects"]=[101]
        cfg=catalog.propose(self.cfg,self.snap,self.body)
        self.assertEqual([r["account"] for r in cfg["routes"] if r["portal"]=="mes"],["LS1","LS2"])

    def test_view_only(self):
        cfg=catalog.propose(self.cfg,self.snap,dict(self.body,objects=[],links=[]))
        self.assertFalse(cfg["enabled"])
        self.assertEqual(cfg["routes"],[])
        self.assertRaises(b.Stop,b.evaluate,cfg,"enable")
        with patch.object(catalog,"source_data",return_value=[]),patch.object(catalog,"mes_data") as mes,patch.object(catalog,"mos_data") as mos:
            self.assertFalse(any(catalog.load(cfg)["errors"].values()))
            mes.assert_not_called()
            mos.assert_not_called()

    def test_send_requires_confirmation_enabled_and_period(self):
        with patch.object(b,"Saures") as src:
            self.assertRaises(b.Stop,panel.dispatch,"send",dict(self.body,confirmed=False),"demo")
            self.assertRaises(b.Stop,panel.dispatch,"send",self.body,"demo")
            self.cfg["enabled"]=True
            with patch.object(b,"now",return_value=b.datetime(2027,1,1,tzinfo=b.TZ)):
                self.assertRaises(b.Stop,b.evaluate,self.cfg,"send")
            src.assert_not_called()

    def test_water_cli(self):
        import wizard
        cfg=dict(self.cfg,objects=[],routes=[],mes={})
        snapshot=dict(self.snap,errors={},objects=[dict(o,label="flat",address="test") for o in self.snap["objects"]])
        snapshot["objects"][2]["meters"]=[dict(self.snap["objects"][0]["meters"][0],kind="ХВС")]
        snapshot["targets"]=[dict(self.snap["targets"][0],address="test")]
        Path("cookies.json").write_text("{}")
        with patch.object(catalog,"load",return_value=snapshot) as load,patch("builtins.input",side_effect=["y","y","n","3","1","y"]),patch("builtins.print"):
            wizard.setup(cfg)
        self.assertEqual(load.call_args.args[1],{"saures","mos"})
        self.assertEqual(cfg["objects"],[303])
        self.assertEqual([r["portal"] for r in cfg["routes"]],["mos"])

    def test_multiple_place_response(self):
        client=b.MosRuClient()
        places=[dict(userPlaceId=p,activeCounters=[dict(counterId=p)]) for p in ("A","B")]
        with patch.object(client,"_counters_payload",return_value=places):
            self.assertEqual(list(client.get_device_info("B")),["B"])
