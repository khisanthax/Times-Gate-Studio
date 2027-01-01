"""Local integration regression. No network or owner profiles required."""
import unittest
from unittest.mock import patch,Mock
from studio.sources import home_key,poll_printer
from studio.resin import endpoint,resin_data,status
from studio.personal import personal_source
from studio.config import defaults,check
from studio.runtime import Live
from studio.hud import render


class Resin(unittest.TestCase):
    def test_address(self):
        for ip in ('8.8.8.8','127.0.0.1','169.254.1.8','0.0.0.0','bad@192.168.1.3'):
            with self.assertRaises(ValueError):
                endpoint('ws://'+ip+':3030/websocket')
        with self.assertRaises(ValueError):
            endpoint('ws://192.168.1.4:3030/websocket?cmd=1')

    def test_only_status(self):
        import json
        board='0000000000000001'
        client=Mock()
        event=dict(MainboardID=board,Topic='sdcp/status/'+board,Status={'CurrentStatus':[0]})
        client.recv.side_effect=[json.dumps(dict(event,MainboardID='other')),json.dumps(event)]
        with patch('studio.resin.identify',return_value=board),patch('studio.resin.connect') as ws:
            ws.return_value.__enter__.return_value=client
            self.assertEqual(status('ws://192.168.1.4:3030/websocket'),event['Status'])
            client.send.assert_called_once()
            self.assertEqual(json.loads(client.send.call_args.args[0])['Data']['Cmd'],0)
            self.assertIsNone(ws.call_args.kwargs['proxy'])

    def test_resin_states(self):
        cfg=defaults()
        e=Live(cfg)
        try:
            for code,label in [(3,'Printing'),(6,'Paused'),(4,'Printing'),(9,'Completed')]:
                info=dict(Status=code,CurrentLayer=17,TotalLayer=20,CurrentTicks=12000,TotalTicks=92000)
                snap=dict(PrintInfo=info,CurrentStatus=[0 if code==9 else 1])
                x=resin_data('Resin',snap)
                self.assertEqual(x.state,label)
                self.assertEqual(x.data['eta'],80)
                self.assertEqual(x.data['progress'],1 if code==9 else .85)
                e.put(x,code)
                self.assertEqual(len(render(e.layout(code),cfg,code)),5)
            snap['PrintInfo'].update(Status=6)
            self.assertEqual(resin_data('R',snap).state,'Idle')
            snap['CurrentStatus']=[1]
            info['ErrorNumber']=2
            self.assertEqual(resin_data('R',snap).state,'Error')
        finally:e.shutdown()


class Material(unittest.TestCase):
    def read(self,mode,id_value,gate=0):
        mmu=dict(gate=gate,gate_spool_id=[id_value],gate_material=['PLA'])
        reply=dict(result=dict(status=dict(print_stats=dict(state='printing'),mmu=mmu)))
        def api(url,path,*args):
            self.assertNotIn('POST',path)
            if path.startswith('/printer/objects/query'):return reply
            if path=='/server/spoolman/spool_id':return dict(result=dict(spool_id=id_value))
            if path=='/api/v1/spool/7':return dict(id=7,filament=dict(material='PETG'),remaining_weight=0)
            raise RuntimeError()
        with patch('studio.sources.get',side_effect=api) as request,patch('studio.sources.secret',return_value=''):
            row=poll_printer('Fixture',dict(type='Moonraker',url='http://localhost',inventory='http://localhost:7912',spool=mode))
            return row.data,request.call_count

    def test_mms_target_is_not_active_spool(self):
        from studio.sources import printer_data
        slots={'0':dict(is_empty=False,spool_id=99),'1':dict(is_empty=True)}
        obj={'print_stats':{'state':'printing'},'mms':{'slots':slots},
             'mms swap':dict(is_running=True,slot_num_to=0)}
        x=printer_data('MMS',dict(result=dict(status=obj)))
        self.assertEqual(x.state,'Filament change')
        self.assertNotIn('spool_id',x.data)
        obj['mms swap']['is_running']=False
        x=printer_data('MMS',dict(result=dict(status=obj)))
        self.assertEqual(x.data['feed'],'MMS 1/2 loaded')

    def test_active_spool(self):
        row,count=self.read('active',7)
        self.assertEqual(count,3)
        self.assertEqual((row['grams'],row['material']),(0,'PETG'))

    def test_gate(self):
        row,count=self.read('gate',7)
        self.assertEqual(count,2)
        self.assertEqual(row['material'],'PETG')
        for gate,ident in [(-1,7),(4,7),(0,-1),(0,None)]:
            row,count=self.read('gate',ident,gate)
            self.assertEqual(count,1)
            self.assertNotIn('grams',row)

    def test_optional_inventory_failure(self):
        row,_=self.read('active',9)
        self.assertNotIn('grams',row)
        self.assertEqual(row['material'],'PLA')


class Home(unittest.TestCase):
    def test_shared_endpoint(self):
        self.assertEqual(home_key('http://localhost/'),home_key('http://localhost'))
        self.assertNotEqual(home_key('http://localhost'),home_key('http://localhost:8123'))
        cfg=defaults()
        config=dict(type='Home Assistant',entity='binary_sensor.entry',url='http://localhost')
        with patch('studio.personal.secret',return_value='dummy') as key,patch('studio.personal.get') as api:
            api.return_value={'state':'off'}
            self.assertIsNone(personal_source('Door',config,cfg,0))
            api.return_value={'state':'on','attributes':{'device_class':'door'}}
            event=personal_source('Door',config,cfg,0)
            self.assertEqual((event.state,event.data['value']),('Alert','Open'))
            key.assert_called_with(home_key(config['url']))
            api.return_value={'state':'unavailable'}
            with self.assertRaises(ConnectionError):personal_source('Door',config,cfg,0)

    def test_home_weather(self):
        cfg=defaults()
        config=dict(type='HA Weather',entity='weather.test',url='http://localhost')
        cfg['services']['Local weather']=config
        check(cfg)
        with patch('studio.personal.secret',return_value=''),patch('studio.personal.get') as api:
            api.return_value=dict(state='sunny',attributes=dict(temperature=85,temperature_unit='F',wind_speed=5,wind_speed_unit='mph'))
            event=personal_source('Local weather',config,cfg,0)
            self.assertEqual(event.data['unit'],'F')
            self.assertAlmostEqual(event.data['wind'],8.04672)
            api.return_value['state']='unknown'
            with self.assertRaises(ConnectionError):personal_source('Local weather',config,cfg,0)

