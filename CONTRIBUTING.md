# Contributing to Agent Pocket

Issues and pull requests are welcome in English or Chinese. Check [open issues](https://github.com/fuhao-sz/agent-pocket/issues) first. For a private security concern, follow [SECURITY.md](SECURITY.md).

## Local changes

1. Use Windows x64 and Python 3.12. Create a virtual environment and install `requirements.txt`. For browser tests install Edge, Node.js 22 and `playwright-core` as shown in the [development guide](README.md#checks-and-packaging).
2. Set `POCKET_DATA` to a temporary folder outside the checkout. Use synthetic conversations and projects in tests. Keep personal sessions, pairing codes, private URLs and local paths out of screenshots and logs.
3. Keep both languages in sync. Check `web/en.json` for interface strings and `web/messages.en.json` for service messages.
4. Run `python -B -m unittest discover -s tests -v` and `python -B tests/two_hosts.py`. After staging, run `python -B tools/check_release.py` to check the public inventory.

In a pull request, describe what changed, why it matters and which checks you ran. Use sample data for any screenshots. Mention any changes to pairing, data storage or provider permissions.
