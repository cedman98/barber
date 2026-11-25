# EU-only infrastructure: Hetzner, Caddy, EU SMS provider

All hosting, backups and Client data processing stay in the EU. We run on Hetzner (a German provider) with Docker Compose and Caddy in front; Caddy issues TLS certificates on demand for each Shop's own domain. SMS goes through an EU provider (such as seven.io), not Twilio, so Client phone numbers never leave the EU. This makes GDPR compliance simple and is a selling point to German Shops. Notification sending sits behind a single interface, so adding WhatsApp or email later is a change of provider, not a rewrite.
