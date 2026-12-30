import os
import tempfile
import unittest
from unittest.mock import patch
from aiohttp.test_utils import TestClient, TestServer
from app import Workspace, application, destinations


class Tests(unittest.IsolatedAsyncioTestCase):
    def test_invalid(self):
        for url in ['http://invalid', 'https://user@invalid', 'file:///tmp']:
            with self.assertRaises(ValueError):
                destinations('{"sample":"' + url + '"}')

    async def test_window_reuse(self):
        state = Workspace({str(i): 'https://example.org' for i in range(34)})
        tabs = []

        async def call(method, **args):
            if method == 'Target.getTargets':
                return dict(targetInfos=tabs)
            if method == 'Target.createTarget':
                self.assertTrue(args['newWindow'])
                tabs.append(dict(type='page', targetId=str(len(tabs)), url='https://login.example.org'))
                return tabs[-1]
            return dict(windowId=int(args['targetId']))

        for _ in range(2):
            self.assertEqual([i for i in range(34)],
                             [(await state.route(str(i), call))['window'] for i in range(34)])
        self.assertEqual(len(tabs), 34)

    async def test_control(self):
        state = Workspace({'test': 'https://example.org'})
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, NOVNC_DIR=root, AGENT_TOKEN='a'*32):
            async with TestClient(TestServer(application(state))) as client:
                self.assertEqual((await client.post('/mcp')).status, 401)
                self.assertEqual((await client.get('/desktop')).status, 401)
                state.human = True
                req = dict(id=1, method='tools/call', params=dict(name='open_workspace', arguments=dict(name='test')))
                r = await client.post('/mcp', json=req, headers={'Authorization': 'Bearer '+'a'*32})
                self.assertTrue((await r.json())['result']['isError'])
