"""Offline ha-bambulab entity contracts. No device or profile access."""
import unittest
from unittest.mock import patch
from studio import bambu_ha as ha
from studio.familiars import BAMBU,select
from studio.core import defaults,Layout,Engine
from studio.hud import render
from studio.runtime import read_source,reconcile
from studio.config import check


def row(value,**attrs):
    return {'state':str(value),'attributes':attrs}


def job(state='running',**fields):
    return ha.snapshot(BAMBU,{'print_status':row(state),**fields})


class HomeAssistantBambu(unittest.TestCase):
    def setUp(self):
        self.cfg=defaults()
        self.cfg['services']['HA']=dict(type='Home Assistant',enabled=True,url='http://127.0.0.1:8123',
                                        entity='binary_sensor.test')
        self.source=ha.template(self.cfg['services'])
        self.cfg['services'][BAMBU]=self.source

    def test_bound_key_and_selected_gets(self):
        self.assertFalse(self.source['enabled'])
        check(self.cfg)
        self.source.update(enabled=True,entities={'print_status':'sensor.demo_status',
            'print_progress':'sensor.demo_progress','print_error':'binary_sensor.demo_error'})
        check(self.cfg)
        url=self.cfg['services']['HA']['url']
        with patch.object(ha,'secret',return_value='fixture') as key,patch.object(ha,'get') as get:
            get.side_effect=[dict(row('running'),entity_id='sensor.demo_status'),
                             dict(row(7),entity_id='sensor.demo_progress'),RuntimeError()]
            x=read_source(BAMBU,self.source,self.cfg,0)
            key.assert_called_once_with(ha.home_key(url))
            self.assertEqual([c.args for c in get.call_args_list],[(url,'/api/states/'+i,'fixture') for i in self.source['entities'].values()])
            self.assertEqual(x.data['progress'],.07)
            self.assertIsNone(x.data['print_error'])

    def test_bad_mapping_and_credentials(self):
        self.source['enabled']=True
        for v in ('','switch.nozzle','sensor.foo/../../services','sensor.x?key','sensor.foo\n'):
            self.source['entities']['print_status']=v
            with self.assertRaises(ValueError):check(self.cfg)
        self.source['entities']['print_status']='sensor.status'
        with patch.object(ha,'secret',return_value=''),patch.object(ha,'get') as get:
            with self.assertRaises(ConnectionError):ha.poll(BAMBU,self.source)
            get.assert_not_called()

    def test_cloud_readings(self):
        x=job(print_progress=row(1),current_layer=row(19),total_layers=row(110),
              remaining_time=row(1.5,unit_of_measurement='h'),nozzle_temp=row(220),
              bed_temp=row(140,unit_of_measurement='°F'),chamber_temp=row('unavailable'))
        self.assertEqual(x.state,'Printing')
        self.assertEqual([x.data[k] for k in ('progress','layer','layers','eta','nozzle','bed','chamber')],
                         [.01,19,110,5400,220,60,None])
        self.assertIsNone(job(print_progress=row('nan')).data['progress'])
        self.assertIsNone(job(print_progress=row(101)).data['progress'])

    def test_all_seven_and_ams_panel(self):
        trays={k:row('Spool',active=k=='tray_7',type='PETG',remain=43,color='#11CCFF') for k in ha.TRAYS}
        x=job(**trays,humidity=row(39),temperature=row(28),ams_status=row('filament_loaded'))
        self.assertEqual((len(x.data['ams']),x.data['active_slot'],x.data['material'],x.data['ams_humidity'],x.data['ams_temp']),
                         (7,7,'PETG',39,28))
        self.assertEqual(x.state,'Printing')
        self.assertIn('7',x.data['feed'])
        self.assertEqual(x.data['ams'][7]['remain'],43)
        layout=Layout(['Printing']*5,{'Printing':[x]},'#00DDFF')
        for now in (0,15,30,45,60):
            images=render(layout,self.cfg,now)
            self.assertTrue(len(images)==5 and all(im.size==(128,128) for im in images))

    def test_fault_and_change_priority(self):
        self.assertEqual(select(job(ams_status=row('changing_filament'))),'Change')
        self.assertEqual(select(job(ams_status=row('loading'))),'AMS')
        x=job(hms_errors=row('on',error_1={'description':'Inspect feeder','code':'123'}),
              ams_status=row('changing_filament'))
        self.assertEqual((x.state,select(x),x.data['reason']),('Error','HMS','Inspect feeder'))
        self.assertEqual(job(print_error=row('on')).state,'Error')
        self.assertIsNone(job(hms_errors=row('unavailable')).data['hms_active'])
        self.assertEqual(job(print_error=row('off'),hms_errors=row('off')).state,'Printing')

    def test_status_and_lost_connection(self):
        for state,label in [('pause','Paused'),('failed','Error'),('finish','Completed'),('idle','Idle'),
                            ('prepare','Starting'),('offline','Unavailable')]:
            self.assertEqual(job(state).state,label)
        with self.assertRaises(ConnectionError):job('unavailable')
        engine=Engine(self.cfg)
        reconcile(engine,BAMBU,self.source,job(),5)
        reconcile(engine,BAMBU,self.source,job(online=row('off')),11)
        self.assertIn('Printing',engine.layout(12).slots)
        self.assertEqual(select(engine.jobs['source:'+BAMBU]),'Offline')


    def test_unknown_capacity_and_missing_trays(self):
        x=job(tray_2=row('ABS',active=True,type='ABS',remain=0,remain_enabled=False),
              tray_3=row('unavailable',active=True,type='PLA'),tray_5=row('empty',empty=True))
        self.assertEqual(x.data['active_slot'],2)
        self.assertIsNone(x.data['ams'][2]['remain'])
        self.assertNotIn(3,x.data['ams'])
        self.assertTrue(x.data['ams'][5]['empty'])

    def test_offline_short_circuit(self):
        self.source.update(enabled=True,entities={'print_status':'sensor.demo_status','online':'binary_sensor.demo_online'})
        with patch.object(ha,'secret',return_value='fixture'),patch.object(ha,'get') as get:
            get.return_value=dict(row('off'),entity_id='binary_sensor.demo_online')
            self.assertEqual(ha.poll(BAMBU,self.source).state,'Unavailable')
            self.assertEqual(get.call_count,1)
