# Third-party software

The application uses [FastAPI](https://github.com/fastapi/fastapi), [Uvicorn](https://github.com/encode/uvicorn), [Pydantic](https://github.com/pydantic/pydantic), [HTTPX](https://github.com/encode/httpx), [cryptography](https://github.com/pyca/cryptography), [Pillow](https://github.com/python-pillow/Pillow), [qrcode](https://github.com/lincolnloop/python-qrcode), [py-vapid](https://github.com/web-push-libs/vapid), [http-ece](https://github.com/martinthomson/encrypted-content-encoding) and [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx). The Windows build collects Python and installed wheel notices under _internal/licenses. The optional agents, Tailscale and ntfy are separately installed.

Browser dependencies are served locally. The repository includes markdown-it 14.3.4 (MIT) and highlight.js 11.12.0 with GitHub theme (BSD-3-Clause). See web/vendor/markdown-it.LICENSE and web/vendor/highlight.LICENSE.

## Optional speech model

The standard package excludes the [Paraformer Chinese model archive](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-paraformer-zh-small-2024-03-09.tar.bz2). Its README points to [the upstream model card](https://www.modelscope.cn/models/crazyant/speech_paraformer_asr_nat-zh-cn-16k-common-vocab8358-onnx/summary). Distribution rights for the weights and sample recordings have not been established. Review upstream terms before downloading and using them. Do not include weights or sample recordings in a public release without permission.

For local use, run `powershell -NoProfile -ExecutionPolicy Bypass -File .\speech.ps1` in the extracted folder and restart the service. This downloads the archive from the upstream project and checks its pinned SHA-256 before extraction. Without the model the phone can use browser dictation after consent or the keyboard microphone.
