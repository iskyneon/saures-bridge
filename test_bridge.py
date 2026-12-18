import unittest
from unittest.mock import Mock
from bridge import *

class Tests(unittest.TestCase):
    def setUp(self):
        self.cfg=json.loads(Path("example.json").read_text())
        self.cfg["objects"]=[101,202]
        self.db=sqlite3.connect(":memory:")
        self.db.execute("create table journal(k text primary key,state text,vals text)")
        self.addCleanup(self.db.close)
        self.old=(now().replace(day=1)-timedelta(days=1)).date().isoformat()
        self.c=Mock()
        self.s=Mock()

    def setup_route(self,i):
        r=self.cfg["routes"][i]
        m=dict(meter_id=r["meter"],type=dict(number=r["type"]),state=dict(number=0),
               sn=r["sn"],unit=r["unit"],vals=[23.745]*r["count"])
        self.s.meters.return_value=[(now().isoformat(),m)]
        self.c.get_device_info.side_effect=[{r.get("counter"):dict(number=r["sn"],type=r.get("kind"),readonly=False,
             reading_period=dt,current_reading=v)} for dt,v in [(self.old,22),(now().date().isoformat(),23.745)]]
        return r

    def go(self,r,send=True):
        return run_route(self.db,self.s,self.c,r,send)

    def test_routes(self):
        validate(self.cfg)
        self.cfg["routes"][-1]["object"]=303
        self.assertRaises(Stop,validate,self.cfg)

    def test_same_ls(self):
        self.cfg["routes"][-1]["account"]="LS1"
        self.assertRaises(Stop,validate,self.cfg)

    def test_dry(self):
        self.go(self.setup_route(0),False)
        self.c.send_reading.assert_not_called()

    def test_once(self):
        r=self.setup_route(1)
        self.go(r)
        self.go(r)
        self.c.send_reading.assert_called_once_with("PLACE","HOT","23.745")

    def test_current_water_month(self):
        r=self.setup_route(0)
        self.c.get_device_info.side_effect=None
        self.c.get_device_info.return_value={"COLD":dict(number=r["sn"],type=r["kind"],
            readonly=True,reading_period=now().date().isoformat(),current_reading=23.321)}
        result=self.go(r,False)
        self.assertIn("23.745",result)
        self.assertNotIn("ниже",result)
        self.c.send_reading.assert_not_called()

    def test_heat(self):
        r=self.setup_route(2)
        r["heat_verified"]=True
        self.go(r)
        self.c.send_heat.assert_called_once_with("PLACE","HEAT","23.745")

    def test_heat_disabled(self):
        self.assertRaises(Stop,self.go,self.setup_route(2))
        self.c.send_heat.assert_not_called()

    def test_pending(self):
        r=self.setup_route(0)
        self.c.send_reading.side_effect=TimeoutError
        self.assertRaises(TimeoutError,self.go,r)
        self.assertRaises(Stop,self.go,r)
        self.c.send_reading.assert_called_once()

    def test_old(self):
        r=self.setup_route(0)
        self.s.meters.return_value[0]=(self.old,self.s.meters.return_value[0][1])
        self.assertRaises(Stop,self.go,r)

    def test_mes(self):
        self.c.accounts=[dict(nn_ls=x,nm_provider="Мосэнергосбыт") for x in ("LS1","LS2")]
        for i in (3,4):
            r=self.setup_route(i)
            self.c.history.side_effect=[dict(dt_indication=d,**{"vl_t"+str(k+1):v for k in r["indices"]})
               for d,v in [(self.old,20),(now().isoformat(),23)]]
            self.go(r)
            self.c.submit.assert_called_with(self.c.accounts[i-3],[23]*r["count"])

if __name__=="__main__":
    unittest.main()
