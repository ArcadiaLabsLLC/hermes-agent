"""Local stand-ins for Discord and Slack: one HTTP and WebSocket server on 127.0.0.1 each, which the libraries upstream's
adapters use sign in to, listen on and send through. Each has the same four doors for a test: ``push`` a message,
``press`` a button, ``said`` (what the bot wrote) and ``calls`` (every method it asked for). Nothing leaves the machine."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from typing import Any

from aiohttp import WSMsgType, web

BOT = "900000000000000001"


class _App:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.sent: list[dict[str, Any]] = []
        self.sockets: list[web.WebSocketResponse] = []
        self.takes_the_key = True
        self._next = int(time.time() * 1000) << 22
        self._loop = asyncio.new_event_loop()
        started = threading.Event()

        async def start() -> None:
            app = web.Application(client_max_size=10_000_000)
            app.router.add_route("*", "/{path:.*}", self._any)
            self._runner = web.AppRunner(app, access_log=None, shutdown_timeout=0.2)
            await self._runner.setup()
            site = web.TCPSite(self._runner, "127.0.0.1", 0)
            await site.start()
            self.port = site._server.sockets[0].getsockname()[1]
            started.set()

        def run() -> None:
            asyncio.set_event_loop(self._loop)
            self._loop.create_task(start())
            self._loop.run_forever()

        self._thread = threading.Thread(target=run, name=type(self).__name__, daemon=True)
        self._thread.start()
        assert started.wait(10)

    @property
    def said(self) -> list[str]:
        return [str(one.get("content") or one.get("text") or "") for one in list(self.sent)]

    def a_new_id(self) -> str:
        self._next += 1 << 22
        return str(self._next)

    async def _any(self, request: web.Request) -> web.StreamResponse:
        if request.headers.get("Upgrade", "").lower() == "websocket":
            socket = web.WebSocketResponse()
            await socket.prepare(request)
            await self.greet(socket)
            async for message in socket:
                if message.type == WSMsgType.TEXT:
                    await self.hears(socket, json.loads(message.data))
            if socket in self.sockets:
                self.sockets.remove(socket)
            return socket
        if request.content_type == "application/json":
            body = await request.json() if request.can_read_body else {}
        else:
            body = {key: value if isinstance(value, str) else "<file>" for key, value in (await request.post()).items()}
            if "payload_json" in body:
                body = json.loads(body["payload_json"])
        status, answer = self.answers(request.method, "/" + request.match_info["path"], body, request)
        if answer is None:
            return web.Response(status=status)
        # Discord's library reads JSON only of this very type, with no charset beside it.
        return web.Response(status=status, body=json.dumps(answer).encode(), headers={"Content-Type": "application/json"})

    def tell(self, event: dict[str, Any]) -> None:
        async def go() -> None:
            for socket in list(self.sockets):
                await socket.send_str(json.dumps(event))
        asyncio.run_coroutine_threadsafe(go(), self._loop).result(10)

    def close(self) -> None:
        async def stop() -> None:
            for socket in list(self.sockets):
                await socket.close()
            await self._runner.cleanup()
        asyncio.run_coroutine_threadsafe(stop(), self._loop).result(10)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(5)


class FakeDiscord(_App):
    name, chat_of = "discord", staticmethod(lambda who: str(int(who) + 7_000))
    tokens = {"DISCORD_BOT_TOKEN": "OTAwMDAwMDAwMDAwMDAwMDAx.GaBcDe." + "s" * 38}

    def point(self, monkeypatch) -> None:
        import yarl
        from discord.gateway import DiscordWebSocket
        from discord.http import Route

        monkeypatch.setattr(Route, "BASE", f"http://127.0.0.1:{self.port}/api/v10")
        monkeypatch.setattr(DiscordWebSocket, "DEFAULT_GATEWAY", yarl.URL(f"ws://127.0.0.1:{self.port}/"))
        monkeypatch.setenv("HERMES_DISCORD_TEXT_BATCH_DELAY_SECONDS", "0.05")

    @staticmethod
    def _user(who: str, name: str = "Max") -> dict[str, Any]:
        return {"id": who, "username": name, "discriminator": "0", "global_name": name, "avatar": None, "bot": who == BOT}

    async def greet(self, socket) -> None:
        await socket.send_str(json.dumps({"op": 10, "d": {"heartbeat_interval": 30_000}, "s": None, "t": None}))

    async def hears(self, socket, said) -> None:
        if said["op"] == 1:
            await socket.send_str(json.dumps({"op": 11, "d": None, "s": None, "t": None}))
        if said["op"] == 2:
            self.sockets.append(socket)
            await socket.send_str(json.dumps({"op": 0, "t": "READY", "s": 1, "d": {
                "v": 10, "user": self._user(BOT, "bot"), "guilds": [], "session_id": "s", "shard": [0, 1],
                "resume_gateway_url": f"ws://127.0.0.1:{self.port}/", "application": {"id": BOT, "flags": 0}}}))

    def _message(self, where: str, who: str, text: str, name: str = "Max", **more: Any) -> dict[str, Any]:
        return {"id": self.a_new_id(), "channel_id": where, "author": self._user(who, name), "content": text,
                "timestamp": "2026-12-28T00:00:00+00:00", "edited_timestamp": None, "tts": False, "mention_everyone": False,
                "mentions": [], "mention_roles": [], "attachments": [], "embeds": [], "pinned": False, "type": 0,
                "components": [], **more}

    def push(self, text: str, who: str, *, name: str = "Max", picture: bool = False, group: bool = False) -> None:
        more: dict[str, Any] = {"guild_id": "55"} if group else {}
        if picture:
            more["attachments"] = [{"id": self.a_new_id(), "filename": "a.png", "size": 10, "content_type": "image/png",
                                    "url": f"http://127.0.0.1:{self.port}/files/a.png",
                                    "proxy_url": f"http://127.0.0.1:{self.port}/files/a.png"}]
        where = "56" if group else self.chat_of(who)
        self.tell({"op": 0, "t": "MESSAGE_CREATE", "s": 2, "d": self._message(where, who, text, name, **more)})

    def buttons(self) -> dict[str, tuple[str, dict]]:
        """What the last card's buttons say -> how to press one."""
        card = next(one for one in reversed(self.sent) if one.get("components"))
        return {part["label"]: (part["custom_id"], card) for row in card["components"] for part in row["components"]}

    def press(self, button: tuple[str, dict], who: str) -> None:
        custom_id, card = button
        self.tell({"op": 0, "t": "INTERACTION_CREATE", "s": 3, "d": {
            "id": self.a_new_id(), "application_id": BOT, "type": 3, "token": "t", "version": 1, "locale": "en-US",
            "channel_id": card["where"], "channel": {"id": card["where"], "type": 1}, "user": self._user(who),
            "entitlements": [], "authorizing_integration_owners": {}, "attachment_size_limit": 1,
            "data": {"custom_id": custom_id, "component_type": 2},
            "message": {**self._message(card["where"], BOT, card.get("content", "")), "id": card["id"]}}})

    def answers(self, method, path, body, request):
        path = path.removeprefix("/api/v10")
        if not self.takes_the_key:
            return 401, {"message": "401: Unauthorized", "code": 0}
        if path == "/users/@me":
            return 200, self._user(BOT, "bot")
        if path.endswith("/applications/@me"):
            return 200, {"id": BOT, "name": "bot", "description": "", "icon": None, "flags": 0, "bot_public": True,
                         "bot_require_code_grant": False, "summary": "", "verify_key": "", "owner": self._user("1")}
        parts = path.strip("/").split("/")
        self.calls.append(f"{method} {path}")
        if parts[0] == "channels" and method == "POST" and parts[-1] == "messages":
            card = {**body, "id": self.a_new_id(), "where": parts[1]}
            self.sent.append(card)
            return 200, {**self._message(parts[1], BOT, body.get("content") or ""), "id": card["id"],
                         "embeds": body.get("embeds") or []}
        if parts[0] == "channels" and len(parts) == 2:
            return 200, {"id": parts[1], "type": 1, "recipients": [self._user(str(int(parts[1]) - 7_000))], "last_message_id": None}
        if parts[0] == "channels" and method == "PATCH":
            return 200, {**self._message(parts[1], BOT, body.get("content") or ""), "id": parts[3]}
        return 204, None


class FakeSlack(_App):
    name, chat_of = "slack", staticmethod(lambda who: f"D{who}")
    tokens = {"SLACK_BOT_TOKEN": "xoxb-1111111111-" + "b" * 24, "SLACK_APP_TOKEN": "xapp-1-A0001-" + "c" * 24}

    def point(self, monkeypatch) -> None:
        from slack_sdk.web.async_base_client import AsyncBaseClient

        made = AsyncBaseClient.__init__

        def here(client: Any, *args: Any, **kwargs: Any) -> None:
            made(client, *args, **kwargs)
            client.base_url = f"http://127.0.0.1:{self.port}/api/"

        monkeypatch.setattr(AsyncBaseClient, "__init__", here)

    async def greet(self, socket) -> None:
        self.sockets.append(socket)
        await socket.send_str(json.dumps({"type": "hello", "num_connections": 1, "connection_info": {"app_id": "A1"}}))

    async def hears(self, socket, said) -> None:
        self.calls.append("ack")

    def _tell(self, kind: str, payload: dict[str, Any]) -> None:
        self.tell({"type": kind, "envelope_id": self.a_new_id(), "accepts_response_payload": False, "payload": payload})

    def push(self, text: str, who: str, *, name: str = "Max", picture: bool = False, group: bool = False) -> None:
        self.names = {**getattr(self, "names", {}), who: name}
        stamp = f"{time.time():.6f}"
        event = {"type": "message", "user": who, "text": text, "ts": stamp, "event_ts": stamp, "client_msg_id": stamp,
                 "channel": "C56" if group else self.chat_of(who), "channel_type": "channel" if group else "im", "team": "T1"}
        if picture:
            event |= {"subtype": "file_share", "files": [{"id": "F1", "name": "a.png", "mimetype": "image/png", "size": 10,
                      "url_private_download": f"http://127.0.0.1:{self.port}/files/a.png"}]}
        self._tell("events_api", {"type": "event_callback", "team_id": "T1", "api_app_id": "A1", "event_id": self.a_new_id(),
                                  "event": event, "authorizations": [{"team_id": "T1", "user_id": "UBOT", "is_bot": True}]})

    def buttons(self) -> dict[str, tuple[str, dict]]:
        card = next(one for one in reversed(self.sent) if '"actions"' in json.dumps(one.get("blocks") or []))
        blocks = [block for block in card["blocks"] if block["type"] == "actions"]
        return {part["text"]["text"]: (part, card) for block in blocks for part in block["elements"]}

    def press(self, button: tuple[dict, dict], who: str) -> None:
        part, card = button
        self._tell("interactive", {
            "type": "block_actions", "team": {"id": "T1"}, "user": {"id": who, "name": "max", "team_id": "T1"}, "api_app_id": "A1",
            "channel": {"id": card["where"]}, "message": {"ts": card["id"], "blocks": card["blocks"]}, "trigger_id": "1",
            "container": {"type": "message"}, "response_url": f"http://127.0.0.1:{self.port}/api/response",
            "actions": [{**part, "action_ts": "1", "block_id": "b"}]})

    def answers(self, method, path, body, request):
        asked = path.removeprefix("/api/")
        self.calls.append(asked)
        body = {key: json.loads(value) if key in ("blocks", "attachments") and isinstance(value, str) else value
                for key, value in {**request.query, **body}.items()}
        if asked in ("auth.test", "apps.connections.open") and not self.takes_the_key:
            return 200, {"ok": False, "error": "invalid_auth"}
        if asked == "auth.test":
            return 200, {"ok": True, "team_id": "T1", "team": "Team", "user_id": "UBOT", "user": "bot", "bot_id": "B1"}
        if asked == "apps.connections.open":
            return 200, {"ok": True, "url": f"ws://127.0.0.1:{self.port}/link"}
        if asked == "users.info":
            name = getattr(self, "names", {}).get(body.get("user"), "Max")
            return 200, {"ok": True, "user": {"id": body.get("user"), "name": name, "real_name": name, "is_bot": False,
                                              "profile": {"display_name": name, "real_name": name}}}
        if asked == "chat.postMessage":
            stamp = f"{time.time():.6f}"
            self.sent.append({**body, "id": stamp, "where": body["channel"]})
            return 200, {"ok": True, "ts": stamp, "channel": body["channel"], "message": {"ts": stamp}}
        if asked == "chat.update":
            return 200, {"ok": True, "ts": body.get("ts"), "channel": body.get("channel")}
        return 200, {"ok": True, "messages": [], "channel": {"id": body.get("channel")}}
