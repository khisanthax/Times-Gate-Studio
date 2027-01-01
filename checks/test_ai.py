import tempfile,unittest
from unittest.mock import patch
from studio import ai
from studio.core import Engine,defaults
from pathlib import Path
class Agent(unittest.TestCase):
    def test_signal(self):
        with tempfile.TemporaryDirectory() as d, patch.object(ai,'INBOX',Path(d)):
            eng=Engine(defaults())
            ai.emit('Codex','Working','a')
            ai.emit('ChatGPT','Thinking','b')
            ai.signals(eng,1)
            self.assertEqual(len(eng.jobs),2)
            ai.emit('ChatGPT','Completed','b')
            ai.signals(eng,2)
            eng.layout(13)
            self.assertEqual(len(eng.jobs),1)
            with self.assertRaises(ValueError):ai.emit('Codex','Working','../escape')

