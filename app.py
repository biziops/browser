"""One isolated desktop. No cookies, URLs or page content in API responses."""
import asyncio
import hmac
import json
import os
import re
from urllib.parse import urlsplit

from aiohttp import ClientSession, ClientTimeout, WSMsgType, web

CDP = 'http://127.0.0.1:9222/json/version'


def destinations(raw):
    items = json.loads(raw)
    if not isinstance(items, dict):
        raise ValueError('Expected a map')
    for key, url in items.items():
        u = urlsplit(url)
        if not (re.fullmatch('[a-z0-9-]{1,48}', key) and u.scheme == 'https'
                and u.hostname and not u.username and '@' not in u.netloc):
            raise ValueError('Invalid destination')
    return items


class Workspace:
    def __init__(self, sites):
        self.sites = sites
        self.targets = {}
        self.lock = asyncio.Lock()
        self.human = None

    async def route(self, name, call):
        # Bind by target identity, even across shared sign-in domains.
        if name not in self.sites:
            raise ValueError('Unknown destination')
        pages = (await call('Target.getTargets'))['targetInfos']
        live = {p['targetId'] for p in pages if p['type'] == 'page'}
        target = self.targets.get(name)
        if target not in live:
            result = await call('Target.createTarget', url=self.sites[name], newWindow=True)
            target = self.targets[name] = result['targetId']
        await call('Target.activateTarget', targetId=target)
        return {'destination': name, 'window': (
            await call('Browser.getWindowForTarget', targetId=target))['windowId']}


async def endpoint(session):
    async with session.get(CDP, allow_redirects=False) as response:
        url = (await response.json(content_type=None))['webSocketDebuggerUrl']
        if not re.fullmatch(r'ws://127\.0\.0\.1:9222/devtools/browser/[a-f0-9-]+', url):
            raise ValueError('Unexpected endpoint')
        return url


async def open_site(state, name):
    async with ClientSession() as client:
        async with client.ws_connect(await endpoint(client)) as ws:
            seq = 0

            async def call(method, **params):
                nonlocal seq
                seq += 1
                await ws.send_json(dict(id=seq, method=method, params=params))
                while True:
                    reply = await ws.receive_json()
                    if reply.get('id') == seq:
                        return reply['result']

            return await state.route(name, call)


async def ready(request):
    try:
        async with ClientSession(timeout=ClientTimeout(total=2)) as client:
            await endpoint(client)
        _, writer = await asyncio.wait_for(asyncio.open_connection('127.0.0.1', 5900), 2)
        writer.close()
        return web.Response(text='ready')
    except Exception:
        return web.Response(status=503)


def authorized(request, role):
    key = os.getenv(role + '_TOKEN', '')
    return len(key) >= 32 and hmac.compare_digest(
        request.headers.get('Authorization', '').encode(), ('Bearer ' + key).encode())


def application(state):
    app = web.Application(client_max_size=16384)

    async def mcp(request):
        if not authorized(request, 'AGENT') or request.headers.get('Origin'):
            raise web.HTTPUnauthorized()
        try:
            q = await request.json()
            method = q['method']
            args = q.get('params', {})
        except Exception:
            raise web.HTTPBadRequest()
        if 'id' not in q:
            return web.Response(status=202)
        reply = dict(jsonrpc='2.0', id=q['id'])
        if method == 'initialize':
            reply['result'] = dict(protocolVersion='2025-06-18', capabilities={'tools': {}},
                                   serverInfo=dict(name='browser', version='0.1.0'))
        elif method == 'ping':
            reply['result'] = {}
        elif method == 'tools/list':
            reply['result'] = {'tools': [dict(name='open_workspace', description='Focus a configured window',
                inputSchema=dict(type='object', properties={'name': dict(type='string', enum=list(state.sites))},
                                 required=['name'], additionalProperties=False))] if state.sites else []}
        elif method == 'tools/call' and args.get('name') == 'open_workspace':
            name = args.get('arguments', {}).get('name')
            async with state.lock:
                message = 'Operator has control'
                error = True
                if state.human is None:
                    try:
                        result = await asyncio.wait_for(open_site(state, name), 10)
                        message, error = json.dumps(result), False
                    except Exception:
                        message = 'Window unavailable'
                reply['result'] = dict(isError=error, content=[dict(type='text', text=message)])
        else:
            reply['error'] = dict(code=-32601, message='Unsupported method')
        return web.json_response(reply)

    async def desktop(request):
        # A trusted identity gateway injects this header after authenticating the operator.
        if not authorized(request, 'OPERATOR'):
            raise web.HTTPUnauthorized()
        if request.path != '/desktop':
            raise web.HTTPNotFound()
        origin = os.getenv('OPERATOR_ORIGIN')
        if not origin or request.headers.get('Origin') != origin:
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(protocols=('binary',), heartbeat=20)
        async with state.lock:
            if state.human is not None:
                raise web.HTTPConflict()
            state.human = ws
        writer = None
        tasks = []
        try:
            reader, writer = await asyncio.open_connection('127.0.0.1', 5900)
            await ws.prepare(request)

            async def send():
                while data := await reader.read(65536):
                    await ws.send_bytes(data)

            async def receive():
                async for msg in ws:
                    if msg.type != WSMsgType.BINARY:
                        break
                    writer.write(msg.data)
                    await writer.drain()

            tasks = [asyncio.create_task(f()) for f in (send, receive)]
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in tasks:
                t.cancel()
            if writer:
                writer.close()
            await asyncio.gather(*tasks, return_exceptions=True)
            state.human = None
        return ws

    app.router.add_get('/ready', ready)
    app.router.add_post('/mcp', mcp)
    app.router.add_get('/desktop', desktop)
    app.router.add_static('/ui/', os.getenv('NOVNC_DIR', '/usr/share/novnc'), follow_symlinks=False)
    return app


if __name__ == '__main__':
    sites = destinations(os.getenv('DESTINATIONS', '{}'))
    web.run_app(application(Workspace(sites)), host='0.0.0.0', port=8080, access_log=None)
