# Webhook Trigger Server

Receive webhooks and trigger actions based on content.

## Quickstart

```bash
# Clone or enter directory
git clone https://github.com/caramel-chirping-decree/webhook-trigger.git
cd webhook-trigger

# Copy config
cp config.example.json config.json

# Edit config.json with your triggers and actions

# Run
python3 webhook_server.py --config config.json
```

## Configuration

### Server Options

| Option | Description | Default |
|--------|-------------|---------|
| `host` | Bind address | `0.0.0.0` |
| `port` | HTTP port | `8080` |
| `ssl` | Enable SSL | `false` |
| `certfile` | SSL certificate | `""` |
| `keyfile` | SSL key | `""` |
| `auth` | API key auth | `null` |

### Triggers

Triggers define when to fire actions:

```json
{
  "name": "trigger-name",
  "match": "all",  // or "any" - match all or any conditions
  "conditions": [
    {
      "field": "payload.field.path",
      "operator": "==",
      "value": "expected"
    }
  ],
  "actions": ["action-name"]
}
```

### Condition Operators

| Operator | Description |
|----------|-------------|
| `==` | Equals |
| `!=` | Not equals |
| `>` | Greater than |
| `<` | Less than |
| `>=` | Greater or equal |
| `<=` | Less or equal |
| `contains` | String contains |
| `not_contains` | String does not contain |
| `startswith` | Starts with |
| `endswith` | Ends with |
| `regex` | Regex match |
| `exists` | Field exists |
| `not_exists` | Field does not exist |
| `in` | Value in list |

### Actions

Actions execute when a trigger matches:

#### Webhook

```json
{
  "type": "webhook",
  "url": "https://example.com/hook",
  "method": "POST",
  "headers": {"X-Custom": "value"},
  "body_template": "{\"message\": \"{{payload.text}}\"}"
}
```

#### Command

```json
{
  "type": "command",
  "command": "echo '{{payload.message}}' >> /tmp/log.txt"
}
```

#### Log

```json
{
  "type": "log",
  "message": "Alert: {{payload.level}} from {{payload.source}}"
}
```

### Templates

Use `{{payload.field.path}}` to insert payload values into:
- Action URLs
- Headers
- Body templates
- Log messages
- Commands

## Examples

### GitHub Webhooks

```json
{
  "triggers": [
    {
      "name": "github-push",
      "conditions": [
        {"field": "headers.X-GitHub-Event", "operator": "==", "value": "push"}
      ],
      "actions": ["slack-notify"]
    }
  ],
  "actions": {
    "slack-notify": {
      "type": "webhook",
      "url": "https://hooks.slack.com/services/XXX",
      "body_template": "{\"text\": \"Push to {{payload.repository.full_name}}\"}"
    }
  }
}
```

### Payment Alerts

```json
{
  "triggers": [
    {
      "name": "large-payment",
      "conditions": [
        {"field": "amount", "operator": ">", "value": 10000}
      ],
      "actions": ["alert", "log"]
    }
  ]
}
```

## Testing

```bash
# Test with curl
curl -X POST http://localhost:8080 \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your-secret-key" \
  -d '{"message": "hello", "level": "info"}'
```

## Requirements

- Python 3.x (no dependencies — pure stdlib!)

## License

MIT
