import unittest
from unittest.mock import patch
from studio.core import Engine,defaults
from studio.personal import *
class HomeTests(unittest.TestCase):
    def test_calendar(self):
        e=Engine(defaults())
        now=time.time()
        event={'start':datetime.fromtimestamp(now+900).isoformat(),'summary':'PRIVATE'}
        items=due([event],now,15)
        self.assertNotIn('PRIVATE',str(items))
        e.last_reminders=set()
        e.put(Activity('Personal','Calendar','Synced',dict(rows=items)),0)
        reminders(e,1,now+1)
        self.assertIn('Productivity',e.layout(1).slots)
        reminders(e,5,now+4600)
        self.assertNotIn('Productivity',e.layout(5).slots)
        self.assertFalse(due([dict(status=2)],now,15,task=True))
    def test_home(self):
        c=defaults()
        with patch('studio.personal.get',return_value={'state':'on'}) as api,patch('studio.personal.secret',return_value=''):
            src=dict(type='Home Assistant',url='http://localhost',entity='alarm.fire')
            self.assertEqual(personal_source('Fire',src,c,0).state,'Alert')
            c['emergency']=['source:Fire']
            self.assertEqual(personal_source('Fire',src,c,0).state,'Emergency')
            self.assertEqual(api.call_args.args[1],'/api/states/alarm.fire')
    def test_tick(self):
        with patch('studio.personal.get',return_value={'tasks':[{'title':'secret'}]}),patch('studio.personal.secret',return_value=''):
            self.assertNotIn('secret',str(personal_source('List',dict(type='TickTick',project='some'),defaults(),0)))

