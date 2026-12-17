import os, json, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch, Mock
import bridge, panel, wizard

ROOT=Path(__file__).resolve().parent

class Integration(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir,os.getcwd())
        os.chdir(tmp.name)
        self.cfg=json.loads((ROOT/"example.json").read_text())
        self.cfg["objects"]=[101,202]
        bridge.save("config.json",self.cfg)

    def test_panel(self):
        self.cfg["saures"]["password"]="NEVER_RENDER"
        self.cfg["routes"][0]["sn"]="<script>"
        bridge.save("config.json",self.cfg)
        html=panel.render()
        self.assertNotIn("NEVER_RENDER",html)
        self.assertIn("&lt;script&gt;",html)
        self.assertNotIn("LS1",html)

    def test_cli_pause(self):
        self.cfg["enabled"]=True
        bridge.save("config.json",self.cfg)
        subprocess.run(["/usr/bin/python3","-B",ROOT/"bridge.py","pause"],check=True)
        self.assertFalse(json.loads(Path("config.json").read_text())["enabled"])

    def test_upgrade(self):
        dest=Path.cwd()
        for d in ["etc/systemd/system","usr/local/bin"]:
            Path(d).mkdir(parents=True)
        script=(ROOT/"install.sh").read_text()
        # Run the actual file installation with destinations rebased into a tempdir.
        script=script[script.index("install -d"):script.index("systemctl daemon-reload")]
        for d in ("/opt/","/var/","/etc/","/usr/"):
            script=script.replace(d,str(dest)+d)
        script=script.replace("-o saures-bridge ","")
        def install():
            subprocess.run(["bash","-ec",script],cwd=ROOT,check=True)
        install()
        state=dest/"var/lib/saures-bridge"
        for name in ("config.json","cookies.json","journal.db","notify.txt"):
            (state/name).write_text("unchanged")
        install()
        for file in state.iterdir():
            self.assertEqual(file.read_text(),"unchanged")
        self.assertEqual((state/"config.json").stat().st_mode & 0o777,0o600)

    def test_setup(self):
        s=Mock()
        s.call.return_value={"objects":[{"id":i} for i in [101,202,303,404]]}
        def meters(obj):
            return [("",dict(meter_id=r["meter"],type=dict(number=r["type"],name="test"),sn=r["sn"],unit=r["unit"],vals=[1]*r["count"])) for r in self.cfg["routes"] if r["object"]==obj]
        s.meters.side_effect=meters
        m=Mock()
        m.accounts=[dict(nn_ls=x,nm_provider="МЭС") for x in ["LS1","LS2"]]
        m.history.return_value={"dt_indication":"2026-01-01"}
        c=Mock()
        c.list_places.return_value=[dict(user_place_id="P")]
        c.get_device_info.return_value={r["counter"]:dict(number=r["sn"],type=r["kind"],current_reading=1) for r in self.cfg["routes"][:3]}
        answers=["email","1","1","login","д","1","д","","д","","д","","Гкал","1","1","0,1,2","","1","1","","д"]
        with patch.object(wizard,"Saures",return_value=s),patch.object(wizard,"Mes",return_value=m),patch.object(wizard,"mos",return_value=c),patch.object(wizard,"getpass",return_value="test"),patch("builtins.input",side_effect=answers),patch("builtins.print"):
            wizard.setup(dict(self.cfg))
        saved=json.loads(Path("config.json").read_text())
        self.assertEqual(len(saved["routes"]),5)
        self.assertFalse(saved["enabled"])
        self.assertEqual([x.args[0] for x in s.meters.call_args_list],[101,202])
