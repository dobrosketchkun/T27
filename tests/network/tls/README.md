# Local TLS fixtures

`cert.pem` / `key.pem` exercise RSA-PSS. `ec-cert.pem` / `ec-key.pem` exercise
ECDSA P-256/SHA-256 against Python's independent OpenSSL TLS implementation.
These are intentionally public, self-signed test keys for `capsule.test`.
The EC fixture is valid from 2020 through 2120 and was generated with
cryptography's SECP256R1 and X.509 builders. No real service credentials belong
here. `do.py network` runs both certificate types through Gem and Browse.

`tests/reliability/certificate_ec_vector.json` contains this certificate and a
signature over the RFC 8446 server CertificateVerify context plus the SHA-256 of
`fixture handshake transcript`. `p256_vectors.json` contains independent
OpenSSL/cryptography signatures for three public keys (private scalars 1, 2 and
0x123456789abcdef123456789abcdef), testing raw ECDSA arithmetic separately.
