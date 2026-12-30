# BiziOps Browser

A self-hosted single-profile desktop with window selection over MCP and human takeover over noVNC. Early preview. Each instance runs Chromium, Xvfb and Openbox as UID 1000. Supply a compatible Chrome binary via BROWSER_BIN in a derived image if licensed separately.

Build with `docker build -t browser .`. Mount a dedicated writable volume at /profile. Use one replica, Recreate updates and a runtime supporting the Chromium sandbox. Never share a live profile. Browser data persists, but in-memory window assignments reset on restart. Sites decide whether sessions expire.

## Private deployment

Keep port 8080 private. Serve over a trusted TLS identity gateway that strips client Authorization headers and injects distinct secrets for authenticated roles. Never expose the local display or debugging ports. Use network policy to deny access to untrusted destinations and internal resources. The desktop operator can access the full browser identity.

* Set DESTINATIONS to a JSON object such as `{"docs":"https://example.org/"}`. This controls launch shortcuts, not subsequent browsing or redirects.
* Set AGENT_TOKEN via a secret reference. POST authenticated JSON-RPC to /mcp (Bearer, 32+ random characters). The only tool is open_workspace with a name argument. No arbitrary script, password, cookie, or form submission tools.
* Use a different OPERATOR_TOKEN and set OPERATOR_ORIGIN to the exact HTTPS console origin. Serve /ui/vnc.html?path=desktop&autoconnect=true on that origin. The gateway injects the operator token for the /desktop WebSocket. While connected, agent opens are rejected.
* Missing credentials disable the corresponding API. GET /ready checks CDP and VNC, not website login.
* Run tests with Python 3.12 and aiohttp using `python -m unittest`.

No tenant data, account lists or credentials belong in this repository. Apache-2.0 covers the application. System packages retain their upstream licenses.

## Kubernetes preview

[deploy/browser.json](deploy/browser.json) defines a private ClusterIP, a single Recreate deployment and a new 2 GiB claim using the default storage class. Install in an isolated namespace with a writable volume for UID 1000, sandbox support and pull access to the pinned package. No routes, secrets or public ingress are bundled. The preview intentionally disables operator and agent access until configured. Treat the volume as sensitive, retain it on shutdown, and back it up separately before upgrades.

The default Docker security policy on some hosts denies Linux user namespaces. A successful image build does not prove sandbox support. Check `unshare -Urnpf true` as the runtime user under the intended isolation policy before onboarding any account. If unavailable, choose a compatible isolated runtime. Keep the Chrome sandbox enabled. The GitHub desktop test uses stock Chrome in a disposable VM and checks same-domain window selection through MCP. It does not validate a target cluster or persistent login.
