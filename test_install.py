import os, json, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch, Mock
import bridge, panel, wizard, catalog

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
        html=(ROOT/"dashboard.html").read_text()
        self.assertNotIn("NEVER_RENDER",html)
        self.assertNotIn("<script>",html)
        self.assertNotIn("NEVER_RENDER",json.dumps(panel.catalog.public_routes(self.cfg)))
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
        for name in ("config.json","cookies.json","journal.db","notify.txt","web.json","web.key","web.crt"):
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
        s.sensors={i:[] for i in [101,202,303,404]}
        m.history.side_effect=[dict(dt_indication="2026-01-01",vl_t1=1,vl_t2=2,vl_t3=3),dict(dt_indication="2026-01-01",vl_t1=1)]
        c=Mock()
        c.list_places.return_value=[dict(user_place_id="P",address="Adr",flat="1",paycode="AB")]
        c.get_device_info.return_value={r["counter"]:dict(number=r["sn"],type=r["kind"],current_reading=1,
            readonly=False,reading_period="2026-01-01") for r in self.cfg["routes"][:2]}
        c.get_session_cookies.return_value={}
        c.read_service_counters.return_value=dict(code="SUCCESS",data=dict(address=dict(flat="1"),
            active=[dict(number="A13",model=dict(**{"class":"heat"}),id="heat",inspection_status="OK",readings=[])]))
        Path("cookies.json").write_text("{}")
        answers=["email","y","y","login","1,2","1","1","1","y","1","","2","y"]
        with patch.object(catalog,"Saures",return_value=s),patch.object(catalog,"Mes",return_value=m),patch.object(catalog,"mos",return_value=c),patch.object(wizard,"getpass",return_value="test"),patch("builtins.input",side_effect=answers),patch("builtins.print"):
            wizard.setup(dict(self.cfg,objects=[],routes=[]))
        saved=json.loads(Path("config.json").read_text())
        self.assertEqual(len(saved["routes"]),5)
        self.assertFalse(saved["enabled"])
        self.assertEqual([x.args[0] for x in s.meters.call_args_list],[101,202,303,404])

    def test_recover(self):
        src,mes=Mock(),Mock()
        src.meters.side_effect=lambda obj:[("",dict(type=dict(number=8),meter_id=obj+4,
            sn=str(obj),unit="kWh",vals=[104,209,303] if obj==101 else [32.1,12.7]))]
        mes.accounts=[dict(nn_ls="B",nm_provider="provider"),dict(nn_ls="A",nm_provider="provider")]
        self.cfg["routes"]=[]
        src.call.return_value={"objects":[{"id":101},{"id":202}]}
        src.sensors={101:[],202:[]}
        mes.history.side_effect=[dict(dt_indication="2026-01-01",vl_t1=32,vl_t2=13,vl_t3=None),dict(dt_indication="2026-01-01",vl_t1=100,vl_t2=200,vl_t3=300)]
        self.cfg["saures"]["password"]=self.cfg["mes"]["password"]="test"
        with patch.object(catalog,"Saures",return_value=src),patch.object(catalog,"Mes",return_value=mes),patch("builtins.input",return_value="y"),patch("builtins.print"):
            wizard.recover(self.cfg)
        cfg=json.loads(Path("config.json").read_text())
        self.assertEqual([(r["account"],r["indices"]) for r in cfg["routes"]],[("A",[0,1,2]),("B",[0,1])])
        self.assertFalse(cfg["enabled"])
        mes.submit.assert_not_called()
        self.assertRaises(bridge.Stop,wizard.recover,cfg)

    def test_qr_failure_does_not_erase_electricity(self):
        self.cfg["routes"]=self.cfg["routes"][-2:]
        bridge.validate(self.cfg)
        bridge.save("config.json",self.cfg)
        original=Path("config.json").read_bytes()
        self.cfg["saures"]["password"]="test"
        with patch.object(wizard,"mos",side_effect=bridge.Stop("QR")),patch("builtins.input",return_value="n"),patch("builtins.print"):
            self.assertRaises(bridge.Stop,wizard.setup_mos,self.cfg)
        self.assertEqual(original,Path("config.json").read_bytes())

    def test_two_flats_allowed(self):
        self.cfg["routes"][0]["account"]="OTHER"
        bridge.validate(self.cfg)

    def test_qr_http_error(self):
        c=bridge.MosRuClient()
        c._session=Mock()
        c._session.post.return_value=Mock(ok=False,status_code=403)
        with self.assertRaises(bridge.MosRuApiError) as error:
            c.start_qr_session()
        self.assertIn("HTTP 403",bridge.report(error.exception))

    def test_prompts(self):
        with patch("builtins.input",side_effect=["", "", "Y", "n", "?", " y "]),patch("builtins.print"):
            self.assertFalse(bridge.confirm("test"))
            self.assertTrue(bridge.confirm("test",default=True))
            self.assertTrue(bridge.confirm("test"))
            self.assertFalse(bridge.confirm("test",default=True))
            self.assertTrue(bridge.confirm("test"))

    def test_heat_summary(self):
        from report import heat_summary
        import io
        with patch("sys.stdout",new_callable=io.StringIO) as stream:
            heat_summary([{"address":"private","heatCounters":[{"num":"12-987","counterId":"secret","typeName":"Отопление"}]}],[{"sn":"12987"}])
            result=stream.getvalue()
        self.assertIn("heatCounters[].num",result)
        self.assertIn("без разделителей",result)
        for word in ("secret","private","12-987","12987"):
            self.assertNotIn(word,result)

    def test_water_request(self):
        client=bridge.MosRuClient()
        client._request_json=Mock(return_value={"data":{"result":True}})
        client.send_reading("P","C","34.567")
        self.assertEqual(client._request_json.call_args.kwargs["params"]["indication"],"34.567")
        self.assertRaises(bridge.MosRuApiError,client.send_reading,"P","C","34.5678")
        client._request_json.assert_called_once()

    def test_saures_reuse_and_expiry(self):
        def answer(data):
            return Mock(status_code=200,json=lambda:dict(status="ok",data=data))
        with patch("bridge.requests.Session") as session:
            http=session.return_value
            http.post.side_effect=[answer({"sid":"A"}),answer({"sid":"B"})]
            http.get.side_effect=[Mock(status_code=200,json=lambda:dict(status="bad",errors=[{"name":"WrongSIDException"}])),answer({"objects":[]})]
            bridge.Saures(self.cfg)
            src=bridge.Saures(self.cfg)
            self.assertEqual(http.post.call_count,1)
            src.call("user/objects")
            self.assertEqual(http.post.call_count,2)
            self.assertEqual(http.get.call_args.kwargs["params"]["sid"],"B")

    def test_duplicate_and_meta(self):
        with patch("bridge.requests.Session") as session,patch("bridge.time.sleep") as wait:
            http=session.return_value
            http.post.return_value=Mock(status_code=200,json=lambda:dict(status="ok",data={"sid":"A"}))
            sensor=dict(readout_dt="today",meters=[dict(sn="sample",unit="Гкал",type=dict(number=13),vals=[12.123])])
            http.get.side_effect=[Mock(status_code=200,json=lambda:dict(status="bad",errors=[{"name":"DuplicateRequestException"}])),Mock(status_code=200,json=lambda:dict(status="ok",data={"sensors":[sensor]}))]
            bridge.Saures(self.cfg).meters(101)
            result=bridge.Saures(self.cfg).heat_meters(101)
            self.assertEqual(result[0]["count"],1)
            self.assertNotIn("vals",result[0])
            self.assertEqual(http.get.call_count,2)
            wait.assert_called_once_with(10)

    def test_saures_no_leaks(self):
        with patch("bridge.requests.Session") as session:
            session.return_value.post.side_effect=bridge.requests.ConnectionError("SECRET",ConnectionResetError("PRIVATE"))
            with self.assertRaises(bridge.Stop) as exc:
                bridge.Saures(self.cfg)
            self.assertIn("SAURES · login",str(exc.exception))
            self.assertIn("ConnectionResetError",str(exc.exception))
            self.assertNotIn("PRIVATE",str(exc.exception))
            self.assertNotIn("SECRET",str(exc.exception))

    def test_service_read(self):
        c=bridge.MosRuClient()
        c._session=Mock()
        c.try_refresh_acst=Mock(return_value=True)
        c._session.get.return_value=Mock(status_code=200,json=lambda:{"devices":[]})
        self.assertEqual(c.read_service_counters(dict(flat="1",paycode="AB")),{"devices":[]})
        c._session.get.assert_called_once()
        params=c._session.get.call_args.kwargs
        self.assertEqual(c._session.get.call_args.args[0],"https://www.mos.ru/api/utility-meter/v1/device")
        self.assertFalse(params["allow_redirects"])
        self.assertEqual(params["params"],{"flat":"1","payer_code":"AB"})
        c.try_refresh_acst.assert_not_called()
        c._session.post.assert_not_called()
        c._session.put.assert_not_called()

    def test_device_refresh(self):
        c=bridge.MosRuClient()
        c._session=Mock()
        c.try_refresh_acst=Mock(return_value=True)
        c._session.get.side_effect=[Mock(status_code=401),Mock(status_code=200,json=lambda:[])]
        self.assertEqual(c.read_service_counters(dict(flat="1",paycode="AB")),[])
        c.try_refresh_acst.assert_called_once()
        c._session.get.side_effect=[Mock(status_code=401),Mock(status_code=401)]
        self.assertRaises(bridge.MosRuAuthError,c.read_service_counters,dict(flat="1",paycode="AB"))
        self.assertEqual(c._session.get.call_count,4)

    def test_device_schema(self):
        from report import device_summary
        import io
        data={"devices":[{"number":"example","id":123456789,"token":"private",
                           "readings":[{"period":"2025-03","value":12.345}]}]}
        with patch("sys.stdout",new_callable=io.StringIO) as stream:
            device_summary(data,[{"sn":"example"}])
        output=stream.getvalue()
        self.assertIn("по number: 1",output)
        self.assertIn("$.devices[].readings[]",output)
        self.assertIn("period:date",output)
        for word in ("example","123456789","token","private","12.345","2025-03"):
            self.assertNotIn(word,output)

    def test_service_independent(self):
        import report
        client=Mock()
        client.list_places.return_value=[dict(user_place_id="PLACE",flat="1",paycode="AB")]
        client._counters_payload.return_value=[]
        client.read_service_counters.return_value={"counter":[]}
        client.get_session_cookies.return_value={}
        with patch.object(report,"Saures",side_effect=bridge.Stop("failed")),patch.object(report,"mos",return_value=client),patch("builtins.print"):
            self.assertEqual(report.heat(self.cfg),1)
            client.read_service_counters.assert_called_once()

class UtilityHeat(unittest.TestCase):
    def setUp(self):
        self.place={"flat":"11","user_place_id":"P"}
        self.rows=[dict(period="2025-01-31",indication=12.159,readonly=False),
                   dict(period="2024-12-31",indication=12.011,readonly=True)]
        self.device=dict(id="demo",number="ABC",model={"class":"heat"},inspection_status="OK",
                         readings=self.rows,recent_reading=dict(self.rows[0]))
        self.data=dict(code="SUCCESS",errors=[],data=dict(address={"flat":"11"},
            active=[dict(number="ABC",model={"class":"water"}),self.device],inactive=[self.device]))
        self.meters=[(bridge.now().isoformat(),dict(meter_id=99,type=dict(number=13),unit="Гкал",sn="ABC",
                     vals=[12.161],state=dict(number=0)))]

    def line(self):
        from report import heat_line
        return heat_line(self.data,self.place,self.meters,"2025-01")

    def test_december_rollover(self):
        self.assertIn("0.148 Гкал",self.line())
        self.assertIn("уже внесено",self.line())

    def test_future_not_current(self):
        self.rows[0]["period"]="2025-02-28"
        self.device["recent_reading"]=self.rows[0]
        self.assertIn("нет записи за 2025-01",self.line())
        self.assertIn("будущие",self.line())

    def test_inactive_never_matched(self):
        self.data["data"]["active"].pop()
        self.assertRaises(bridge.Stop,self.line)

    def test_wrong_flat(self):
        self.place["flat"]="12"
        self.assertRaises(bridge.Stop,self.line)

    def test_conflict(self):
        self.device["recent_reading"]["indication"]=13
        self.assertRaises(bridge.Stop,self.line)

    def test_read_only(self):
        import report
        source,client=Mock(),Mock()
        source.meters.return_value=self.meters
        client.list_places.return_value=[self.place]
        client.read_service_counters.return_value=self.data
        cfg={"objects":[101,202],"routes":[dict(portal="mos",account="P",object=202,meter=12,type=1)]}
        with patch.object(report,"save"):
            self.assertIn("только чтение",list(report.heat_checks(cfg,source,client))[0][2])
        source.meters.assert_called_once_with(202)
        client.send_heat.assert_not_called()
        client.send_reading.assert_not_called()
