# Litora 1.6.3 third-party notices

Litora is an independent desktop distribution. It includes modified MIT-licensed portions of [PaperFlow](https://github.com/OpenRaiser/PaperFlow/tree/4a835e7), copyright (c) 2026 PaperFlow Contributors. These include parts of the provider, token accounting, reading, paper metadata, assistant and test code. See licenses/PaperFlow-MIT.txt. No upstream endorsement is implied.

## Windows distribution

Python 3.12.10 includes its own license in runtime/LICENSE.txt. The Microsoft WebView2 SDK 1.0.3351.48 license is in licenses/WebView2.txt. The WebView2 system runtime is installed separately. WiX and the C# compiler are build tools.

The exact Python dependency list is in licenses/requirements-win.txt in the installed application and litora/windows/requirements-win.txt in the source. The installation includes the distributions' license files, notices and attributions in licenses. This includes the PDFium engine, the pypdfium2 binding and the third-party components supplied with that wheel. The unmodified [certifi distribution](https://pypi.org/project/certifi/2026.11.20/#files) is available in source form under the Mozilla Public License 2.0. Its CA bundle remains separate from the application's code.

## Interface

- Inter, copyright 2020 The Inter Project Authors. SIL Open Font License 1.1.
- Lucide icons, including Feather-derived artwork. ISC and original MIT notices apply.
- markdown-it, copyright 2014 Vitaly Puzrin and Alex Kocharin. MIT License.

The corresponding notices are under litora/ui in source and licenses in the application.

## External material

[CCFDDL](https://github.com/ccfddl/ccf-deadlines) publishes its conference records under MIT. See licenses/CCFDDL-MIT.txt. Confirm dates with conference organizers. Litora retrieves these records at runtime.

Paper authors, publishers and platform operators retain their respective rights. The app license does not grant rights to redistribute papers, images, video, externally linked projects, platform names or marks. Litora is not affiliated with or endorsed by arXiv, Hugging Face, GitHub, OpenReview, OpenAlex or Crossref.
