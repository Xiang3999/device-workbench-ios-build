# Device Workbench iOS build

This repository contains integration patches and a reproducible unsigned iOS CI build. Run **Build unsigned iOS device IPA** under Actions. The workflow checks out pinned public sources, applies the overlays, and produces the DeviceWorkbench-unsigned artifact. The default runner is standard macOS 26 Intel. The first run builds both native engines and generates the Flutter bridge from source.

The host, peer ID, and per-session authorization are supplied at runtime. Signing is performed separately with the installer's own Apple development identity.

## Corresponding source

- [RustDesk source at c8fcee54fa301850cbe22190e0c2dc38ba4f67bf](https://github.com/rustdesk/rustdesk/tree/c8fcee54fa301850cbe22190e0c2dc38ba4f67bf), with patches in rustdesk-overlay.
- [Moonlight iOS source at e4ba712ac79d5821d16c907625ce9e8f5fd89bcc](https://github.com/moonlight-stream/moonlight-ios/tree/e4ba712ac79d5821d16c907625ce9e8f5fd89bcc), with patches in unified-overlay.
- The workflow is the build recipe and checks out the upstream submodules recursively. Dependencies retain their upstream license terms.

Integration patches for RustDesk follow AGPL-3.0. Integration patches for Moonlight follow GPL-3.0, with the combination subject to the applicable AGPL-3.0 terms. The license texts are in LICENSES.
