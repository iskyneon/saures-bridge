import json
import sqlite3
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock,patch
import bridge as b
import wizard

class UtilityTests(unittest.TestCase):
    def setUp(self):
        self.t=datetime(2027,1,20,12,tzinfo=b.TZ)
        clock=patch("bridge.now",return_value=self.t)
        self.clock=clock.start()
        self.addCleanup(clock.stop)
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("create table journal(k text primary key,state text,vals text)")
        self.src,self.client=Mock(),Mock()
        self.cfg=json.loads(Path("example.json").read_text())
        self.cfg["objects"]=[101,202]
        self.r=self.cfg["routes"].pop(2)
        self.r.update(backend="utility",flat="11",payer_code="X",heat_verified=True)
        self.place=dict(flat="11",paycode="X",user_place_id="PLACE")
        self.client.list_places.return_value=[self.place]
        self.src.meters.return_value=[(self.t.isoformat(),dict(meter_id=13,type=dict(number=13),unit="Гкал",sn="A13",vals=[12.123],state=dict(number=0)))]
        self.client.read_service_counters.return_value=self.payload()

    def payload(self,day="2026-12-31",v=11.876):
        device=dict(number="A13",id="HEAT",model={"class":"heat"},inspection_status="OK",
                    readings=[dict(period=day,indication=v,readonly=True)])
        return dict(code="SUCCESS",data=dict(address={"flat":"11"},active=[device]))

    def go(self,send=True):
        return b.run_route(self.db,self.src,self.client,self.r,send)

    def test_existing(self):
        self.client.read_service_counters.return_value=self.payload("2027-01-31")
        self.assertIn("пропуск",self.go())
        self.client.submit_utility_heat.assert_not_called()

    def test_dry(self):
        self.assertIn("12.123",self.go(False))
        self.client.submit_utility_heat.assert_not_called()

    def test_submit_confirm_once(self):
        self.client.read_service_counters.side_effect=[self.payload(),self.payload("2027-01-31",12.123)]
        self.go()
        self.go()
        self.client.submit_utility_heat.assert_called_once_with(self.place,"HEAT","12.123","2027-01-31")
        self.client.send_heat.assert_not_called()

    def test_pending_reconciles(self):
        self.client.submit_utility_heat.side_effect=TimeoutError
        self.assertRaises(TimeoutError,self.go)
        self.assertRaises(b.Stop,self.go)
        self.client.read_service_counters.return_value=self.payload("2027-01-31",12.123)
        self.go()
        self.assertEqual(self.db.execute("select state from journal").fetchone()[0],"confirmed")
        self.client.submit_utility_heat.assert_called_once()

    def test_summer(self):
        self.clock.return_value=self.t.replace(month=7)
        self.assertIn("Летний",self.go())
        self.client.submit_utility_heat.assert_not_called()

    def test_no_future_or_decrease(self):
        for d in [self.payload("2027-02-28"),self.payload(v=14)]:
            self.client.read_service_counters.return_value=d
            self.assertRaises(b.Stop,self.go)
        self.client.submit_utility_heat.assert_not_called()

    def test_changed_payer(self):
        self.place["paycode"]="Y"
        self.assertRaises(b.Stop,self.go)
        self.client.submit_utility_heat.assert_not_called()

    def test_application(self):
        c=b.MosRuClient()
        c._session=Mock()
        c._session.post.return_value=Mock(status_code=200,content=b"{}",json=lambda:dict(code="SUCCESS"))
        with patch("mos._period_end_of_month",return_value="2027-01-31"):
            c.submit_utility_heat(self.place,"HEAT","12.123","2027-01-31")
        req=c._session.post.call_args
        self.assertEqual(req.args[0],"https://www.mos.ru/api/utility-meter/v1/device/indication/application")
        self.assertFalse(req.kwargs["allow_redirects"])
        self.assertEqual(req.kwargs["json"],dict(flat="11",payer_code="X",items=[dict(indication=12.123,device_id="HEAT",period="2027-01-31")]))

    def test_setup(self):
        import catalog
        self.cfg["saures"]["password"]="test"
        self.src.call.return_value={"objects":[{"id":101},{"id":202}]}
        self.src.sensors={101:[],202:[]}
        self.place["address"]="demo"
        self.client.get_device_info.return_value={}
        with patch.object(catalog,"Saures",return_value=self.src),patch.object(catalog,"mos",return_value=self.client),patch.object(catalog,"save"),patch.object(catalog.Path,"exists",return_value=True),patch.object(wizard,"save") as save,patch("builtins.input",side_effect=["1","1","y","n","1","1","y","y"]),patch("builtins.print"):
            wizard.setup_heat(self.cfg)
            self.assertEqual(len(self.cfg["routes"]),4)
            wizard.setup_heat(self.cfg)
            self.assertEqual(len(self.cfg["routes"]),5)
            self.assertFalse(self.cfg["enabled"])
            self.assertEqual(self.cfg["routes"][-1]["backend"],"utility")
            save.assert_called_with("config.json",self.cfg)
            self.client.submit_utility_heat.assert_not_called()
