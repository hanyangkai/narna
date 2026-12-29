# Agent OS public key

`GET /v1/shop/stats/summary` verifies Ed25519 signatures from the founder Agent OS
against `agent-os.pub.pem` (or `NANA_OS_PUBKEY_PATH`).

- The PEM in this folder ships in the API image so the path always exists.
- If your Agent OS uses a different keypair, mount/replace this file or set
  `NANA_OS_PUBKEY_PATH` to the matching public key.
- Never commit the private key.
