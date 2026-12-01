#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Unit tests for Desktop-only gateway proxy helpers (no full Cleep session)."""

import logging
import unittest
from unittest.mock import MagicMock, patch

import requests

from cleep.libs.internals.gateway_proxy import (
    build_gateway_handler,
    filter_request_headers,
    filter_response_headers,
    make_json_response,
    peer_base_url,
    proxy_request_to_peer,
)
from cleep.libs.tests.common import get_log_level
from cleep.libs.tests.lib import TestLib

LOG_LEVEL = get_log_level()
AUTH = "X-Cleep-Gateway-Auth"
TARGET = "X-Cleep-Gateway-Target"
PEERS_PATH = "/gw/_peers"


class TestsGatewayProxy(unittest.TestCase):
    def setUp(self):
        TestLib()
        logging.basicConfig(
            level=LOG_LEVEL, format="%(asctime)s %(name)s %(levelname)s : %(message)s"
        )

    def _handler(self, peers=None, self_uuid="self", token="secret", logger=None):
        return build_gateway_handler(
            is_tunnel_open=lambda: True,
            get_token=lambda: token,
            list_peers=lambda: peers or [],
            get_self_uuid=lambda: self_uuid,
            auth_header=AUTH,
            target_header=TARGET,
            peers_path=PEERS_PATH,
            logger=logger,
        )

    @staticmethod
    def _request(path="/", method="GET", token="secret", target=None):
        req = MagicMock()
        req.path = path
        req.method = method
        req.get_header.side_effect = lambda name: (
            token if name == AUTH else target if name == TARGET else None
        )
        return req

    def test_peer_base_url_https(self):
        self.assertEqual(
            peer_base_url({"ip": "192.168.1.10", "port": 443, "ssl": True}),
            "https://192.168.1.10:443",
        )

    def test_filter_drops_gateway_headers(self):
        headers = MagicMock()
        headers.keys.return_value = [
            "Authorization",
            "X-Cleep-Gateway-Auth",
            "X-Cleep-Gateway-Target",
            "Host",
        ]
        headers.get.side_effect = lambda k: {
            "Authorization": "Basic abc",
            "X-Cleep-Gateway-Auth": "tok",
            "X-Cleep-Gateway-Target": "uuid",
            "Host": "public.ngrok.app",
        }[k]
        out = filter_request_headers(
            headers,
            {"host", "x-cleep-gateway-auth", "x-cleep-gateway-target"},
        )
        self.assertEqual(out, {"Authorization": "Basic abc"})

    def test_handler_allows_pass_when_tunnel_closed(self):
        handler = build_gateway_handler(
            is_tunnel_open=lambda: False,
            get_token=lambda: "secret",
            list_peers=lambda: [],
            get_self_uuid=lambda: "self",
            auth_header="X-Cleep-Gateway-Auth",
            target_header="X-Cleep-Gateway-Target",
            peers_path="/gw/_peers",
        )
        req = MagicMock()
        self.assertIsNone(handler(req))

    def test_handler_rejects_missing_token(self):
        handler = build_gateway_handler(
            is_tunnel_open=lambda: True,
            get_token=lambda: "secret",
            list_peers=lambda: [],
            get_self_uuid=lambda: "self",
            auth_header="X-Cleep-Gateway-Auth",
            target_header="X-Cleep-Gateway-Target",
            peers_path="/gw/_peers",
        )
        req = MagicMock()
        req.get_header.return_value = None
        req.path = "/"
        resp = handler(req)
        self.assertEqual(resp.status_code, 403)

    def test_handler_peers_path(self):
        peers = [{"uuid": "p1", "hostname": "pi", "online": True}]
        handler = build_gateway_handler(
            is_tunnel_open=lambda: True,
            get_token=lambda: "secret",
            list_peers=lambda: peers,
            get_self_uuid=lambda: "self",
            auth_header="X-Cleep-Gateway-Auth",
            target_header="X-Cleep-Gateway-Target",
            peers_path="/gw/_peers",
        )
        req = MagicMock()
        req.get_header.side_effect = lambda name: (
            "secret" if "Auth" in name else None
        )
        req.path = "/gw/_peers"
        req.method = "GET"
        resp = handler(req)
        self.assertEqual(resp.status_code, 200)
        body = resp.body if isinstance(resp.body, str) else resp.body.decode()
        self.assertIn("p1", body)

    @patch("cleep.libs.internals.gateway_proxy.proxy_request_to_peer")
    def test_handler_proxies_known_peer(self, proxy_mock):
        proxy_mock.return_value = MagicMock(status_code=200)
        peer = {
            "uuid": "peer-a",
            "hostname": "a",
            "ip": "192.168.1.2",
            "port": 443,
            "ssl": True,
            "online": True,
            "cleepdesktop": False,
        }
        handler = build_gateway_handler(
            is_tunnel_open=lambda: True,
            get_token=lambda: "secret",
            list_peers=lambda: [peer],
            get_self_uuid=lambda: "self",
            auth_header="X-Cleep-Gateway-Auth",
            target_header="X-Cleep-Gateway-Target",
            peers_path="/gw/_peers",
        )
        req = MagicMock()
        req.get_header.side_effect = lambda name: (
            "secret" if "Auth" in name else "peer-a" if "Target" in name else None
        )
        req.path = "/command"
        resp = handler(req)
        proxy_mock.assert_called_once()
        self.assertEqual(resp.status_code, 200)

    def test_handler_unknown_peer_404(self):
        handler = build_gateway_handler(
            is_tunnel_open=lambda: True,
            get_token=lambda: "secret",
            list_peers=lambda: [],
            get_self_uuid=lambda: "self",
            auth_header="X-Cleep-Gateway-Auth",
            target_header="X-Cleep-Gateway-Target",
            peers_path="/gw/_peers",
        )
        req = MagicMock()
        req.get_header.side_effect = lambda name: (
            "secret" if "Auth" in name else "missing" if "Target" in name else None
        )
        req.path = "/"
        resp = handler(req)
        self.assertEqual(resp.status_code, 404)

    def test_filter_response_headers(self):
        out = filter_response_headers(
            {
                "Content-Type": "text/html",
                "Content-Length": "12",
                "Transfer-Encoding": "chunked",
                "Content-Encoding": "gzip",
                "X-Custom": "yes",
            }
        )
        self.assertEqual(out, {"Content-Type": "text/html", "X-Custom": "yes"})

    def test_peer_base_url_no_ip(self):
        self.assertIsNone(peer_base_url({"port": 80}))
        self.assertIsNone(peer_base_url({"ip": ""}))

    def test_peer_base_url_default_ports(self):
        self.assertEqual(peer_base_url({"ip": "10.0.0.1"}), "http://10.0.0.1:80")
        self.assertEqual(
            peer_base_url({"ip": "10.0.0.1", "ssl": True}), "https://10.0.0.1:443"
        )
        self.assertEqual(
            peer_base_url({"ip": "10.0.0.1", "port": 8080}), "http://10.0.0.1:8080"
        )

    def test_make_json_response(self):
        resp = make_json_response({"a": 1}, status=201)
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.body, '{"a": 1}')
        self.assertEqual(resp.headers["Content-Type"], "application/json")

    def test_proxy_request_to_peer_no_address(self):
        resp = proxy_request_to_peer(MagicMock(), {"uuid": "p"})
        self.assertEqual(resp.status_code, 502)
        self.assertEqual(resp.body, "Peer has no address")

    @staticmethod
    def _proxy_request(method="GET", path="/command", query="", body=b""):
        req = MagicMock()
        req.path = path
        req.method = method
        req.query_string = query
        req.body.read.return_value = body
        headers = {
            "Authorization": "Basic abc",
            "Host": "public.ngrok.app",
            AUTH: "secret",
        }
        req.headers.keys.return_value = list(headers.keys())
        req.headers.get.side_effect = lambda k: headers[k]
        return req

    @patch("cleep.libs.internals.gateway_proxy.requests.request")
    def test_proxy_request_to_peer_get_with_query(self, request_mock):
        upstream = MagicMock(status_code=200, raw=b"raw")
        upstream.headers = {"Content-Type": "text/plain", "Content-Length": "3"}
        request_mock.return_value = upstream
        peer = {"ip": "192.168.1.2", "port": 8080, "ssl": False}

        resp = proxy_request_to_peer(
            self._proxy_request(query="a=1&b=2"), peer, timeout=5, verify_ssl=True
        )

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.body, b"raw")
        self.assertEqual(resp.headers["Content-Type"], "text/plain")
        self.assertNotIn("Content-Length", resp.headers)
        request_mock.assert_called_once_with(
            method="GET",
            url="http://192.168.1.2:8080/command?a=1&b=2",
            headers={"Authorization": "Basic abc"},
            data=None,
            stream=True,
            timeout=5,
            allow_redirects=False,
            verify=True,
        )

    @patch("cleep.libs.internals.gateway_proxy.requests.request")
    def test_proxy_request_to_peer_empty_path_no_query(self, request_mock):
        request_mock.return_value = MagicMock(status_code=204, raw=b"", headers={})

        proxy_request_to_peer(
            self._proxy_request(path=""), {"ip": "192.168.1.2", "port": 80}
        )

        self.assertEqual(request_mock.call_args.kwargs["url"], "http://192.168.1.2:80/")

    @patch("cleep.libs.internals.gateway_proxy.requests.request")
    def test_proxy_request_to_peer_post_body(self, request_mock):
        request_mock.return_value = MagicMock(status_code=201, raw=b"", headers={})
        peer = {"ip": "192.168.1.2", "port": 443, "ssl": True}

        resp = proxy_request_to_peer(
            self._proxy_request(method="POST", body=b'{"x": 1}'), peer
        )

        self.assertEqual(resp.status_code, 201)
        kwargs = request_mock.call_args.kwargs
        self.assertEqual(kwargs["method"], "POST")
        self.assertEqual(kwargs["data"], b'{"x": 1}')
        self.assertEqual(kwargs["url"], "https://192.168.1.2:443/command")
        self.assertFalse(kwargs["verify"])

    @patch("cleep.libs.internals.gateway_proxy.requests.request")
    def test_proxy_request_to_peer_request_exception(self, request_mock):
        request_mock.side_effect = requests.RequestException("boom")

        resp = proxy_request_to_peer(
            self._proxy_request(), {"ip": "192.168.1.2", "port": 80}
        )

        self.assertEqual(resp.status_code, 502)
        self.assertIn("Upstream error: boom", resp.body)

    def test_handler_without_get_header(self):
        handler = self._handler(peers=[{"uuid": "p1"}])
        req = MagicMock(spec=["path", "method", "headers"])
        req.path = PEERS_PATH
        req.method = "GET"
        req.headers = {AUTH: "secret"}

        resp = handler(req)
        self.assertEqual(resp.status_code, 200)

        # lowercase header names fallback
        req.headers = {AUTH.lower(): "secret", TARGET.lower(): "self"}
        req.path = "/other"
        self.assertIsNone(handler(req))

        # missing token
        req.headers = {}
        self.assertEqual(handler(req).status_code, 403)

    def test_handler_logs_warning_on_bad_token(self):
        logger = MagicMock()
        handler = self._handler(logger=logger)

        resp = handler(self._request(token="wrong"))

        self.assertEqual(resp.status_code, 403)
        logger.warning.assert_called_once()

    def test_handler_rejects_when_no_expected_token(self):
        handler = self._handler(token=None)
        self.assertEqual(handler(self._request(token=None)).status_code, 403)

    def test_handler_peers_path_post_405(self):
        handler = self._handler()
        resp = handler(self._request(path=PEERS_PATH, method="POST"))
        self.assertEqual(resp.status_code, 405)

    def test_handler_peers_path_trailing_slash(self):
        handler = self._handler(peers=[{"uuid": "p1"}])
        resp = handler(self._request(path=PEERS_PATH + "/"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("p1", resp.body)

    def test_handler_passthrough_no_target(self):
        handler = self._handler()
        self.assertIsNone(handler(self._request(path="/command", target=None)))

    def test_handler_passthrough_self_uuid(self):
        handler = self._handler(self_uuid="self")
        self.assertIsNone(handler(self._request(path="/command", target="self")))

    def test_handler_empty_path_passthrough(self):
        handler = self._handler()
        req = self._request(path=None)
        self.assertIsNone(handler(req))

    def test_handler_cleepdesktop_peer_404(self):
        handler = self._handler(
            peers=[{"uuid": "desk", "cleepdesktop": True, "online": True}]
        )
        resp = handler(self._request(target="desk"))
        self.assertEqual(resp.status_code, 404)

    def test_handler_peer_offline_502(self):
        handler = self._handler(
            peers=[{"uuid": "p1", "ip": "1.2.3.4", "online": False}]
        )
        resp = handler(self._request(target="p1"))
        self.assertEqual(resp.status_code, 502)
        self.assertEqual(resp.body, "Peer offline")
