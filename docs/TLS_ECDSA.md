# Gemini ECDSA interoperability

The reported `gemini://geminiprotocol.net/` failure was reproduced on
2026-09-19. TLS alert 40 is `handshake_failure`. Offering the guest's original
RSA-PSS-only signature list produced the same failure with OpenSSL. Retaining
TLS 1.3, X25519 and ChaCha20-Poly1305 while permitting ECDSA succeeded; the
server's certificate uses P-256. This was a missing signature algorithm in the
guest, not a page-rendering or clock problem.

The guest now advertises and verifies `ecdsa_secp256r1_sha256` in addition to
`rsa_pss_rsae_sha256`. P-256 arithmetic reuses the existing 16-bit-limb Montgomery
engine, with Jacobian point operations. Certificate parsing requires the
id-ecPublicKey algorithm, named P-256 curve and an uncompressed point. Verification
checks coordinate/scalar bounds, the curve equation, canonical DER signatures,
the transcript-bound signature and point-at-infinity results. Only public-key
verification is implemented; this is not a private-key signing implementation.
TOFU remains after proof of key ownership. Other curves and algorithms are not
advertised, and no certificate-verification bypass was added.

References: [TLS 1.3](https://www.rfc-editor.org/rfc/rfc8446.html),
[SEC 2 P-256 parameters](https://www.secg.org/sec2-v2.pdf), and
[Jacobian formulas](https://www.hyperelliptic.org/EFD/g1p/auto-shortw-jacobian-3.html).

Validation:

- Independent raw P-256 signature fixtures: valid, corrupted digest, high-S,
  invalid point, out-of-range coordinate/scalars, zero scalar and exceptional
  point-addition cases. Existing RSA-PSS vectors remain unchanged and pass.
- Certificate/transcript tests: truncation at every boundary, wrong curve or
  signature scheme, invalid point, corrupted signature, wrong transcript and
  non-canonical DER. Handshake state advances only after a valid signature.
- Local OpenSSL-backed RSA and P-256 capsules exercised through both Gem and
  Browse, including repeated visits and private certificate-pin persistence.
- The actual public site was fetched by guest Gem and rendered by guest Browse;
  the browser's private certificate pin was verified on disk. Public-network
  availability is not required by the regression suite.

All 16 raw P-256 checks, nine existing RSA checks, guest certificate/handshake
regressions and four local TLS application scenarios passed. The guest compiler
rebuilt `bootctl`, `browse`, `dial` and `gem` inside the previously verified
self-hosted system. The complete resulting 86,093,442-byte disk matches the
current host build byte for byte and boots successfully.
