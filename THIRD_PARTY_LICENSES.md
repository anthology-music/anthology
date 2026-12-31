# Third-Party Licenses

Anthology is licensed under the MIT License (see [`LICENSE`](LICENSE)).
This file lists the third-party components used by Anthology and their licenses.

Sections 1, 2 and 3 are generated from the lockfiles by `tools/licenses/generate.py`, and CI fails
when they are out of date or list a copyleft or unknown license without a reviewed exception
(`tools/licenses/exceptions.toml`). The other sections are maintained by hand. Section 6 is a
pre-check of *planned* dependencies and is not a final list.

---

## 1. Server (Python)

Production dependencies of `server/uv.lock` (generated).

<!-- generated:server:start -->
| Package | Version | License (SPDX) | Source |
|---|---|---|---|
| `aiosqlite` | 0.22.1 | MIT |  |
| `alembic` | 1.20.1 | MIT | <https://alembic.sqlalchemy.org> |
| `annotated-doc` | 0.0.5 | MIT | <https://github.com/fastapi/annotated-doc> |
| `annotated-types` | 0.8.0 | MIT | <https://github.com/annotated-types/annotated-types> |
| `anthropic` | 2.25.0 | Apache-2.0 | <https://github.com/anthropics/anthropic-sdk-python> |
| `anyio` | 4.15.1 | MIT | <https://github.com/agronholm/anyio> |
| `argon2-cffi` | 25.1.0 | MIT |  |
| `argon2-cffi-bindings` | 26.1.0 | MIT |  |
| `asyncpg` | 0.32.0 | Apache-2.0 |  |
| `beautifulsoup4` | 4.15.0 | MIT | <https://www.crummy.com/software/BeautifulSoup/bs4/> |
| `certifi` | 2026.11.20 | MPL-2.0 | <https://github.com/certifi/python-certifi> |
| `cffi` | 2.1.1 | MIT-0 | <https://github.com/python-cffi/cffi> |
| `click` | 8.5.0 | BSD-3-Clause | <https://github.com/pallets/click/> |
| `cryptography` | 51.0.1 | Apache-2.0 OR BSD-3-Clause | <https://github.com/pyca/cryptography> |
| `defusedxml` | 0.7.1 | PSF-2.0 | <https://github.com/tiran/defusedxml> |
| `docstring_parser` | 0.18.0 | MIT | <https://github.com/rr-/docstring_parser> |
| `et_xmlfile` | 2.0.0 | MIT | <https://foss.heptapod.net/openpyxl/et_xmlfile> |
| `fastapi` | 0.168.4 | MIT | <https://github.com/fastapi/fastapi> |
| `greenlet` | 3.5.6 | MIT AND PSF-2.0 | <https://greenlet.readthedocs.io> |
| `h11` | 0.16.0 | MIT | <https://github.com/python-hyper/h11> |
| `httpcore` | 1.0.9 | BSD-3-Clause | <https://www.encode.io/httpcore/> |
| `httpcore2` | 2.18.2 | BSD-3-Clause | <https://github.com/pydantic/httpx2> |
| `httptools` | 0.9.0 | MIT | <https://github.com/MagicStack/httptools> |
| `httpx` | 0.29.0 | BSD-3-Clause | <https://github.com/encode/httpx> |
| `httpx2` | 2.18.2 | BSD-3-Clause | <https://github.com/pydantic/httpx2> |
| `idna` | 3.20 | BSD-3-Clause | <https://github.com/kjd/idna> |
| `jiter` | 0.21.0 | MIT | <https://pydantic.dev/docs/jiter/> |
| `Mako` | 1.4.3 | MIT | <https://www.makotemplates.org/> |
| `MarkupSafe` | 3.0.4 | BSD-3-Clause | <https://github.com/pallets/markupsafe/> |
| `numpy` | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | <https://numpy.org> |
| `openpyxl` | 3.1.5 | MIT | <https://foss.heptapod.net/openpyxl/openpyxl> |
| `opentelemetry-api` | 1.46.2 | Apache-2.0 | <https://github.com/open-telemetry/opentelemetry-python/tree/main/opentelemetry-api> |
| `pillow` | 13.0.0 | MIT-CMU | <https://python-pillow.org> |
| `Protego` | 0.7.0 | BSD-3-Clause | <https://github.com/scrapy/protego> |
| `pycparser` | 3.11 | BSD-3-Clause | <https://github.com/eliben/pycparser> |
| `pydantic` | 2.14.1 | MIT | <https://github.com/pydantic/pydantic> |
| `pydantic-settings` | 2.16.4 | MIT | <https://github.com/pydantic/pydantic-settings> |
| `pydantic_core` | 2.50.1 | MIT | <https://github.com/pydantic> |
| `PyJWT` | 2.15.1 | MIT | <https://github.com/jpadilla/pyjwt> |
| `python-dotenv` | 1.2.4 | BSD-3-Clause | <https://github.com/theskumar/python-dotenv> |
| `PyYAML` | 6.0.5 | MIT | <https://github.com/yaml/pyyaml> |
| `sniffio` | 1.3.1 | MIT OR Apache-2.0 | <https://github.com/python-trio/sniffio> |
| `soupsieve` | 4.1.6 | MIT | <https://github.com/facelessuser/soupsieve> |
| `SQLAlchemy` | 2.1.10 | MIT | <https://www.sqlalchemy.org> |
| `starlette` | 1.7.0 | BSD-3-Clause | <https://github.com/Kludex/starlette> |
| `tinytag` | 2.3.4 | MIT | <https://github.com/tinytag/tinytag> |
| `truststore` | 0.10.5 | MIT | <https://github.com/sethmlarson/truststore> |
| `typing-inspection` | 0.4.4 | MIT | <https://github.com/pydantic/typing-inspection> |
| `typing_extensions` | 4.16.0 | PSF-2.0 | <https://github.com/python/typing_extensions> |
| `tzdata` | 2026.6 | Apache-2.0 | <https://github.com/python/tzdata> |
| `uvicorn` | 0.58.0 | BSD-3-Clause | <https://uvicorn.dev/> |
| `uvloop` | 0.23.0 | Apache-2.0 OR MIT |  |
| `watchfiles` | 1.3.0 | MIT | <https://github.com/samuelcolvin/watchfiles> |
| `websockets` | 17.2 | BSD-3-Clause | <https://github.com/python-websockets/websockets> |
<!-- generated:server:end -->

## 2. Client (JavaScript / TypeScript)

Production dependencies of the client in `pnpm-lock.yaml` (generated).

<!-- generated:client:start -->
| Package | Version | License (SPDX) | Source |
|---|---|---|---|
| `@babel/helper-string-parser` | 7.29.20 | MIT | <https://babel.dev/docs/en/next/babel-helper-string-parser> |
| `@babel/helper-string-parser` | 8.0.6 | MIT | <https://babel.dev/docs/en/next/babel-helper-string-parser> |
| `@babel/helper-validator-identifier` | 7.29.20 | MIT | <https://github.com/babel/babel#readme> |
| `@babel/helper-validator-identifier` | 8.0.6 | MIT | <https://github.com/babel/babel#readme> |
| `@babel/parser` | 7.29.20 | MIT | <https://babel.dev/docs/en/next/babel-parser> |
| `@babel/parser` | 8.0.7 | MIT | <https://babel.dev/docs/en/next/babel-parser> |
| `@babel/types` | 7.29.20 | MIT | <https://babel.dev/docs/en/next/babel-types> |
| `@babel/types` | 8.0.6 | MIT | <https://babel.dev/docs/en/next/babel-types> |
| `@capacitor/core` | 9.2.1 | MIT | <https://capacitorjs.com> |
| `@fontsource/ubuntu` | 5.3.1 | UFL-1.0 | <https://fontsource.org/fonts/ubuntu> |
| `@fontsource/ubuntu-mono` | 5.3.1 | UFL-1.0 | <https://fontsource.org/fonts/ubuntu-mono> |
| `@intlify/core-base` | 11.6.0 | MIT | <https://github.com/intlify/vue-i18n/tree/master/packages/core-base#readme> |
| `@intlify/devtools-types` | 11.6.0 | MIT | <https://github.com/intlify/vue-i18n/tree/master/packages/devtools-types#readme> |
| `@intlify/message-compiler` | 11.6.0 | MIT | <https://github.com/intlify/vue-i18n/tree/master/packages/message-compiler#readme> |
| `@intlify/shared` | 11.6.0 | MIT | <https://github.com/intlify/vue-i18n/tree/master/packages/shared#readme> |
| `@jridgewell/gen-mapping` | 0.3.13 | MIT | <https://github.com/jridgewell/sourcemaps/tree/main/packages/gen-mapping> |
| `@jridgewell/remapping` | 2.3.5 | MIT | <https://github.com/jridgewell/sourcemaps/tree/main/packages/remapping> |
| `@jridgewell/resolve-uri` | 3.1.2 | MIT | <https://github.com/jridgewell/resolve-uri#readme> |
| `@jridgewell/sourcemap-codec` | 1.6.0 | MIT | <https://github.com/jridgewell/sourcemaps/tree/main/packages/sourcemap-codec> |
| `@jridgewell/trace-mapping` | 0.3.31 | MIT | <https://github.com/jridgewell/sourcemaps/tree/main/packages/trace-mapping> |
| `@quasar/extras` | 2.1.0 | MIT | <https://quasar.dev> |
| `@rolldown/pluginutils` | 1.1.2 | MIT | <https://github.com/rolldown/plugins/tree/main/packages/pluginutils#readme> |
| `@tauri-apps/api` | 2.13.0 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/tauri#readme> |
| `@types/estree` | 1.0.9 | MIT | <https://github.com/DefinitelyTyped/DefinitelyTyped/tree/master/types/estree> |
| `@vue-macros/common` | 3.1.4 | MIT | <https://vue-macros.dev> |
| `@vue/compiler-core` | 3.5.48 | MIT | <https://github.com/vuejs/core/tree/main/packages/compiler-core#readme> |
| `@vue/compiler-dom` | 3.5.48 | MIT | <https://github.com/vuejs/core/tree/main/packages/compiler-dom#readme> |
| `@vue/compiler-sfc` | 3.5.48 | MIT | <https://github.com/vuejs/core/tree/main/packages/compiler-sfc#readme> |
| `@vue/compiler-ssr` | 3.5.48 | MIT | <https://github.com/vuejs/core/tree/main/packages/compiler-ssr#readme> |
| `@vue/devtools-api` | 6.6.4 | MIT | <https://github.com/vuejs/devtools#readme> |
| `@vue/devtools-api` | 8.2.1 | MIT | <https://github.com/vuejs/devtools#readme> |
| `@vue/devtools-kit` | 8.2.1 | MIT | <https://github.com/vuejs/devtools#readme> |
| `@vue/devtools-shared` | 8.2.1 | MIT | <https://github.com/vuejs/devtools#readme> |
| `@vue/reactivity` | 3.5.48 | MIT | <https://github.com/vuejs/core/tree/main/packages/reactivity#readme> |
| `@vue/runtime-core` | 3.5.48 | MIT | <https://github.com/vuejs/core/tree/main/packages/runtime-core#readme> |
| `@vue/runtime-dom` | 3.5.48 | MIT | <https://github.com/vuejs/core/tree/main/packages/runtime-dom#readme> |
| `@vue/server-renderer` | 3.5.48 | MIT | <https://github.com/vuejs/core/tree/main/packages/server-renderer#readme> |
| `@vue/shared` | 3.5.48 | MIT | <https://github.com/vuejs/core/tree/main/packages/shared#readme> |
| `acorn` | 8.19.0 | MIT | <https://github.com/acornjs/acorn> |
| `ast-kit` | 2.2.0 | MIT | <https://github.com/sxzz/ast-kit#readme> |
| `ast-kit` | 3.0.0 | MIT | <https://github.com/sxzz/ast-kit#readme> |
| `ast-walker-scope` | 0.10.0 | MIT | <https://github.com/sxzz/ast-walker-scope#readme> |
| `birpc` | 2.9.0 | MIT | <https://github.com/antfu-collective/birpc#readme> |
| `chokidar` | 6.0.1 | MIT | <https://github.com/paulmillr/chokidar> |
| `confbox` | 0.1.8 | MIT | <https://github.com/unjs/confbox#readme> |
| `confbox` | 0.3.2 | MIT | <https://github.com/unjs/confbox#readme> |
| `csstype` | 3.2.4 | MIT | <https://github.com/frenic/csstype#readme> |
| `dexie` | 4.4.7 | Apache-2.0 | <https://dexie.org> |
| `entities` | 7.0.1 | BSD-2-Clause | <https://github.com/fb55/entities#readme> |
| `estree-walker` | 2.0.2 | MIT | <https://github.com/Rich-Harris/estree-walker#readme> |
| `estree-walker` | 3.0.3 | MIT | <https://github.com/Rich-Harris/estree-walker#readme> |
| `exsolve` | 1.1.3 | MIT | <https://github.com/unjs/exsolve#readme> |
| `fdir` | 6.5.0 | MIT | <https://github.com/thecodrr/fdir#readme> |
| `hookable` | 5.5.3 | MIT | <https://github.com/unjs/hookable#readme> |
| `local-pkg` | 1.2.1 | MIT | <https://github.com/antfu-collective/local-pkg#readme> |
| `local-pkg` | 2.0.0 | MIT | <https://github.com/antfu-collective/local-pkg#readme> |
| `magic-string` | 0.30.21 | MIT | <https://github.com/made-in-common/magic-string#readme> |
| `magic-string` | 1.5.1 | MIT | <https://github.com/made-in-common/magic-string#readme> |
| `magic-string-ast` | 1.0.3 | MIT | <https://github.com/sxzz/magic-string-ast#readme> |
| `mlly` | 1.8.2 | MIT | <https://github.com/unjs/mlly#readme> |
| `nanoid` | 3.3.20 | MIT | <https://github.com/ai/nanoid#readme> |
| `nostics` | 1.4.0 | MIT | <https://github.com/vercel-labs/nostics#readme> |
| `openapi-fetch` | 0.17.0 | MIT | <https://openapi-ts.dev> |
| `openapi-typescript-helpers` | 0.1.0 | MIT | <https://openapi-ts.dev> |
| `pathe` | 2.0.3 | MIT | <https://github.com/unjs/pathe#readme> |
| `perfect-debounce` | 2.1.0 | MIT | <https://github.com/unjs/perfect-debounce#readme> |
| `picocolors` | 1.1.1 | ISC | <https://github.com/alexeyraspopov/picocolors#readme> |
| `picomatch` | 4.0.7 | MIT | <https://github.com/micromatch/picomatch> |
| `pinia` | 4.1.1 | MIT | <https://pinia.vuejs.org> |
| `pkg-types` | 1.3.1 | MIT | <https://github.com/unjs/pkg-types#readme> |
| `pkg-types` | 2.3.3 | MIT | <https://github.com/unjs/pkg-types#readme> |
| `postcss` | 8.5.35 | MIT | <https://postcss.org/> |
| `quansync` | 0.2.11 | MIT | <https://github.com/quansync-dev/quansync#readme> |
| `quansync` | 1.0.0 | MIT | <https://github.com/quansync-dev/quansync#readme> |
| `quasar` | 2.37.0 | MIT | <https://quasar.dev> |
| `readdirp` | 5.1.1 | MIT | <https://github.com/paulmillr/readdirp> |
| `scule` | 1.3.0 | MIT | <https://github.com/unjs/scule#readme> |
| `source-map-js` | 1.3.0 | BSD-3-Clause | <https://github.com/7rulnik/source-map-js> |
| `tinyglobby` | 0.2.17 | MIT | <https://superchupu.dev/tinyglobby> |
| `tslib` | 2.8.1 | 0BSD | <https://www.typescriptlang.org/> |
| `ufo` | 1.6.4 | MIT | <https://github.com/unjs/ufo#readme> |
| `unplugin` | 3.8.0 | MIT | <https://unplugin.unjs.io> |
| `unplugin-utils` | 0.3.2 | MIT | <https://github.com/sxzz/unplugin-utils#readme> |
| `vue` | 3.5.48 | MIT | <https://vuejs.org/> |
| `vue-i18n` | 11.6.0 | MIT | <https://github.com/intlify/vue-i18n/tree/master/packages/vue-i18n#readme> |
| `vue-router` | 5.7.6 | MIT | <https://router.vuejs.org> |
| `webpack-virtual-modules` | 0.6.2 | MIT | <https://github.com/sysgears/webpack-virtual-modules#readme> |
<!-- generated:client:end -->

## 3. Desktop client (Rust / Tauri)

Crates linked into the desktop app on Linux, Windows or macOS, from `cargo metadata` of
`client/src-tauri/Cargo.lock` (generated). The app also contains the client of section 2. The web
engine, GStreamer and the other libraries of the operating system are not shipped with it.

Some crates are licensed under the MPL-2.0 (weak copyleft per file). They are used unchanged; their
source is available at the address in the table (ADR 0025).

Every package of the app installs `LICENSE`, this file and `THIRD_PARTY_NOTICES.txt`, the license
texts of the components of sections 2 and 3 (collected when the package is built).

The `.deb` and `.rpm` packages also contain `libgsttauriasset.so`, which Tauri's bundler adds to
every such package and which the app does not use (its asset protocol is off):
[tauri-gstreamer-plugin](https://github.com/tauri-apps/tauri-gstreamer-plugin) (MIT OR
Apache-2.0, © Tauri Programme within The Commons Conservancy), built with the GStreamer and GLib
bindings for Rust (MIT OR Apache-2.0). It is not listed in the table.

<!-- generated:desktop:start -->
| Package | Version | License (SPDX) | Source |
|---|---|---|---|
| `adler2` | 2.0.1 | 0BSD OR MIT OR Apache-2.0 | <https://github.com/oyvindln/adler2> |
| `aes` | 0.9.4 | MIT OR Apache-2.0 | <https://github.com/RustCrypto/block-ciphers> |
| `aho-corasick` | 1.1.5 | Unlicense OR MIT | <https://github.com/BurntSushi/aho-corasick> |
| `alloc-no-stdlib` | 3.0.0 | BSD-3-Clause | <https://github.com/dropbox/rust-alloc-no-stdlib> |
| `alloc-stdlib` | 0.3.0 | BSD-3-Clause | <https://github.com/dropbox/rust-alloc-no-stdlib> |
| `anyhow` | 1.0.105 | MIT OR Apache-2.0 | <https://github.com/dtolnay/anyhow> |
| `apple-native-keyring-store` | 1.0.3 | MIT OR Apache-2.0 | <https://github.com/open-source-cooperative/apple-native-keyring-store.git> |
| `async-broadcast` | 0.7.2 | MIT OR Apache-2.0 | <https://github.com/smol-rs/async-broadcast> |
| `async-channel` | 2.5.0 | Apache-2.0 OR MIT | <https://github.com/smol-rs/async-channel> |
| `async-executor` | 1.14.1 | Apache-2.0 OR MIT | <https://github.com/smol-rs/async-executor> |
| `async-io` | 2.7.0 | Apache-2.0 OR MIT | <https://github.com/smol-rs/async-io> |
| `async-lock` | 3.5.0 | Apache-2.0 OR MIT | <https://github.com/smol-rs/async-lock> |
| `async-process` | 2.6.0 | Apache-2.0 OR MIT | <https://github.com/smol-rs/async-process> |
| `async-recursion` | 1.2.0 | MIT OR Apache-2.0 | <https://github.com/dcchut/async-recursion> |
| `async-signal` | 0.2.15 | Apache-2.0 OR MIT | <https://github.com/smol-rs/async-signal> |
| `async-task` | 4.8.0 | Apache-2.0 OR MIT | <https://github.com/smol-rs/async-task> |
| `async-trait` | 0.1.92 | MIT OR Apache-2.0 | <https://github.com/dtolnay/async-trait> |
| `atk` | 0.19.0 | MIT | <https://github.com/gtk-rs/gtk3-rs> |
| `atk-sys` | 0.19.0 | MIT | <https://github.com/gtk-rs/gtk3-rs> |
| `atomic-waker` | 1.1.2 | Apache-2.0 OR MIT | <https://github.com/smol-rs/atomic-waker> |
| `aws-lc-rs` | 1.20.0 | ISC AND (Apache-2.0 OR ISC) | <https://github.com/aws/aws-lc-rs> |
| `aws-lc-sys` | 0.48.0 | ISC AND (Apache-2.0 OR ISC) AND Apache-2.0 AND MIT AND BSD-3-Clause AND (Apache-2.0 OR ISC OR MIT) AND (Apache-2.0 OR ISC OR MIT-0) | <https://github.com/aws/aws-lc-rs> |
| `base64` | 0.21.7 | MIT OR Apache-2.0 | <https://github.com/marshallpierce/rust-base64> |
| `base64` | 0.23.1 | MIT OR Apache-2.0 | <https://github.com/marshallpierce/rust-base64> |
| `bit-set` | 0.11.1 | Apache-2.0 OR MIT | <https://github.com/contain-rs/bit-vec> |
| `bit-vec` | 0.10.2 | Apache-2.0 OR MIT | <https://github.com/contain-rs/bit-vec> |
| `bitflags` | 2.13.2 | MIT OR Apache-2.0 | <https://github.com/bitflags/bitflags> |
| `block-buffer` | 0.12.3 | MIT OR Apache-2.0 | <https://github.com/RustCrypto/utils> |
| `block-padding` | 0.4.2 | MIT OR Apache-2.0 | <https://github.com/RustCrypto/utils> |
| `block2` | 0.6.2 | MIT | <https://github.com/madsmtm/objc2> |
| `blocking` | 1.7.0 | Apache-2.0 OR MIT | <https://github.com/smol-rs/blocking> |
| `brotli` | 9.1.6 | BSD-3-Clause AND MIT | <https://github.com/dropbox/rust-brotli> |
| `brotli-decompressor` | 6.4.2 | BSD-3-Clause OR MIT | <https://github.com/dropbox/rust-brotli-decompressor> |
| `byteorder` | 1.5.1 | Unlicense OR MIT | <https://github.com/BurntSushi/byteorder> |
| `bytes` | 1.12.2 | MIT | <https://github.com/tokio-rs/bytes> |
| `cairo-rs` | 0.22.11 | MIT | <https://github.com/gtk-rs/gtk-rs-core> |
| `cairo-sys-rs` | 0.22.9 | MIT | <https://github.com/gtk-rs/gtk-rs-core> |
| `camino` | 1.2.6 | MIT OR Apache-2.0 | <https://github.com/camino-rs/camino> |
| `cargo-platform` | 0.3.5 | MIT OR Apache-2.0 | <https://github.com/rust-lang/cargo> |
| `cargo_metadata` | 0.23.1 | MIT | <https://github.com/oli-obk/cargo_metadata> |
| `cbc` | 0.2.1 | MIT OR Apache-2.0 | <https://github.com/RustCrypto/block-modes> |
| `cfb` | 0.14.0 | MIT | <https://github.com/mdsteele/rust-cfb> |
| `cfg-if` | 1.0.5 | MIT OR Apache-2.0 | <https://github.com/rust-lang/cfg-if> |
| `chacha20` | 0.10.2 | MIT OR Apache-2.0 | <https://github.com/RustCrypto/stream-ciphers> |
| `cipher` | 0.5.3 | MIT OR Apache-2.0 | <https://github.com/RustCrypto/traits> |
| `cmov` | 0.5.4 | Apache-2.0 OR MIT | <https://github.com/RustCrypto/utils> |
| `concurrent-queue` | 2.5.0 | Apache-2.0 OR MIT | <https://github.com/smol-rs/concurrent-queue> |
| `const-oid` | 0.10.3 | Apache-2.0 OR MIT | <https://github.com/RustCrypto/formats> |
| `cookie` | 0.18.4 | MIT OR Apache-2.0 | <https://github.com/SergioBenitez/cookie-rs> |
| `core-foundation` | 0.10.1 | MIT OR Apache-2.0 | <https://github.com/servo/core-foundation-rs> |
| `core-foundation-sys` | 0.8.7 | MIT OR Apache-2.0 | <https://github.com/servo/core-foundation-rs> |
| `core-graphics` | 0.25.0 | MIT OR Apache-2.0 | <https://github.com/servo/core-foundation-rs> |
| `core-graphics-types` | 0.2.0 | MIT OR Apache-2.0 | <https://github.com/servo/core-foundation-rs> |
| `cpubits` | 0.1.1 | MIT OR Apache-2.0 | <https://github.com/RustCrypto/utils> |
| `cpufeatures` | 0.3.2 | MIT OR Apache-2.0 | <https://github.com/RustCrypto/utils> |
| `crc32fast` | 1.5.6 | MIT OR Apache-2.0 | <https://github.com/srijs/rust-crc32fast> |
| `crossbeam-channel` | 0.5.17 | MIT OR Apache-2.0 | <https://github.com/crossbeam-rs/crossbeam> |
| `crossbeam-utils` | 0.8.23 | MIT OR Apache-2.0 | <https://github.com/crossbeam-rs/crossbeam> |
| `crypto-common` | 0.2.2 | MIT OR Apache-2.0 | <https://github.com/RustCrypto/traits> |
| `cssparser` | 0.38.0 | MPL-2.0 | <https://github.com/servo/rust-cssparser> |
| `cssparser-macros` | 0.7.1 | MPL-2.0 | <https://github.com/servo/rust-cssparser> |
| `ctor` | 1.0.15 | Apache-2.0 OR MIT | <https://github.com/mmastrac/linktime> |
| `ctutils` | 0.4.9 | Apache-2.0 OR MIT | <https://github.com/RustCrypto/utils> |
| `darling` | 0.24.1 | MIT | <https://github.com/TedDriggs/darling> |
| `darling_core` | 0.24.1 | MIT | <https://github.com/TedDriggs/darling> |
| `darling_macro` | 0.24.1 | MIT | <https://github.com/TedDriggs/darling> |
| `dbus` | 0.9.12 | Apache-2.0 OR MIT | <https://github.com/diwic/dbus-rs> |
| `deranged` | 0.5.9 | MIT OR Apache-2.0 | <https://github.com/jhpratt/deranged> |
| `derive_more` | 2.1.1 | MIT | <https://github.com/JelteF/derive_more> |
| `derive_more-impl` | 2.1.1 | MIT | <https://github.com/JelteF/derive_more> |
| `digest` | 0.11.3 | MIT OR Apache-2.0 | <https://github.com/RustCrypto/traits> |
| `dirs` | 7.0.0 | MIT OR Apache-2.0 | <https://codeberg.org/dirs/dirs-rs> |
| `dirs-sys` | 0.5.0 | MIT OR Apache-2.0 | <https://github.com/dirs-dev/dirs-sys-rs> |
| `dispatch2` | 0.3.1 | Zlib OR Apache-2.0 OR MIT | <https://github.com/madsmtm/objc2> |
| `displaydoc` | 0.2.7 | MIT OR Apache-2.0 | <https://github.com/yaahc/displaydoc> |
| `dlopen2` | 0.8.2 | MIT | <https://github.com/OpenByteDev/dlopen2> |
| `dlopen2_derive` | 0.4.3 | MIT | <https://github.com/OpenByteDev/dlopen2> |
| `dom_query` | 0.30.1 | MIT | <https://github.com/niklak/dom_query> |
| `dpi` | 0.1.2 | Apache-2.0 AND MIT | <https://github.com/rust-windowing/winit> |
| `dtoa` | 1.0.11 | MIT OR Apache-2.0 | <https://github.com/dtolnay/dtoa> |
| `dtoa-short` | 0.3.5 | MPL-2.0 | <https://github.com/upsuper/dtoa-short> |
| `dunce` | 1.0.5 | CC0-1.0 OR MIT-0 OR Apache-2.0 | <https://gitlab.com/kornelski/dunce> |
| `dyn-clone` | 1.0.20 | MIT OR Apache-2.0 | <https://github.com/dtolnay/dyn-clone> |
| `embed_plist` | 1.2.2 | MIT OR Apache-2.0 | <https://github.com/nvzqz/embed-plist-rs> |
| `endi` | 1.1.1 | MIT | <https://github.com/zeenix/endi> |
| `enumflags2` | 0.7.12 | MIT OR Apache-2.0 | <https://github.com/meithecatte/enumflags2> |
| `enumflags2_derive` | 0.7.12 | MIT OR Apache-2.0 | <https://github.com/meithecatte/enumflags2> |
| `equivalent` | 1.0.3 | Apache-2.0 OR MIT | <https://github.com/indexmap-rs/equivalent> |
| `erased-serde` | 0.4.12 | MIT OR Apache-2.0 | <https://github.com/dtolnay/erased-serde> |
| `errno` | 0.3.15 | MIT OR Apache-2.0 | <https://github.com/lambda-fairy/rust-errno> |
| `event-listener` | 5.4.2 | Apache-2.0 OR MIT | <https://github.com/smol-rs/event-listener> |
| `event-listener-strategy` | 0.5.4 | Apache-2.0 OR MIT | <https://github.com/smol-rs/event-listener-strategy> |
| `fastrand` | 2.5.0 | Apache-2.0 OR MIT | <https://github.com/smol-rs/fastrand> |
| `fdeflate` | 0.3.7 | MIT OR Apache-2.0 | <https://github.com/image-rs/fdeflate> |
| `field-offset` | 0.3.7 | MIT OR Apache-2.0 | <https://github.com/Diggsey/rust-field-offset> |
| `filetime` | 0.2.30 | MIT OR Apache-2.0 | <https://github.com/alexcrichton/filetime> |
| `flate2` | 1.1.11 | MIT OR Apache-2.0 | <https://github.com/rust-lang/flate2-rs> |
| `fnv` | 1.0.7 | Apache-2.0 OR MIT | <https://github.com/servo/rust-fnv> |
| `foldhash` | 0.2.0 | Zlib | <https://github.com/orlp/foldhash> |
| `foreign-types` | 0.5.0 | MIT OR Apache-2.0 | <https://github.com/sfackler/foreign-types> |
| `foreign-types-macros` | 0.2.4 | MIT OR Apache-2.0 | <https://github.com/sfackler/foreign-types> |
| `foreign-types-shared` | 0.3.1 | MIT OR Apache-2.0 | <https://github.com/sfackler/foreign-types> |
| `form_urlencoded` | 1.2.3 | MIT OR Apache-2.0 | <https://github.com/servo/rust-url> |
| `fs4` | 1.1.1 | MIT OR Apache-2.0 | <https://github.com/al8n/fs4> |
| `futures-channel` | 0.3.34 | MIT OR Apache-2.0 | <https://github.com/rust-lang/futures-rs> |
| `futures-core` | 0.3.34 | MIT OR Apache-2.0 | <https://github.com/rust-lang/futures-rs> |
| `futures-executor` | 0.3.34 | MIT OR Apache-2.0 | <https://github.com/rust-lang/futures-rs> |
| `futures-io` | 0.3.34 | MIT OR Apache-2.0 | <https://github.com/rust-lang/futures-rs> |
| `futures-lite` | 2.7.0 | Apache-2.0 OR MIT | <https://github.com/smol-rs/futures-lite> |
| `futures-macro` | 0.3.34 | MIT OR Apache-2.0 | <https://github.com/rust-lang/futures-rs> |
| `futures-sink` | 0.3.34 | MIT OR Apache-2.0 | <https://github.com/rust-lang/futures-rs> |
| `futures-task` | 0.3.34 | MIT OR Apache-2.0 | <https://github.com/rust-lang/futures-rs> |
| `futures-util` | 0.3.34 | MIT OR Apache-2.0 | <https://github.com/rust-lang/futures-rs> |
| `gdk` | 0.19.0 | MIT | <https://github.com/gtk-rs/gtk3-rs> |
| `gdk-pixbuf` | 0.22.11 | MIT | <https://github.com/gtk-rs/gtk-rs-core> |
| `gdk-pixbuf-sys` | 0.22.9 | MIT | <https://github.com/gtk-rs/gtk-rs-core> |
| `gdk-sys` | 0.19.0 | MIT | <https://github.com/gtk-rs/gtk3-rs> |
| `gdkwayland-sys` | 0.19.0 | MIT | <https://github.com/gtk-rs/gtk3-rs> |
| `gdkx11` | 0.19.0 | MIT | <https://github.com/gtk-rs/gtk3-rs> |
| `gdkx11-sys` | 0.19.0 | MIT | <https://github.com/gtk-rs/gtk3-rs> |
| `gethostname` | 1.1.0 | Apache-2.0 | <https://codeberg.org/swsnr/gethostname.rs.git> |
| `getrandom` | 0.2.17 | MIT OR Apache-2.0 | <https://github.com/rust-random/getrandom> |
| `getrandom` | 0.3.4 | MIT OR Apache-2.0 | <https://github.com/rust-random/getrandom> |
| `getrandom` | 0.4.4 | MIT OR Apache-2.0 | <https://github.com/rust-random/getrandom> |
| `gio` | 0.22.11 | MIT | <https://github.com/gtk-rs/gtk-rs-core> |
| `gio-sys` | 0.22.11 | MIT | <https://github.com/gtk-rs/gtk-rs-core> |
| `glib` | 0.22.11 | MIT | <https://github.com/gtk-rs/gtk-rs-core> |
| `glib-macros` | 0.22.11 | MIT | <https://github.com/gtk-rs/gtk-rs-core> |
| `glib-sys` | 0.22.11 | MIT | <https://github.com/gtk-rs/gtk-rs-core> |
| `glob` | 0.3.4 | MIT OR Apache-2.0 | <https://github.com/rust-lang/glob> |
| `gobject-sys` | 0.22.9 | MIT | <https://github.com/gtk-rs/gtk-rs-core> |
| `gtk` | 0.19.0 | MIT | <https://github.com/gtk-rs/gtk3-rs> |
| `gtk-sys` | 0.19.0 | MIT | <https://github.com/gtk-rs/gtk3-rs> |
| `gtk3-macros` | 0.19.0 | MIT | <https://github.com/gtk-rs/gtk3-rs> |
| `h2` | 0.4.21 | MIT | <https://github.com/hyperium/h2> |
| `hashbrown` | 0.12.3 | MIT OR Apache-2.0 | <https://github.com/rust-lang/hashbrown> |
| `hashbrown` | 0.17.2 | MIT OR Apache-2.0 | <https://github.com/rust-lang/hashbrown> |
| `heck` | 0.5.0 | MIT OR Apache-2.0 | <https://github.com/withoutboats/heck> |
| `hex` | 0.4.3 | MIT OR Apache-2.0 | <https://github.com/KokaKiwi/rust-hex> |
| `hkdf` | 0.13.0 | MIT OR Apache-2.0 | <https://github.com/RustCrypto/KDFs/> |
| `hmac` | 0.13.0 | MIT OR Apache-2.0 | <https://github.com/RustCrypto/MACs> |
| `html5ever` | 0.40.1 | MIT OR Apache-2.0 | <https://github.com/servo/html5ever> |
| `http` | 1.6.0 | MIT OR Apache-2.0 | <https://github.com/hyperium/http> |
| `http-body` | 1.1.0 | MIT | <https://github.com/hyperium/http-body> |
| `http-body-util` | 0.1.5 | MIT | <https://github.com/hyperium/http-body> |
| `httparse` | 1.10.1 | MIT OR Apache-2.0 | <https://github.com/seanmonstar/httparse> |
| `httpdate` | 1.0.3 | MIT OR Apache-2.0 | <https://github.com/pyfisch/httpdate> |
| `hybrid-array` | 0.4.16 | MIT OR Apache-2.0 | <https://github.com/RustCrypto/hybrid-array> |
| `hyper` | 1.13.1 | MIT | <https://github.com/hyperium/hyper> |
| `hyper-rustls` | 0.27.11 | Apache-2.0 OR ISC OR MIT | <https://github.com/rustls/hyper-rustls> |
| `hyper-util` | 0.1.22 | MIT | <https://github.com/hyperium/hyper-util> |
| `ico` | 0.6.0 | MIT | <https://github.com/mdsteele/rust-ico> |
| `icu_collections` | 2.4.0 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `icu_locale_core` | 2.4.0 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `icu_normalizer` | 2.4.0 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `icu_normalizer_data` | 2.4.0 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `icu_properties` | 2.4.0 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `icu_properties_data` | 2.4.0 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `icu_provider` | 2.4.0 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `ident_case` | 1.0.1 | MIT OR Apache-2.0 | <https://github.com/TedDriggs/ident_case> |
| `idna` | 1.1.0 | MIT OR Apache-2.0 | <https://github.com/servo/rust-url/> |
| `idna_adapter` | 1.2.2 | Apache-2.0 OR MIT | <https://github.com/hsivonen/idna_adapter> |
| `indexmap` | 1.9.3 | Apache-2.0 OR MIT | <https://github.com/bluss/indexmap> |
| `indexmap` | 2.15.0 | Apache-2.0 OR MIT | <https://github.com/indexmap-rs/indexmap> |
| `infer` | 0.22.0 | MIT | <https://github.com/bojand/infer> |
| `inout` | 0.2.6 | MIT OR Apache-2.0 | <https://github.com/RustCrypto/utils> |
| `ipnet` | 2.12.3 | MIT OR Apache-2.0 | <https://github.com/krisprice/ipnet> |
| `is-docker` | 0.2.0 | MIT | <https://github.com/TheLarkInn/is-docker> |
| `is-wsl` | 0.4.0 | MIT | <https://github.com/TheLarkInn/is-wsl> |
| `itoa` | 1.0.19 | MIT OR Apache-2.0 | <https://github.com/dtolnay/itoa> |
| `javascriptcore-rs` | 2.1.0 | MIT | <https://github.com/tauri-apps/javascriptcore-rs> |
| `javascriptcore-rs-sys` | 2.1.0 | MIT | <https://github.com/tauri-apps/javascriptcore-rs> |
| `json-patch` | 5.0.0 | MIT OR Apache-2.0 | <https://github.com/idubrov/json-patch> |
| `jsonptr` | 0.8.2 | MIT OR Apache-2.0 | <https://github.com/chanced/jsonptr> |
| `keyboard-types` | 0.8.3 | MIT OR Apache-2.0 | <https://github.com/rust-windowing/keyboard-types> |
| `keyring-core` | 1.1.1 | MIT OR Apache-2.0 | <https://github.com/open-source-cooperative/keyring-core.git> |
| `libappindicator` | 0.10.0 | Apache-2.0 OR MIT |  |
| `libappindicator-sys` | 0.10.0 | Apache-2.0 OR MIT |  |
| `libc` | 0.2.192 | MIT OR Apache-2.0 | <https://github.com/rust-lang/libc> |
| `libdbus-sys` | 0.2.7 | Apache-2.0 OR MIT | <https://github.com/diwic/dbus-rs> |
| `libloading` | 0.9.1 | ISC | <https://github.com/nagisa/rust_libloading/> |
| `linux-raw-sys` | 0.12.1 | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | <https://github.com/sunfishcode/linux-raw-sys> |
| `litemap` | 0.8.3 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `lock_api` | 0.4.14 | MIT OR Apache-2.0 | <https://github.com/Amanieu/parking_lot> |
| `log` | 0.4.35 | MIT OR Apache-2.0 | <https://github.com/rust-lang/log> |
| `lru-slab` | 0.1.3 | MIT OR Apache-2.0 OR Zlib | <https://github.com/Ralith/lru-slab> |
| `markup5ever` | 0.40.0 | MIT OR Apache-2.0 | <https://github.com/servo/html5ever> |
| `memchr` | 2.8.4 | Unlicense OR MIT | <https://github.com/BurntSushi/memchr> |
| `memoffset` | 0.9.1 | MIT | <https://github.com/Gilnaa/memoffset> |
| `mime` | 0.3.18 | MIT OR Apache-2.0 | <https://github.com/hyperium/mime> |
| `minisign-verify` | 0.3.2 | MIT | <https://github.com/jedisct1/rust-minisign-verify> |
| `miniz_oxide` | 0.8.9 | MIT OR Zlib OR Apache-2.0 | <https://github.com/Frommi/miniz_oxide/tree/master/miniz_oxide> |
| `miniz_oxide` | 0.9.1 | MIT OR Zlib OR Apache-2.0 | <https://github.com/Frommi/miniz_oxide/tree/master/miniz_oxide> |
| `mio` | 1.2.6 | MIT | <https://github.com/tokio-rs/mio> |
| `muda` | 0.22.3 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/muda> |
| `new_debug_unreachable` | 1.0.6 | MIT | <https://github.com/mbrubeck/rust-debug-unreachable> |
| `num` | 0.4.3 | MIT OR Apache-2.0 | <https://github.com/rust-num/num> |
| `num-bigint` | 0.4.8 | MIT OR Apache-2.0 | <https://github.com/rust-num/num-bigint> |
| `num-complex` | 0.4.6 | MIT OR Apache-2.0 | <https://github.com/rust-num/num-complex> |
| `num-conv` | 0.2.2 | MIT OR Apache-2.0 | <https://github.com/jhpratt/num-conv> |
| `num-integer` | 0.1.47 | MIT OR Apache-2.0 | <https://github.com/rust-num/num-integer> |
| `num-iter` | 0.1.46 | MIT OR Apache-2.0 | <https://github.com/rust-num/num-iter> |
| `num-rational` | 0.4.2 | MIT OR Apache-2.0 | <https://github.com/rust-num/num-rational> |
| `num-traits` | 0.2.19 | MIT OR Apache-2.0 | <https://github.com/rust-num/num-traits> |
| `objc2` | 0.6.5 | MIT | <https://github.com/madsmtm/objc2> |
| `objc2-app-kit` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | <https://github.com/madsmtm/objc2> |
| `objc2-core-foundation` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | <https://github.com/madsmtm/objc2> |
| `objc2-core-graphics` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | <https://github.com/madsmtm/objc2> |
| `objc2-encode` | 4.1.0 | MIT | <https://github.com/madsmtm/objc2> |
| `objc2-exception-helper` | 0.1.1 | Zlib OR Apache-2.0 OR MIT | <https://github.com/madsmtm/objc2> |
| `objc2-foundation` | 0.3.2 | MIT | <https://github.com/madsmtm/objc2> |
| `objc2-io-surface` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | <https://github.com/madsmtm/objc2> |
| `objc2-osa-kit` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | <https://github.com/madsmtm/objc2> |
| `objc2-quartz-core` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | <https://github.com/madsmtm/objc2> |
| `objc2-uniform-type-identifiers` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | <https://github.com/madsmtm/objc2> |
| `objc2-web-kit` | 0.3.2 | Zlib OR Apache-2.0 OR MIT | <https://github.com/madsmtm/objc2> |
| `once_cell` | 1.21.4 | MIT OR Apache-2.0 | <https://github.com/matklad/once_cell> |
| `open` | 5.4.5 | MIT | <https://github.com/Byron/open-rs> |
| `openssl-probe` | 0.2.2 | MIT OR Apache-2.0 | <https://github.com/rustls/openssl-probe> |
| `option-ext` | 0.2.0 | MPL-2.0 | <https://github.com/soc/option-ext.git> |
| `ordered-stream` | 0.2.1 | MIT OR Apache-2.0 | <https://github.com/z-galaxy/ordered-stream> |
| `osakit` | 0.3.1 | MIT OR Apache-2.0 | <https://github.com/mdevils/rust-osakit> |
| `pango` | 0.22.9 | MIT | <https://github.com/gtk-rs/gtk-rs-core> |
| `pango-sys` | 0.22.11 | MIT | <https://github.com/gtk-rs/gtk-rs-core> |
| `parking` | 2.2.1 | Apache-2.0 OR MIT | <https://github.com/smol-rs/parking> |
| `parking_lot` | 0.12.5 | MIT OR Apache-2.0 | <https://github.com/Amanieu/parking_lot> |
| `parking_lot_core` | 0.9.12 | MIT OR Apache-2.0 | <https://github.com/Amanieu/parking_lot> |
| `percent-encoding` | 2.3.2 | MIT OR Apache-2.0 | <https://github.com/servo/rust-url/> |
| `phf` | 0.14.0 | MIT | <https://github.com/rust-phf/rust-phf> |
| `phf_generator` | 0.14.0 | MIT | <https://github.com/rust-phf/rust-phf> |
| `phf_macros` | 0.14.0 | MIT | <https://github.com/rust-phf/rust-phf> |
| `phf_shared` | 0.14.0 | MIT | <https://github.com/rust-phf/rust-phf> |
| `pin-project-lite` | 0.2.19 | Apache-2.0 OR MIT | <https://github.com/taiki-e/pin-project-lite> |
| `piper` | 0.2.5 | MIT OR Apache-2.0 | <https://github.com/smol-rs/piper> |
| `plist` | 1.11.0 | MIT | <https://github.com/ebarnard/rust-plist/> |
| `png` | 0.18.1 | MIT OR Apache-2.0 | <https://github.com/image-rs/image-png> |
| `polling` | 3.12.0 | Apache-2.0 OR MIT | <https://github.com/smol-rs/polling> |
| `potential_utf` | 0.1.6 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `powerfmt` | 0.2.1 | MIT OR Apache-2.0 | <https://github.com/jhpratt/powerfmt> |
| `precomputed-hash` | 0.1.1 | MIT | <https://github.com/emilio/precomputed-hash> |
| `proc-macro-crate` | 3.5.0 | MIT OR Apache-2.0 | <https://github.com/bkchr/proc-macro-crate> |
| `proc-macro2` | 1.0.107 | MIT OR Apache-2.0 | <https://github.com/dtolnay/proc-macro2> |
| `quick-xml` | 0.42.0 | MIT | <https://github.com/tafia/quick-xml> |
| `quinn` | 0.11.12 | MIT OR Apache-2.0 | <https://github.com/quinn-rs/quinn> |
| `quinn-proto` | 0.11.19 | MIT OR Apache-2.0 | <https://github.com/quinn-rs/quinn> |
| `quinn-udp` | 0.5.16 | MIT OR Apache-2.0 | <https://github.com/quinn-rs/quinn> |
| `quote` | 1.0.47 | MIT OR Apache-2.0 | <https://github.com/dtolnay/quote> |
| `rand` | 0.10.5 | MIT OR Apache-2.0 | <https://github.com/rust-random/rand> |
| `rand_core` | 0.10.1 | MIT OR Apache-2.0 | <https://github.com/rust-random/rand_core> |
| `rand_pcg` | 0.10.3 | MIT OR Apache-2.0 | <https://github.com/rust-random/rngs> |
| `raw-window-handle` | 0.6.2 | MIT OR Apache-2.0 OR Zlib | <https://github.com/rust-windowing/raw-window-handle> |
| `regex` | 1.13.2 | MIT OR Apache-2.0 | <https://github.com/rust-lang/regex> |
| `regex-automata` | 0.4.19 | MIT OR Apache-2.0 | <https://github.com/rust-lang/regex> |
| `regex-syntax` | 0.8.12 | MIT OR Apache-2.0 | <https://github.com/rust-lang/regex> |
| `reqwest` | 0.13.5 | MIT OR Apache-2.0 | <https://github.com/seanmonstar/reqwest> |
| `rfd` | 0.18.0 | MIT | <https://github.com/PolyMeilex/rfd> |
| `ring` | 0.17.14 | Apache-2.0 AND ISC | <https://github.com/briansmith/ring> |
| `rustc-hash` | 2.1.5 | Apache-2.0 OR MIT | <https://github.com/rust-lang/rustc-hash> |
| `rustix` | 1.1.7 | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | <https://github.com/bytecodealliance/rustix> |
| `rustls` | 0.23.49 | Apache-2.0 OR ISC OR MIT | <https://github.com/rustls/rustls> |
| `rustls-native-certs` | 0.8.5 | Apache-2.0 OR ISC OR MIT | <https://github.com/rustls/rustls-native-certs> |
| `rustls-pki-types` | 1.16.0 | MIT OR Apache-2.0 | <https://github.com/rustls/pki-types> |
| `rustls-platform-verifier` | 0.7.1 | MIT OR Apache-2.0 | <https://github.com/rustls/rustls-platform-verifier> |
| `rustls-webpki` | 0.103.17 | ISC | <https://github.com/rustls/webpki> |
| `same-file` | 1.0.6 | Unlicense OR MIT | <https://github.com/BurntSushi/same-file> |
| `schemars` | 0.8.22 | MIT | <https://github.com/GREsau/schemars> |
| `schemars_derive` | 0.8.22 | MIT | <https://github.com/GREsau/schemars> |
| `scopeguard` | 1.2.0 | MIT OR Apache-2.0 | <https://github.com/bluss/scopeguard> |
| `secret-service` | 6.0.0 | MIT OR Apache-2.0 | <https://github.com/open-source-cooperative/secret-service-rs.git> |
| `security-framework` | 3.7.0 | MIT OR Apache-2.0 | <https://github.com/kornelski/rust-security-framework> |
| `security-framework-sys` | 2.17.0 | MIT OR Apache-2.0 | <https://github.com/kornelski/rust-security-framework> |
| `selectors` | 0.41.0 | MPL-2.0 | <https://github.com/servo/stylo> |
| `semver` | 1.0.28 | MIT OR Apache-2.0 | <https://github.com/dtolnay/semver> |
| `serde` | 1.0.230 | MIT OR Apache-2.0 | <https://github.com/serde-rs/serde> |
| `serde-untagged` | 0.1.9 | MIT OR Apache-2.0 | <https://github.com/dtolnay/serde-untagged> |
| `serde_core` | 1.0.230 | MIT OR Apache-2.0 | <https://github.com/serde-rs/serde> |
| `serde_derive` | 1.0.230 | MIT OR Apache-2.0 | <https://github.com/serde-rs/serde> |
| `serde_derive_internals` | 0.29.1 | MIT OR Apache-2.0 | <https://github.com/serde-rs/serde> |
| `serde_json` | 1.0.157 | MIT OR Apache-2.0 | <https://github.com/serde-rs/json> |
| `serde_repr` | 0.1.21 | MIT OR Apache-2.0 | <https://github.com/dtolnay/serde-repr> |
| `serde_spanned` | 1.1.3 | MIT OR Apache-2.0 | <https://github.com/toml-rs/toml> |
| `serde_with` | 3.25.0 | MIT OR Apache-2.0 | <https://github.com/jonasbb/serde_with/> |
| `serde_with_macros` | 3.25.0 | MIT OR Apache-2.0 | <https://github.com/jonasbb/serde_with/> |
| `serialize-to-javascript` | 0.1.2 | MIT OR Apache-2.0 | <https://github.com/chippers/serialize-to-javascript> |
| `serialize-to-javascript-impl` | 0.1.2 | MIT OR Apache-2.0 | <https://github.com/chippers/serialize-to-javascript> |
| `servo_arc` | 0.5.0 | MIT OR Apache-2.0 | <https://github.com/servo/stylo> |
| `sha2` | 0.11.3 | MIT OR Apache-2.0 | <https://github.com/RustCrypto/hashes> |
| `signal-hook-registry` | 1.4.9 | MIT OR Apache-2.0 | <https://github.com/vorner/signal-hook> |
| `simd-adler32` | 0.3.10 | MIT | <https://github.com/mcountryman/simd-adler32> |
| `siphasher` | 1.0.6 | MIT OR Apache-2.0 | <https://github.com/jedisct1/rust-siphash> |
| `slab` | 0.4.12 | MIT | <https://github.com/tokio-rs/slab> |
| `smallvec` | 1.16.7 | MIT OR Apache-2.0 | <https://github.com/smallvec/smallvec> |
| `socket2` | 0.6.7 | MIT OR Apache-2.0 | <https://github.com/rust-lang/socket2> |
| `soup3` | 0.9.0 | MIT | <https://gitlab.gnome.org/World/Rust/soup3-rs> |
| `soup3-sys` | 0.9.0 | MIT | <https://gitlab.gnome.org/World/Rust/soup3-rs> |
| `stable_deref_trait` | 1.2.1 | MIT OR Apache-2.0 | <https://github.com/storyyeller/stable_deref_trait> |
| `string_cache` | 0.11.0 | MIT OR Apache-2.0 | <https://github.com/servo/string-cache> |
| `strsim` | 0.11.1 | MIT | <https://github.com/rapidfuzz/strsim-rs> |
| `subtle` | 2.6.1 | BSD-3-Clause | <https://github.com/dalek-cryptography/subtle> |
| `swift-rs` | 1.0.9 | MIT OR Apache-2.0 | <https://github.com/Brendonovich/swift-rs> |
| `syn` | 2.0.119 | MIT OR Apache-2.0 | <https://github.com/dtolnay/syn> |
| `syn` | 3.0.10 | MIT OR Apache-2.0 | <https://github.com/dtolnay/syn> |
| `sync_wrapper` | 1.0.3 | Apache-2.0 | <https://github.com/Actyx/sync_wrapper> |
| `synstructure` | 0.14.0 | MIT | <https://github.com/mystor/synstructure> |
| `system-configuration` | 0.8.0 | MIT OR Apache-2.0 | <https://github.com/mullvad/system-configuration-rs> |
| `system-configuration-sys` | 0.6.0 | MIT OR Apache-2.0 | <https://github.com/mullvad/system-configuration-rs> |
| `tao` | 0.38.0 | Apache-2.0 | <https://github.com/tauri-apps/tao> |
| `tar` | 0.4.47 | MIT OR Apache-2.0 | <https://github.com/composefs/tar-rs> |
| `tauri` | 2.13.1 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/tauri> |
| `tauri-codegen` | 2.8.1 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/tauri> |
| `tauri-macros` | 2.8.1 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/tauri> |
| `tauri-plugin-deep-link` | 2.6.3 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/plugins-workspace> |
| `tauri-plugin-dialog` | 2.9.0 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/plugins-workspace> |
| `tauri-plugin-fs` | 2.8.0 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/plugins-workspace> |
| `tauri-plugin-opener` | 2.7.3 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/plugins-workspace> |
| `tauri-plugin-single-instance` | 2.5.5 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/plugins-workspace> |
| `tauri-plugin-updater` | 2.14.1 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/plugins-workspace> |
| `tauri-runtime` | 2.13.1 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/tauri> |
| `tauri-runtime-wry` | 2.14.0 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/tauri> |
| `tauri-utils` | 2.11.1 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/tauri> |
| `tempfile` | 3.27.0 | MIT OR Apache-2.0 | <https://github.com/Stebalien/tempfile> |
| `tendril` | 0.5.1 | MIT OR Apache-2.0 | <https://github.com/servo/html5ever> |
| `thiserror` | 2.0.24 | MIT OR Apache-2.0 | <https://github.com/dtolnay/thiserror> |
| `thiserror-impl` | 2.0.24 | MIT OR Apache-2.0 | <https://github.com/dtolnay/thiserror> |
| `time` | 0.3.55 | MIT OR Apache-2.0 | <https://github.com/time-rs/time> |
| `time-core` | 0.1.9 | MIT OR Apache-2.0 | <https://github.com/time-rs/time> |
| `time-macros` | 0.2.32 | MIT OR Apache-2.0 | <https://github.com/time-rs/time> |
| `tinystr` | 0.8.5 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `tinyvec` | 1.13.3 | Zlib OR Apache-2.0 OR MIT | <https://github.com/Lokathor/tinyvec> |
| `tokio` | 1.55.0 | MIT | <https://github.com/tokio-rs/tokio> |
| `tokio-macros` | 2.7.2 | MIT | <https://github.com/tokio-rs/tokio> |
| `tokio-rustls` | 0.26.6 | MIT OR Apache-2.0 | <https://github.com/rustls/tokio-rustls> |
| `tokio-util` | 0.7.20 | MIT | <https://github.com/tokio-rs/tokio> |
| `toml` | 1.2.3+spec-1.1.0 | MIT OR Apache-2.0 | <https://github.com/toml-rs/toml> |
| `toml_datetime` | 1.1.3+spec-1.1.0 | MIT OR Apache-2.0 | <https://github.com/toml-rs/toml> |
| `toml_edit` | 0.25.22+spec-1.1.0 | MIT OR Apache-2.0 | <https://github.com/toml-rs/toml> |
| `toml_parser` | 1.1.7+spec-1.1.0 | MIT OR Apache-2.0 | <https://github.com/toml-rs/toml> |
| `toml_writer` | 1.2.0+spec-1.1.0 | MIT OR Apache-2.0 | <https://github.com/toml-rs/toml> |
| `tower` | 0.5.3 | MIT | <https://github.com/tower-rs/tower> |
| `tower-http` | 0.6.11 | MIT | <https://github.com/tower-rs/tower-http> |
| `tower-layer` | 0.3.3 | MIT | <https://github.com/tower-rs/tower> |
| `tower-service` | 0.3.3 | MIT | <https://github.com/tower-rs/tower> |
| `tracing` | 0.1.45 | MIT | <https://github.com/tokio-rs/tracing> |
| `tracing-attributes` | 0.1.32 | MIT | <https://github.com/tokio-rs/tracing> |
| `tracing-core` | 0.1.37 | MIT | <https://github.com/tokio-rs/tracing> |
| `tray-icon` | 0.27.0 | MIT OR Apache-2.0 | <https://github.com/tauri-apps/tray-icon> |
| `try-lock` | 0.2.5 | MIT | <https://github.com/seanmonstar/try-lock> |
| `typeid` | 1.0.3 | MIT OR Apache-2.0 | <https://github.com/dtolnay/typeid> |
| `typenum` | 1.20.1 | MIT OR Apache-2.0 | <https://github.com/paholg/typenum> |
| `unicode-ident` | 1.0.27 | (MIT OR Apache-2.0) AND Unicode-3.0 | <https://github.com/dtolnay/unicode-ident> |
| `unicode-segmentation` | 1.14.0 | MIT OR Apache-2.0 | <https://github.com/unicode-rs/unicode-segmentation> |
| `untrusted` | 0.7.1 | ISC | <https://github.com/briansmith/untrusted> |
| `untrusted` | 0.9.0 | ISC | <https://github.com/briansmith/untrusted> |
| `url` | 2.5.9 | MIT OR Apache-2.0 | <https://github.com/servo/rust-url> |
| `urlpattern` | 0.6.0 | MIT | <https://github.com/denoland/rust-urlpattern> |
| `utf8_iter` | 1.1.0 | Apache-2.0 OR MIT | <https://github.com/hsivonen/utf8_iter> |
| `utf_types` | 1.0.0 | Apache-2.0 OR MIT | <https://github.com/hsivonen/utf_types> |
| `uuid` | 1.30.0 | Apache-2.0 OR MIT | <https://github.com/uuid-rs/uuid> |
| `walkdir` | 2.5.1 | Unlicense OR MIT | <https://github.com/BurntSushi/walkdir> |
| `want` | 0.3.2 | MIT | <https://github.com/seanmonstar/want> |
| `web-time` | 1.1.0 | MIT OR Apache-2.0 | <https://github.com/daxpedda/web-time> |
| `web_atoms` | 0.3.0 | MIT OR Apache-2.0 | <https://github.com/servo/html5ever> |
| `webkit2gtk` | 3.1.0 | MIT | <https://github.com/tauri-apps/webkit2gtk-rs> |
| `webkit2gtk-sys` | 3.1.0 | MIT | <https://github.com/tauri-apps/webkit2gtk-rs> |
| `webview2-com` | 0.39.1 | MIT | <https://github.com/wravery/webview2-rs> |
| `webview2-com-macros` | 0.8.1 | MIT | <https://github.com/wravery/webview2-rs> |
| `webview2-com-sys` | 0.39.1 | MIT | <https://github.com/wravery/webview2-rs> |
| `winapi-util` | 0.1.11 | Unlicense OR MIT | <https://github.com/BurntSushi/winapi-util> |
| `window-vibrancy` | 0.8.1 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/tauri-plugin-vibrancy> |
| `windows` | 0.62.2 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-collections` | 0.3.2 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-core` | 0.62.2 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-future` | 0.3.2 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-implement` | 0.60.2 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-interface` | 0.59.3 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-link` | 0.101.0 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-link` | 0.2.1 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-native-keyring-store` | 1.1.0 | MIT OR Apache-2.0 | <https://github.com/open-source-cooperative/windows-native-keyring-store.git> |
| `windows-numerics` | 0.3.1 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-registry` | 0.101.0 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-result` | 0.101.0 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-result` | 0.4.1 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-strings` | 0.101.0 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-strings` | 0.5.1 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-sys` | 0.101.0 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-sys` | 0.61.2 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-threading` | 0.2.1 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `windows-version` | 0.1.7 | MIT OR Apache-2.0 | <https://github.com/microsoft/windows-rs> |
| `winnow` | 1.0.5 | MIT | <https://github.com/winnow-rs/winnow> |
| `writeable` | 0.6.4 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `wry` | 0.58.2 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/wry> |
| `x11` | 2.21.0 | MIT | <https://github.com/AltF02/x11-rs.git> |
| `x11-dl` | 2.21.0 | MIT | <https://github.com/AltF02/x11-rs.git> |
| `xattr` | 1.7.0 | MIT OR Apache-2.0 | <https://github.com/Stebalien/xattr> |
| `yoke` | 0.8.4 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `yoke-derive` | 0.8.4 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `zbus` | 5.19.0 | MIT | <https://github.com/z-galaxy/zbus/> |
| `zbus` | 6.8.0 | MIT | <https://github.com/z-galaxy/zbus/> |
| `zbus-secret-service-keyring-store` | 2.0.0 | MIT OR Apache-2.0 | <https://github.com/open-source-cooperative/zbus-secret-service-keyring-store.git> |
| `zbus_macros` | 5.19.0 | MIT | <https://github.com/z-galaxy/zbus/> |
| `zbus_macros` | 6.8.0 | MIT | <https://github.com/z-galaxy/zbus/> |
| `zbus_names` | 4.3.5 | MIT | <https://github.com/z-galaxy/zbus/> |
| `zbus_utils` | 6.2.0 | MIT | <https://github.com/z-galaxy/zbus/> |
| `zcheapstr` | 1.4.0 | MIT | <https://github.com/z-galaxy/zcheapstr/> |
| `zerofrom` | 0.1.8 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `zerofrom-derive` | 0.1.8 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `zeroize` | 1.9.2 | Apache-2.0 OR MIT | <https://github.com/RustCrypto/utils> |
| `zerotrie` | 0.2.5 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `zerovec` | 0.11.9 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `zerovec-derive` | 0.11.7 | Unicode-3.0 | <https://github.com/unicode-org/icu4x> |
| `zlib-rs` | 0.6.10 | Zlib | <https://github.com/trifectatechfoundation/zlib-rs> |
| `zmij` | 1.0.23 | MIT | <https://github.com/dtolnay/zmij> |
| `zocket` | 0.2.1 | MIT | <https://github.com/z-galaxy/zocket> |
| `zruntime` | 0.2.5 | MIT | <https://github.com/z-galaxy/zruntime> |
| `zvariant` | 5.15.1 | MIT | <https://github.com/z-galaxy/zbus/> |
| `zvariant_derive` | 5.15.1 | MIT | <https://github.com/z-galaxy/zbus/> |
| `zvariant_utils` | 4.2.0 | MIT | <https://github.com/z-galaxy/zbus/> |
<!-- generated:desktop:end -->

## 4. Android app (Capacitor, native libraries)

What the app contains beyond the client of section 2: the packages of the Capacitor project and
the Maven modules of its release build (ADR 0028).

<!-- generated:android:start -->
| Package | Version | License (SPDX) | Source |
|---|---|---|---|
| `@capacitor/android` | 9.2.1 | MIT | <https://www.npmjs.com/package/@capacitor/android/v/9.2.1> |
| `@capacitor/core` | 9.2.1 | MIT | <https://www.npmjs.com/package/@capacitor/core/v/9.2.1> |
| `androidx.activity:activity` | 1.13.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/activity#1.13.0> |
| `androidx.activity:activity-ktx` | 1.13.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/activity#1.13.0> |
| `androidx.annotation:annotation` | 1.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/annotation#1.10.0> |
| `androidx.annotation:annotation-experimental` | 1.4.1 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/annotation#1.4.1> |
| `androidx.annotation:annotation-jvm` | 1.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/annotation#1.10.0> |
| `androidx.appcompat:appcompat` | 1.8.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/appcompat#1.8.0> |
| `androidx.appcompat:appcompat-resources` | 1.8.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/appcompat#1.8.0> |
| `androidx.arch.core:core-common` | 2.2.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/arch-core#2.2.0> |
| `androidx.arch.core:core-runtime` | 2.2.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/arch-core#2.2.0> |
| `androidx.collection:collection` | 1.6.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/collection#1.6.0> |
| `androidx.collection:collection-jvm` | 1.6.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/collection#1.6.0> |
| `androidx.compose.runtime:runtime-annotation` | 1.9.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/compose-runtime#1.9.0> |
| `androidx.compose.runtime:runtime-annotation-android` | 1.9.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/compose-runtime#1.9.0> |
| `androidx.concurrent:concurrent-futures` | 1.2.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/concurrent#1.2.0> |
| `androidx.coordinatorlayout:coordinatorlayout` | 1.3.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/coordinatorlayout#1.3.0> |
| `androidx.core:core` | 1.19.1 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/core#1.19.1> |
| `androidx.core:core-ktx` | 1.19.1 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/core#1.19.1> |
| `androidx.core:core-splashscreen` | 1.2.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/core#1.2.0> |
| `androidx.core:core-viewtree` | 1.0.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/core#1.0.0> |
| `androidx.cursoradapter:cursoradapter` | 1.0.0 | Apache-2.0 | <http://developer.android.com/tools/extras/support-library.html> |
| `androidx.customview:customview` | 1.0.0 | Apache-2.0 | <http://developer.android.com/tools/extras/support-library.html> |
| `androidx.drawerlayout:drawerlayout` | 1.0.0 | Apache-2.0 | <http://developer.android.com/tools/extras/support-library.html> |
| `androidx.emoji2:emoji2` | 1.3.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/emoji2#1.3.0> |
| `androidx.emoji2:emoji2-views-helper` | 1.3.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/emoji2#1.3.0> |
| `androidx.exifinterface:exifinterface` | 1.3.6 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/exifinterface#1.3.6> |
| `androidx.fragment:fragment` | 1.9.1 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/fragment#1.9.1> |
| `androidx.interpolator:interpolator` | 1.0.0 | Apache-2.0 | <http://developer.android.com/tools/extras/support-library.html> |
| `androidx.lifecycle:lifecycle-common` | 2.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/lifecycle#2.10.0> |
| `androidx.lifecycle:lifecycle-common-jvm` | 2.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/lifecycle#2.10.0> |
| `androidx.lifecycle:lifecycle-livedata` | 2.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/lifecycle#2.10.0> |
| `androidx.lifecycle:lifecycle-livedata-core` | 2.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/lifecycle#2.10.0> |
| `androidx.lifecycle:lifecycle-livedata-core-ktx` | 2.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/lifecycle#2.10.0> |
| `androidx.lifecycle:lifecycle-process` | 2.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/lifecycle#2.10.0> |
| `androidx.lifecycle:lifecycle-runtime` | 2.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/lifecycle#2.10.0> |
| `androidx.lifecycle:lifecycle-runtime-android` | 2.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/lifecycle#2.10.0> |
| `androidx.lifecycle:lifecycle-runtime-ktx` | 2.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/lifecycle#2.10.0> |
| `androidx.lifecycle:lifecycle-runtime-ktx-android` | 2.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/lifecycle#2.10.0> |
| `androidx.lifecycle:lifecycle-service` | 2.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/lifecycle#2.10.0> |
| `androidx.lifecycle:lifecycle-viewmodel` | 2.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/lifecycle#2.10.0> |
| `androidx.lifecycle:lifecycle-viewmodel-android` | 2.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/lifecycle#2.10.0> |
| `androidx.lifecycle:lifecycle-viewmodel-ktx` | 2.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/lifecycle#2.10.0> |
| `androidx.lifecycle:lifecycle-viewmodel-savedstate` | 2.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/lifecycle#2.10.0> |
| `androidx.lifecycle:lifecycle-viewmodel-savedstate-android` | 2.10.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/lifecycle#2.10.0> |
| `androidx.loader:loader` | 1.0.0 | Apache-2.0 | <http://developer.android.com/tools/extras/support-library.html> |
| `androidx.media3:media3-common` | 1.11.2 | Apache-2.0 | <https://github.com/androidx/media> |
| `androidx.media3:media3-container` | 1.11.2 | Apache-2.0 | <https://github.com/androidx/media> |
| `androidx.media3:media3-database` | 1.11.2 | Apache-2.0 | <https://github.com/androidx/media> |
| `androidx.media3:media3-datasource` | 1.11.2 | Apache-2.0 | <https://github.com/androidx/media> |
| `androidx.media3:media3-datasource-okhttp` | 1.11.2 | Apache-2.0 | <https://github.com/androidx/media> |
| `androidx.media3:media3-decoder` | 1.11.2 | Apache-2.0 | <https://github.com/androidx/media> |
| `androidx.media3:media3-exoplayer` | 1.11.2 | Apache-2.0 | <https://github.com/androidx/media> |
| `androidx.media3:media3-extractor` | 1.11.2 | Apache-2.0 | <https://github.com/androidx/media> |
| `androidx.media3:media3-session` | 1.11.2 | Apache-2.0 | <https://github.com/androidx/media> |
| `androidx.media:media` | 1.7.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/media#1.7.0> |
| `androidx.navigationevent:navigationevent` | 1.0.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/navigationevent#1.0.0> |
| `androidx.navigationevent:navigationevent-android` | 1.0.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/navigationevent#1.0.0> |
| `androidx.profileinstaller:profileinstaller` | 1.4.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/profileinstaller#1.4.0> |
| `androidx.resourceinspection:resourceinspection-annotation` | 1.0.1 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/resourceinspection#1.0.1> |
| `androidx.savedstate:savedstate` | 1.4.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/savedstate#1.4.0> |
| `androidx.savedstate:savedstate-android` | 1.4.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/savedstate#1.4.0> |
| `androidx.savedstate:savedstate-ktx` | 1.4.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/savedstate#1.4.0> |
| `androidx.startup:startup-runtime` | 1.1.1 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/startup#1.1.1> |
| `androidx.tracing:tracing` | 2.0.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/tracing#2.0.0> |
| `androidx.tracing:tracing-android` | 2.0.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/tracing#2.0.0> |
| `androidx.vectordrawable:vectordrawable` | 1.1.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx> |
| `androidx.vectordrawable:vectordrawable-animated` | 1.1.0 | Apache-2.0 | <https://developer.android.com/jetpack/androidx> |
| `androidx.versionedparcelable:versionedparcelable` | 1.1.1 | Apache-2.0 | <http://developer.android.com/tools/extras/support-library.html> |
| `androidx.viewpager:viewpager` | 1.0.0 | Apache-2.0 | <http://developer.android.com/tools/extras/support-library.html> |
| `androidx.webkit:webkit` | 1.17.1 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/webkit#1.17.1> |
| `androidx.window:window` | 1.5.1 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/window#1.5.1> |
| `androidx.window:window-core` | 1.5.1 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/window#1.5.1> |
| `androidx.window:window-core-android` | 1.5.1 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/window#1.5.1> |
| `androidx.window:window-java` | 1.5.1 | Apache-2.0 | <https://developer.android.com/jetpack/androidx/releases/window#1.5.1> |
| `com.google.guava:failureaccess` | 1.0.2 | Apache-2.0 | <https://github.com/google/guava> |
| `com.google.guava:guava` | 33.3.1-android | Apache-2.0 | <https://github.com/google/guava> |
| `com.google.guava:listenablefuture` | 9999.0-empty-to-avoid-conflict-with-guava | Apache-2.0 | <https://github.com/google/guava> |
| `com.squareup.okhttp3:okhttp` | 4.12.0 | Apache-2.0 | <https://square.github.io/okhttp/> |
| `com.squareup.okio:okio` | 3.6.0 | Apache-2.0 | <https://github.com/square/okio/> |
| `com.squareup.okio:okio-jvm` | 3.6.0 | Apache-2.0 | <https://github.com/square/okio/> |
| `org.jetbrains.kotlin:kotlin-stdlib` | 2.2.10 | Apache-2.0 | <https://kotlinlang.org/> |
| `org.jetbrains.kotlin:kotlin-stdlib-common` | 2.2.10 | Apache-2.0 | <https://kotlinlang.org/> |
| `org.jetbrains.kotlin:kotlin-stdlib-jdk7` | 1.9.10 | Apache-2.0 | <https://kotlinlang.org/> |
| `org.jetbrains.kotlin:kotlin-stdlib-jdk8` | 1.9.10 | Apache-2.0 | <https://kotlinlang.org/> |
| `org.jetbrains.kotlinx:kotlinx-coroutines-android` | 1.9.0 | Apache-2.0 | <https://github.com/Kotlin/kotlinx.coroutines> |
| `org.jetbrains.kotlinx:kotlinx-coroutines-bom` | 1.9.0 | Apache-2.0 | <https://github.com/Kotlin/kotlinx.coroutines> |
| `org.jetbrains.kotlinx:kotlinx-coroutines-core` | 1.9.0 | Apache-2.0 | <https://github.com/Kotlin/kotlinx.coroutines> |
| `org.jetbrains.kotlinx:kotlinx-coroutines-core-jvm` | 1.9.0 | Apache-2.0 | <https://github.com/Kotlin/kotlinx.coroutines> |
| `org.jetbrains.kotlinx:kotlinx-serialization-bom` | 1.7.3 | Apache-2.0 | <https://github.com/Kotlin/kotlinx.serialization> |
| `org.jetbrains.kotlinx:kotlinx-serialization-core` | 1.7.3 | Apache-2.0 | <https://github.com/Kotlin/kotlinx.serialization> |
| `org.jetbrains.kotlinx:kotlinx-serialization-core-jvm` | 1.7.3 | Apache-2.0 | <https://github.com/Kotlin/kotlinx.serialization> |
| `org.jetbrains:annotations` | 23.0.0 | Apache-2.0 | <https://github.com/JetBrains/java-annotations> |
| `org.jspecify:jspecify` | 1.0.0 | Apache-2.0 | <http://jspecify.org/> |
| `tslib` | 2.9.1 | 0BSD | <https://www.npmjs.com/package/tslib/v/2.9.1> |
<!-- generated:android:end -->

## 5. Separately licensed services (own containers)

| Service | License | License file |
|---|---|---|
| `anthology-tagger` | GPL-2.0-or-later | [`services/tagger/LICENSE`](services/tagger/LICENSE) |
| `audiveris` | AGPL-3.0 (upstream, unmodified) | [`services/audiveris/LICENSE`](services/audiveris/LICENSE) |

## 5a. Separately run tools, fonts and data

Components that are **not linked** into Anthology's code but are shipped alongside it (e.g. in the Docker image or as Tauri sidecar) or used at runtime.

| Component | Version | License | How it is used | Source |
|---|---|---|---|---|
| Python | 3.12 | PSF-2.0 | runtime of the server and tagger images (`python:3.12-slim`) | <https://www.python.org/> |
| Debian packages of the base image | trixie | various free licenses (DFSG), see `/usr/share/doc/*/copyright` in the image | base of the server and tagger images | <https://www.debian.org/> |
| PostgreSQL | 18 | PostgreSQL License | separate container of the pod (`postgres:18`) | <https://www.postgresql.org/> |

### FFmpeg with Chromaprint in the server image (ADR 0020)

Built from source in `server/Containerfile` (stage `ffmpeg`); only `ffmpeg` and `ffprobe` are
shipped, run as separate processes. The build fails if FFmpeg is configured with `--enable-gpl`
or `--enable-nonfree`.

| Component | Version | License | Build configuration | Source |
|---|---|---|---|---|
| FFmpeg | 8.1.3 | LGPL-2.1-or-later | `--disable-everything --disable-autodetect`, only the audio demuxers, parsers, decoders and encoders Anthology uses, `--enable-chromaprint`; no `--enable-gpl`, no `--enable-nonfree` | <https://ffmpeg.org/releases/ffmpeg-8.1.3.tar.xz>, mirror <https://github.com/FFmpeg/FFmpeg/archive/refs/tags/n8.1.3.tar.gz> |
| Chromaprint | 1.6.2 | LGPL-2.1-or-later as a whole (own code MIT) | static library, `FFT_LIB=kissfft`, no tools | <https://github.com/acoustid/chromaprint/releases/tag/v1.6.2> |
| KissFFT (bundled with Chromaprint) | as bundled in Chromaprint 1.6.2 | BSD-3-Clause | FFT of Chromaprint (FFTW3, GPL, is not used) | <https://github.com/acoustid/chromaprint/tree/master/src/3rdparty/kissfft> |
| libstdc++, libgcc | from the build image | GPL-3.0-or-later with GCC Runtime Library Exception | statically linked runtime | <https://gcc.gnu.org/onlinedocs/libstdc++/manual/license.html> |

### Optional local MusicBrainz mirror (not shipped)

Checked on 2026-10-19 (change `metadata-lookup`). The mirror is never part of Anthology's images
or pod; admins run the upstream deployment themselves, and Anthology only talks to its HTTP API.

| Component | License | How it is used | Source |
|---|---|---|---|
| `musicbrainz-docker` | none declared (no license file in the repository) | not copied, shipped or modified; documentation links to it only | <https://github.com/metabrainz/musicbrainz-docker> |
| MusicBrainz Server | GPL-2.0-or-later (a few files BSD-2-Clause) | separate deployment, HTTP API only (`/ws/2`) | <https://github.com/metabrainz/musicbrainz-server/blob/master/COPYING.md> |
| MusicBrainz core data | CC0-1.0 | looked up over the API and stored as metadata | <https://musicbrainz.org/doc/About/Data_License> |
| MusicBrainz supplementary data | CC BY-NC-SA 3.0 | in the mirror's database; Anthology uses core data | <https://musicbrainz.org/doc/About/Data_License> |
| Live Data Feed (replication packets) | CC BY-NC-SA 3.0; access token free for non-commercial use, commercial users license the data from the MetaBrainz Foundation | replication of the admin's own mirror | <https://musicbrainz.org/doc/Live_Data_Feed> |

---

## 6. Pre-check of planned dependencies (as of 2026-10-09)

Licenses as published on PyPI/npm or by the projects. ⚠ marks components whose license needs a decision before they are used, because Anthology is MIT-licensed.

### 6.1 Permissive – no action needed

| Component | License | Purpose |
|---|---|---|
| FastAPI | MIT | REST/WebSocket API |
| pydantic | MIT | data validation |
| SQLAlchemy, Alembic | MIT | database, migrations |
| httpx | BSD-3-Clause | HTTP client |
| anthropic (with httpx2, httpcore2, jiter, docstring_parser, sniffio, truststore, opentelemetry-api) | Apache-2.0 (SDK); its dependencies MIT, BSD-3-Clause or Apache-2.0 | Claude API of the language model (ADR 0024) |
| Uvicorn | BSD-3-Clause | ASGI server |
| pydantic-settings | MIT | configuration |
| aiosqlite | MIT | SQLite driver (development, tests) |
| asyncpg | Apache-2.0 | PostgreSQL driver |
| argon2-cffi | MIT | password hashing |
| PyJWT | MIT | access tokens |
| cryptography | Apache-2.0 OR BSD-3-Clause | AES-GCM encryption of source service credentials |
| pytest, pytest-asyncio, ruff | MIT / Apache-2.0 / MIT | tests and linting (development only) |
| httpx-ws, wsproto | MIT / MIT | WebSocket tests (development only) |
| pyacoustid | MIT | fingerprint lookup |
| musicbrainzngs | BSD-2-Clause | MusicBrainz client |
| music21 | BSD-3-Clause | sheet-music data processing |
| rapidfuzz | MIT | fuzzy matching |
| xxhash (Python) | BSD-2-Clause | audio hashing |
| tinytag | MIT | fast read-only tag reading in the core |
| numpy | BSD-3-Clause (bundled parts 0BSD, MIT, Zlib, CC0-1.0) | spectra of the quality analysis |
| pypdfium2 | BSD-3-Clause / Apache-2.0 (PDFium: BSD-3-Clause) | PDF pages for sheet music |
| async-upnp-client | Apache-2.0 | UPnP / Raumfeld |
| librosa | ISC | audio analysis |
| pyfluidsynth | MIT | server-side synthesis (wrapper) |
| OpenSheetMusicDisplay | BSD-3-Clause | sheet music rendering (alternative) |
| hls.js | Apache-2.0 | video streaming in the client |
| Quasar, @quasar/extras, @quasar/app-vite | MIT | client UI framework and build (Material Icons font from @quasar/extras: Apache-2.0) |
| Vue, Vue Router, Pinia, vue-i18n | MIT | client |
| @fontsource/ubuntu, @fontsource/ubuntu-mono | Ubuntu Font Licence 1.0 (fonts only) | self-hosted UI fonts |
| TypeScript | Apache-2.0 | client and generated types (development) |
| vue-tsc, Vitest, @vue/test-utils, jsdom, ESLint and plugins, Prettier, @quasar/vite-plugin, @vitejs/plugin-vue | MIT | client development only |
| openapi-typescript, json-schema-to-typescript | MIT | generating `packages/api-types` (development only) |
| openapi-fetch | MIT | typed REST client |
| fake-indexeddb | Apache-2.0 | IndexedDB in client tests (development only) |
| @playwright/test (with Chromium for tests) | Apache-2.0 | end-to-end tests (development only) |
| Dexie.js | Apache-2.0 | local cache in the browser |
| Pillow | MIT-CMU | cover thumbnails |
| cd-da-reader (Rust) | MIT | CD reading in the desktop client (ADR 0018) |

### 6.2 Weak copyleft – allowed with conditions

| Component | License | Condition |
|---|---|---|
| Verovio (Python and npm) | LGPL-3.0 | use unmodified, as a separately loadable library (client: separate lazily loaded asset, not bundled, ADR 0014); publish modifications under LGPL |
| `[OTHER LGPL COMPONENT]` | `[LICENSE]` | `[CONDITION]` |

### 6.3 Strong copyleft – kept out of the MIT code (decided 2026-10-09)

These components never enter the MIT images. Each runs in its own container with its own license (see ADR 0004 and ADR 0005).

| Component | License | Handling |
|---|---|---|
| **mutagen** | GPL-2.0-or-later | only inside `services/tagger` (image `anthology-tagger`, GPL-2.0-or-later) |
| **streamrip** | GPL-3.0-only | not in this repository – only in the separate `anthology-source-streamrip` repository and image (ADR 0017) |
| **Audiveris** | AGPL-3.0 | unmodified, own image `audiveris`, optional |
| **PyMuPDF** | AGPL-3.0 or commercial | **not used** – replaced by pypdfium2 |
| **FFmpeg** | LGPL-2.1+ (build without GPL/non-free options) | separate process; no non-free encoders such as libfdk_aac |
| **cyanrip** | LGPL-2.1, but requires libcdio-paranoia (GPL-3.0) | **not used** – replaced by an in-house ripper on `cd-da-reader` (ADR 0018) |
| **libcdio, libcdio-paranoia** | GPL-3.0 | **not used** (ADR 0018) |
| **libdiscid** | LGPL-2.1-or-later | not used – MusicBrainz Disc ID is computed in-house (ADR 0018) |
| **Chromaprint / fpcalc** | `[CHECK LICENSE]` | separate process |
| **FluidSynth** | LGPL-2.1+ | separately loaded library |

### 6.4 Fonts, sounds and data

| Component | License | Use |
|---|---|---|
| Ubuntu / Ubuntu Mono | Ubuntu Font Licence 1.0 | UI fonts |
| `[SOUNDFONT]` | `[LICENSE]` | instrument sounds for sheet-music playback |
| MusicBrainz data | CC0 (core data); other parts under other licenses – `[CHECK]` | metadata, local mirror |
| `[ICON SET]` | `[LICENSE]` | UI icons |

---

## 7. How this file is generated

Sections 1 to 4 and 8 are generated (section 3 needs Rust, section 4 the Maven repositories); the other sections are reviewed before each release
(`docs/releasing.md`).

```
# after a dependency change (writes sections 1 to 4 and 8)
cd server && uv run python ../tools/licenses/generate.py

# what CI runs (job "licenses")
cd server && uv run python ../tools/licenses/generate.py --check --require-desktop --require-android
```

The check fails when the file is out of date, or when a dependency of one of the four has a
copyleft (GPL, LGPL, AGPL, SSPL, EUPL) or an unknown license that is not listed with a reason and
review date in `tools/licenses/exceptions.toml`. A license with a choice (`MIT OR LGPL-2.1`) is
accepted if one of the choices is; MPL-2.0 is accepted for unchanged components. Copyleft components belong in their own
containers under `services/` (ADR 0004), not in the server or client.

## 8. License texts

<!-- generated:texts:start -->
The server image contains under `/app/licenses` Anthology's `LICENSE`, this file and the license
files of every package in sections 1 and 2 (collected by `generate.py --texts`). The tagger image
contains its own `LICENSE`.

Every package of the desktop app contains Anthology's `LICENSE` and one file of notices with the
license files of what it contains (`generate.py --desktop-notices`); a component without such a
file is named there.

The `.apk` contains Anthology's `LICENSE`, this file and the license texts of everything in it:
the packages of sections 2 and 4 and the Maven modules of the build (`generate.py
--android-notices`, run by Gradle). A module without a license file of its own gets the standard
text of its license (Apache-2.0) and its NOTICE if it has one; the build fails for a component
without any text, and `generate.py --check-apk` checks the built app. The app shows them in
Settings › About Anthology, as the other apps and the web client show this file.
<!-- generated:texts:end -->
