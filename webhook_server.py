#!/usr/bin/env python3
"""
Webhook Trigger Server
Receives webhooks and triggers actions based on configurable rules.
Run: python3 webhook_server.py [--config config.json] [--port 8080]
"""

import http.server
import json
import logging
import os
import sys
import urllib.request
import urllib.error
import ssl
import re
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


DEFAULT_CONFIG = {
    "host": "0.0.0.0",
    "port": 8080,
    "ssl": False,
    "certfile": "",
    "keyfile": "",
    "triggers": [],
    "actions": {},
    "auth": None,  # {"header": "X-API-Key", "value": "secret"}
}


class TriggerEngine:
    """Evaluates webhook content against triggers and executes actions."""
    
    def __init__(self, config: dict):
        self.config = config
        self.actions = config.get("actions", {})
        self.triggers = config.get("triggers", [])
    
    def get_nested(self, data: dict, path: str) -> Any:
        """Get value from nested dict using dot notation."""
        if not path:
            return data
        keys = path.split(".")
        val = data
        for key in keys:
            if isinstance(val, dict):
                val = val.get(key)
            elif isinstance(val, list) and key.isdigit():
                idx = int(key)
                val = val[idx] if idx < len(val) else None
            else:
                return None
        return val
    
    def evaluate_condition(self, condition: dict, payload: dict) -> bool:
        """Evaluate a single condition against the payload."""
        field = condition.get("field", "")
        operator = condition.get("operator", "==")
        value = condition.get("value")
        
        actual = self.get_nested(payload, field)
        
        if operator == "exists":
            return actual is not None
        if operator == "not_exists":
            return actual is None
        if operator == "empty":
            return not actual
        if operator == "contains":
            return value in (str(actual) if actual else "")
        if operator == "not_contains":
            return value not in (str(actual) if actual else "")
        if operator == "startswith":
            return str(actual).startswith(str(value)) if actual else False
        if operator == "endswith":
            return str(actual).endswith(str(value)) if actual else False
        if operator == "regex":
            return bool(re.search(str(value), str(actual) if actual else ""))
        if operator == "==":
            return actual == value
        if operator == "!=":
            return actual != value
        if operator == ">":
            return float(actual or 0) > float(value)
        if operator == "<":
            return float(actual or 0) < float(value)
        if operator == ">=":
            return float(actual or 0) >= float(value)
        if operator == "<=":
            return float(actual or 0) <= float(value)
        if operator == "in":
            return actual in (value if isinstance(value, list) else [value])
        
        return False
    
    def evaluate_trigger(self, trigger: dict, payload: dict) -> bool:
        """Evaluate all conditions in a trigger."""
        conditions = trigger.get("conditions", [])
        match_type = trigger.get("match", "all")  # all or any
        
        if not conditions:
            return True
        
        results = [self.evaluate_condition(c, payload) for c in conditions]
        
        if match_type == "all":
            return all(results)
        return any(results)
    
    async def execute_action(self, action: dict, payload: dict, trigger_name: str):
        """Execute an action."""
        action_type = action.get("type")
        
        if action_type == "webhook":
            await self._action_webhook(action, payload, trigger_name)
        elif action_type == "command":
            await self._action_command(action, payload, trigger_name)
        elif action_type == "log":
            self._action_log(action, payload, trigger_name)
        elif action_type == "forward":
            await self._action_forward(action, payload, trigger_name)
        else:
            logger.warning(f"[WARN] Unknown action type: {action_type}")
    
    async def _action_webhook(self, action: dict, payload: dict, trigger_name: str):
        """Send a webhook to a URL."""
        url = action.get("url")
        method = action.get("method", "POST")
        headers = action.get("headers", {})
        
        # Template support: {{payload.field}}
        body = json.dumps(payload, indent=2)
        for key, value in action.items():
            if isinstance(value, str):
                # Simple template replacement
                for pkey in re.findall(r'\{\{(\w+(?:\.\w+)*)\}\}', value):
                    replacement = self.get_nested(payload, pkey)
                    value = value.replace("{{" + pkey + "}}", str(replacement or ""))
                action[key] = value
        
        if action.get("body_template"):
            body = action["body_template"]
            # Replace {{payload.field}} in body
            for match in re.findall(r'\{\{(\w+(?:\.\w+)*)\}\}', body):
                replacement = self.get_nested(payload, match)
                body = body.replace("{{" + match + "}}", str(replacement or ""))
        
        req = urllib.request.Request(
            url, data=body.encode("utf-8"),
            headers={"Content-Type": "application/json", **headers},
            method=method
        )
        
        try:
            with urllib.request.urlopen(req, timeout=action.get("timeout", 10)) as resp:
                logger.info(f"[ACTION] webhook -> {url} : {resp.status}")
        except Exception as e:
            logger.error(f"[ERROR] webhook failed: {e}")
    
    async def _action_command(self, action: dict, payload: dict, trigger_name: str):
        """Execute a shell command."""
        cmd = action.get("command", "")
        
        # Replace {{payload.field}} in command
        for match in re.findall(r'\{\{(\w+(?:\.\w+)*)\}\}', cmd):
            replacement = self.get_nested(payload, match)
            cmd = cmd.replace("{{" + match + "}}", str(replacement or ""))
        
        logger.info(f"[ACTION] command: {cmd}")
        
        # Use os.system for simplicity (or subprocess in production)
        result = os.popen(cmd).read()
        logger.info(f"[ACTION] command output: {result[:200]}")
    
    def _action_log(self, action: dict, payload: dict, trigger_name: str):
        """Log a message."""
        message = action.get("message", "")
        
        # Replace templates
        for match in re.findall(r'\{\{(\w+(?:\.\w+)*)\}\}', message):
            replacement = self.get_nested(payload, match)
            message = message.replace("{{" + match + "}}", str(replacement or ""))
        
        logger.info(f"[ACTION] log: {message}")
    
    async def _action_forward(self, action: dict, payload: dict, trigger_name: str):
        """Forward the entire payload to another URL."""
        action["type"] = "webhook"
        await self._action_webhook(action, payload, trigger_name)
    
    async def process(self, payload: dict, source: str = "unknown"):
        """Process a webhook and trigger any matching actions."""
        logger.info(f"[INCOMING] from {source}")
        
        for trigger in self.triggers:
            if self.evaluate_trigger(trigger, payload):
                trigger_name = trigger.get("name", "unnamed")
                logger.info(f"[TRIGGER] '{trigger_name}' matched!")
                
                # Execute all actions for this trigger
                action_names = trigger.get("actions", [])
                for action_name in action_names:
                    action = self.actions.get(action_name)
                    if action:
                        await self.execute_action(action, payload, trigger_name)


class WebhookHandler(http.server.BaseHTTPRequestHandler):
    """HTTP handler for incoming webhooks."""
    
    engine: Optional[TriggerEngine] = None
    
    def log_message(self, format, *args):
        """Override to use our logger."""
        logger.info(f"[HTTP] {args[0]}")
    
    def check_auth(self) -> bool:
        """Check authentication if configured."""
        if not self.server.auth:
            return True
        
        header = self.server.auth.get("header", "X-API-Key")
        expected = self.server.auth.get("value", "")
        
        actual = self.headers.get(header, "")
        return actual == expected
    
    def do_GET(self):
        """Handle GET requests (health check)."""
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"OK\n")
    
    def do_POST(self):
        """Handle POST requests (webhooks)."""
        if not self.check_auth():
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"error": "Unauthorized"}')
            return
        
        # Read content length
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length)
        
        # Parse JSON
        try:
            payload = json.loads(body.decode("utf-8"))
        except json.JSONDecodeError:
            # Try form data
            try:
                parsed = parse_qs(body.decode("utf-8"))
                payload = {k: v[0] if len(v) == 1 else v for k, v in parsed.items()}
            except:
                payload = {"raw": body.decode("utf-8", errors="replace")}
        
        # Process with trigger engine
        source = self.headers.get("X-Source", self.headers.get("Host", "unknown"))
        
        if self.server.engine:
            import asyncio
            asyncio.run(self.server.engine.process(payload, source))
        
        # Respond
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status": "ok"}')


class WebhookServer(http.server.HTTPServer):
    """Custom HTTP server with trigger engine."""
    
    def __init__(self, config: dict, handler=WebhookHandler):
        self.auth = config.get("auth")
        self.engine = TriggerEngine(config) if config.get("triggers") else None
        
        # Get bind address
        host = config.get("host", "0.0.0.0")
        port = config.get("port", 8080)
        
        super().__init__((host, port), handler)


def main():
    import getopt
    
    config_path = "config.json"
    port = None
    
    try:
        opts, _ = getopt.getopt(sys.argv[1:], "c:p:", ["config=", "port="])
        for opt, arg in opts:
            if opt in ("-c", "--config"):
                config_path = arg
            elif opt in ("-p", "--port"):
                port = int(arg)
    except getopt.GetoptError:
        pass
    
    # Load config
    config = DEFAULT_CONFIG.copy()
    if os.path.exists(config_path):
        try:
            with open(config_path, "r") as f:
                loaded = json.load(f)
                config.update(loaded)
        except Exception as e:
            logger.error(f"Failed to load config: {e}")
            sys.exit(1)
    
    if port:
        config["port"] = port
    
    # Create server
    server = WebhookServer(config)
    
    host = config.get("host", "0.0.0.0")
    port = config.get("port", 8080)
    
    logger.info(f"[INFO] Webhook Trigger Server starting on {host}:{port}")
    logger.info(f"[INFO] Config: {config_path}")
    
    # SSL?
    if config.get("ssl") and config.get("certfile"):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(config.get("certfile"), config.get("keyfile"))
        server.socket = context.wrap_socket(server.socket, server_side=True)
        logger.info("[INFO] SSL enabled")
    
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("[INFO] Shutting down...")
        server.shutdown()


if __name__ == "__main__":
    main()
